import html
import json
import os
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from google import genai
from google.genai import types

# =============================================================================
# CONFIGURARE
# =============================================================================
API_KEY = os.getenv("GEMINI_API_KEY", "")

FOLDER_SURSE = Path(r"C:\dicționare de tradus")
# Perseus Lexica is CC BY-SA; cite Perseus Digital Library when redistributing translations.
# eng1 is archival Beta Code; eng2 is Unicode and takes precedence for duplicate lemmas.
FISIERE_INTRARE = [
    FOLDER_SURSE / "lat.ls.perseus-eng1.xml",
    FOLDER_SURSE / "lat.ls.perseus-eng2.xml",
]
FISIER_IESIRE = Path(r"C:\GrecLaRo\GreLaRodictionar\data\dictionar\latina_ro.json")
FOLDER_LUCRU = Path(r"C:\GrecLaRo\date_brute\lucru_latina")

# "direct"       -> traduce live prin API (cheia vine din GEMINI_API_KEY)
# "test"         -> traduce doar un eșantion mic (scurte + medii + o lemă mare spartă)
# "batch_export" -> generează .jsonl pentru Batch API (-50% preț)
# "batch_import" -> asamblează rezultatul descărcat din Batch API
MOD_RULARE = "direct"

FISIER_BATCH_REZULTAT = FOLDER_LUCRU / "batch_ls_output.jsonl"
MODEL_ID = "gemini-2.5-flash-lite"

# Plafon strict per cerere și per bucată de lemă:
MAX_LEME_LOT = 20            # maxim 20 de leme scurte într-o cerere
MAX_CARACTERE_LOT = 3200     # buget maxim de caractere per cerere
MAX_CARACTERE_BUCATA = 2600  # peste acest prag, o lemă mare se sparge în bucăți
PAUZA_INTRE_CERERI = 0.15    # pauză scurtă (secunde) ca să evite blocarea pe rată/minut

# =============================================================================
# PROMPT STRICT PENTRU TRADUCERE FIDELĂ 1:1
# =============================================================================
SYSTEM_PROMPT = (
    "Tradu fidel din engleză în română textul exact din fiecare linie `ID|text`, păstrând formatul `ID|traducere`.\n"
    "Reguli stricte:\n"
    "1. Tradu exact ce scrie în sursă: nu rezuma, nu omite nicio definiție sau nuanță și nu adăuga cuvinte sau explicații în plus.\n"
    "2. Păstrează intacte cuvintele și citatele în latină, numerotările (I., II., 1., 2., A., B.) și abrevierile (fig., poet., jur., trans., intrans., adv., prep.).\n"
    "3. Folosește infinitivul standard la verbe (`a face`, `a merge`) acolo unde engleza are `to ...`.\n"
    "4. Păstrează exact `ID|` la începutul fiecărei linii, câte o singură linie per ID. Niciun alt text."
)

RE_TAGURI = re.compile(r"<[^>]+>")
RE_TRIMITERE_SIMPLA = re.compile(
    r"^(?:v\.|vide|cf\.|see|same as|another form of)\s+([a-zA-ZāēīōūăĕĭŏŭĀĒĪŌŪĂĔĬŎŬ\-]+)[.;,]?$",
    re.IGNORECASE,
)

ABREVIERI_NU_TAI = {
    "v.", "cf.", "fig.", "poet.", "jur.", "trans.", "intrans.", "adv.",
    "prep.", "adj.", "subst.", "pron.", "conj.", "interj.", "lit.", "meton.",
    "etc.", "e.g.", "i.e.", "sc.", "esp.", "usu.", "freq.", "rar.", "obs.",
    "class.", "post-class.", "eccl.", "dub.", "comp.", "sup.", "dim.", "perf.",
    "part.", "pass.", "dep.", "act.", "med.", "nom.", "gen.", "dat.", "acc.",
    "abl.", "voc.", "loc.", "sing.", "plur.", "masc.", "fem.", "neut.",
    "cic.", "verg.", "hor.", "liv.", "ov.", "plaut.", "ter.", "caes.", "tac.",
    "sen.", "plin.", "quint.", "sall.", "lucr.", "catull.", "mart.", "juv.",
    "prop.", "tib.", "stat.", "luc.", "suet.", "nep.", "varr.", "gell.", "apul.",
    "dig.", "cod.", "inst.", "vulg.", "aug.", "hier.", "tert.", "ambr.",
}

# O piesă reprezintă: (lema, index_bucata, total_bucati, text_bucata)
Piesa = tuple[str, int, int, str]


def extrage_text_brut(valoare) -> str:
    if isinstance(valoare, dict):
        for cheie in ("definitie", "defs", "definitions", "senses", "text", "meaning"):
            if cheie in valoare:
                return extrage_text_brut(valoare[cheie])
        return " ".join(extrage_text_brut(v) for v in valoare.values())
    if isinstance(valoare, list):
        return "; ".join(extrage_text_brut(x) for x in valoare if x)
    return str(valoare or "")


def curata_doar_markup(valoare) -> tuple[str, str | None]:
    """Elimină doar tagurile XML/HTML și spațiile multiple, fără să taie din definiție."""
    brut = extrage_text_brut(valoare)
    curat = RE_TAGURI.sub(" ", brut)
    curat = html.unescape(curat)
    curat = re.sub(r"\s+", " ", curat).strip()

    if not curat:
        return "", None

    m_trim = RE_TRIMITERE_SIMPLA.match(curat)
    if m_trim:
        return "", f"v. {m_trim.group(1)}"

    return curat, None


def sparge_text_cu_grija(text: str, max_len: int = MAX_CARACTERE_BUCATA) -> list[str]:
    """
    Împarte un articol foarte lung în bucăți coerente, tăind doar la granițe
    naturale (secțiuni I./II./A./1., ';', '.', ',', spațiu) și evitând abrevierile.
    """
    text = text.strip()
    if len(text) <= max_len:
        return [text]

    bucati: list[str] = []
    start = 0
    n = len(text)

    while start < n:
        if n - start <= max_len:
            rest = text[start:].strip()
            if rest:
                bucati.append(rest)
            break

        limita = start + max_len
        prag_minim = start + int(max_len * 0.45)
        taietura = -1

        # 1. Înainte de o secțiune majoră (ex. " II. ", " B. ", " 2. ")
        for m in re.finditer(r"\s+(?:[IVX]+|[A-Z]|\d+)\.\s+", text[prag_minim:limita]):
            taietura = prag_minim + m.start()

        # 2. După punct și virgulă "; "
        if taietura == -1:
            pos = text.rfind("; ", prag_minim, limita)
            if pos != -1:
                taietura = pos + 1

        # 3. După punct ". " (evitând abrevierile și inițialele de secțiune)
        if taietura == -1:
            pos = limita
            while True:
                pos = text.rfind(". ", prag_minim, pos)
                if pos == -1:
                    break
                fragment_inainte = text[start : pos + 1]
                ultim_cuv = fragment_inainte.rsplit(None, 1)[-1].lower()
                if ultim_cuv not in ABREVIERI_NU_TAI and not re.match(
                    r"^(?:[ivx]+|[a-z]|\d+)\.$", ultim_cuv
                ):
                    taietura = pos + 1
                    break

        # 4. După virgulă ", "
        if taietura == -1:
            pos = text.rfind(", ", prag_minim, limita)
            if pos != -1:
                taietura = pos + 1

        # 5. Ultimul spațiu (ca să nu rupem un cuvânt la mijloc)
        if taietura == -1:
            pos = text.rfind(" ", prag_minim, limita)
            if pos != -1:
                taietura = pos

        # 6. Fallback doar dacă există un șir continuu fără niciun spațiu
        if taietura == -1 or taietura <= start:
            taietura = limita

        bucata = text[start:taietura].strip()
        if bucata:
            bucati.append(bucata)

        start = taietura
        while start < n and text[start].isspace():
            start += 1

    return bucati


def lipeste_bucati(bucati_dict: dict[int, str], total: int) -> str | None:
    """Reasamblează bucățile unei leme doar dacă TOATE bucățile (0 .. total-1) sunt prezente."""
    if len(bucati_dict) < total:
        return None

    parti: list[str] = []
    for idx in range(total):
        txt = bucati_dict.get(idx, "").strip()
        if not txt:
            return None
        parti.append(txt)

    unit = " ".join(parti)
    unit = re.sub(r"\s+", " ", unit)
    unit = re.sub(r"\s+([;,.:)])", r"\1", unit)
    return unit.strip()


def nume_local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1].lower()


def extrage_text_intrare_xml(element: ET.Element) -> str:
    parti: list[str] = []

    def adauga_text(nod: ET.Element):
        if nume_local(nod) == "orth":
            return
        if nod.text:
            parti.append(nod.text)
        for copil in nod:
            adauga_text(copil)
            if copil.tail:
                parti.append(copil.tail)

    adauga_text(element)
    return re.sub(r"\s+", " ", " ".join(parti)).strip()


def incarca_intrari(cai: Path | list[Path]) -> tuple[list[Piesa], dict[str, str], int]:
    if isinstance(cai, Path):
        cai = [cai]

    intrari: dict[str, object] = {}
    for cale in cai:
        if cale.suffix.lower() == ".xml":
            for _, element in ET.iterparse(cale, events=("end",)):
                if nume_local(element) != "entryfree":
                    continue
                lema = str(element.attrib.get("key") or "").strip()
                if lema:
                    intrari[lema] = extrage_text_intrare_xml(element)
                element.clear()
            continue

        raw = json.loads(cale.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            intrari.update(
                (str(k).strip(), v)
                for k, v in raw.items()
                if str(k).strip()
            )
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    lema = str(item.get("lemma") or item.get("word") or "").strip()
                    if lema:
                        intrari[lema] = item

    piese: list[Piesa] = []
    gratuite: dict[str, str] = {}
    nr_sparte = 0

    for lema, val in intrari.items():
        text_curat, local_ro = curata_doar_markup(val)
        if local_ro:
            gratuite[lema] = local_ro
            continue
        if not text_curat:
            continue

        bucati = sparge_text_cu_grija(text_curat, MAX_CARACTERE_BUCATA)
        if len(bucati) > 1:
            nr_sparte += 1
        for idx_b, text_b in enumerate(bucati):
            piese.append((lema, idx_b, len(bucati), text_b))

    return piese, gratuite, nr_sparte


def cheie_sortare_lema(lema: str) -> str:
    decompozit = unicodedata.normalize("NFKD", lema.casefold())
    return "".join(caracter for caracter in decompozit if not unicodedata.combining(caracter))


def litera_lemei(lema: str) -> str:
    return next((c for c in cheie_sortare_lema(lema) if c.isalpha()), "#")


def construieste_loturi_adaptive(piese: list[Piesa]) -> list[list[Piesa]]:
    sortate = sorted(piese, key=lambda x: (cheie_sortare_lema(x[0]), x[1]))
    loturi: list[list[Piesa]] = []
    lot_curent: list[Piesa] = []
    caractere_curente = 0
    litera_curenta = ""

    for piesa in sortate:
        lungime = len(piesa[3]) + 6
        litera = litera_lemei(piesa[0])

        if lot_curent and (
            litera != litera_curenta
            or len(lot_curent) >= MAX_LEME_LOT
            or (caractere_curente + lungime) > MAX_CARACTERE_LOT
        ):
            loturi.append(lot_curent)
            lot_curent = []
            caractere_curente = 0

        litera_curenta = litera
        lot_curent.append(piesa)
        caractere_curente += lungime

    if lot_curent:
        loturi.append(lot_curent)

    return loturi


def afiseaza_statistica_loturi(loturi: list[list[Piesa]]):
    scurte = [l for l in loturi if len(l) >= 15]
    medii = [l for l in loturi if 5 <= len(l) < 15]
    lungi = [l for l in loturi if len(l) < 5]
    print(
        f"Distribuție loturi ({len(loturi):,} total): "
        f"{len(scurte):,} loturi scurte (15–{MAX_LEME_LOT}) | "
        f"{len(medii):,} loturi medii (5–14) | "
        f"{len(lungi):,} loturi lungi (1–4)"
    )


def construieste_mesaj_lot(lot: list[Piesa]) -> str:
    return "\n".join(f"{idx}|{piesa[3]}" for idx, piesa in enumerate(lot, start=1))


def parseaza_raspuns_piese(text: str, lot: list[Piesa]) -> list[tuple[str, int, int, str]]:
    rezultat: list[tuple[str, int, int, str]] = []
    for linie in text.splitlines():
        linie = linie.strip()
        m = re.match(r"^(\d+)\s*\|\s*(.+)$", linie)
        if not m:
            continue
        idx = int(m.group(1))
        trad = m.group(2).strip()
        if 1 <= idx <= len(lot) and trad:
            lema, idx_b, tot_b, _ = lot[idx - 1]
            rezultat.append((lema, idx_b, tot_b, trad))
    return rezultat


def scrie_json_final(cale: Path, date: dict[str, str]):
    cale.parent.mkdir(parents=True, exist_ok=True)
    elemente = sorted(date.items(), key=lambda item: cheie_sortare_lema(item[0]))
    cale_temporara = cale.with_suffix(cale.suffix + ".tmp")
    with open(cale_temporara, "w", encoding="utf-8") as out:
        out.write("{\n")
        for i, (k, v) in enumerate(elemente):
            virgula = "," if i < len(elemente) - 1 else ""
            out.write(
                f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}{virgula}\n"
            )
        out.write("}\n")
    cale_temporara.replace(cale)


def creeaza_client() -> genai.Client:
    if not API_KEY.strip():
        raise ValueError("Lipsește variabila de mediu GEMINI_API_KEY.")
    return genai.Client(api_key=API_KEY.strip())


def creeaza_config_generare() -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        temperature=0.1,
        max_output_tokens=8192,
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )


# =============================================================================
# MOD 1: TEST REPREZENTATIV
# =============================================================================
def ruleaza_test(piese: list[Piesa], gratuite: dict[str, str], nr_sparte: int):
    loturi_totale = construieste_loturi_adaptive(piese)
    afiseaza_statistica_loturi(loturi_totale)
    print(f"Leme foarte mari împărțite în bucăți (peste {MAX_CARACTERE_BUCATA} car.): {nr_sparte:,}")

    sortate = sorted(piese, key=lambda x: len(x[3]))
    n = len(sortate)
    lot_scurt = sortate[: min(MAX_LEME_LOT, n)]
    lot_mediu = sortate[n // 2 : n // 2 + min(7, n)]
    lema_sparta_test = next((p[0] for p in piese if p[2] in (2, 3)), None)
    lot_spart = [p for p in piese if p[0] == lema_sparta_test] if lema_sparta_test else []

    client = creeaza_client()
    config = creeaza_config_generare()

    tok_in_test = 0
    tok_out_test = 0
    car_test = 0

    for nume_grup, lot in [("SCURTE", lot_scurt), ("MEDII", lot_mediu)]:
        if not lot:
            continue
        resp = client.models.generate_content(
            model=MODEL_ID,
            contents=construieste_mesaj_lot(lot),
            config=config,
        )
        parsate = parseaza_raspuns_piese(resp.text or "", lot)
        usage = resp.usage_metadata
        tok_in_test += getattr(usage, "prompt_token_count", 0) or 0
        tok_out_test += getattr(usage, "candidates_token_count", 0) or 0
        car_test += sum(len(p[3]) for p in lot)

        print(f"\n=== EȘANTION {nume_grup} ({len(lot)} piese) ===")
        map_trad = {lema: trad for lema, _, _, trad in parsate}
        for lema, _, _, sursa in lot[:3]:
            print(f"  [{lema}]")
            print(f"    EN: {sursa[:200]}{'...' if len(sursa) > 200 else ''}")
            trad = map_trad.get(lema, "[LIPSĂ]")
            print(f"    RO: {trad[:200]}{'...' if len(trad) > 200 else ''}")

    if lot_spart:
        bucati_rez: dict[int, str] = {}
        for piesa in lot_spart:
            resp = client.models.generate_content(
                model=MODEL_ID,
                contents=construieste_mesaj_lot([piesa]),
                config=config,
            )
            parsate = parseaza_raspuns_piese(resp.text or "", [piesa])
            usage = resp.usage_metadata
            tok_in_test += getattr(usage, "prompt_token_count", 0) or 0
            tok_out_test += getattr(usage, "candidates_token_count", 0) or 0
            car_test += len(piesa[3])
            for _, idx_b, _, trad in parsate:
                bucati_rez[idx_b] = trad

        lipit = lipeste_bucati(bucati_rez, len(lot_spart))
        print(f"\n=== TEST SPARGERE & LIPIRE LA LOC: [{lema_sparta_test}] ({len(lot_spart)} bucăți) ===")
        if lipit:
            print(f"  Început RO: {lipit[:240]}...")
            print(f"  Final RO:   ...{lipit[-240:]}")

    car_total = sum(len(p[3]) for p in piese)
    factor = car_total / (car_test or 1)
    tot_in_m = (tok_in_test * factor) / 1_000_000
    tot_out_m = (tok_out_test * factor) / 1_000_000
    cost_std = tot_in_m * 0.10 + tot_out_m * 0.40
    cost_batch = cost_std * 0.50

    nr_leme_api = len({p[0] for p in piese})
    print("\n=== PROIECȚIE CONSUM PE TOT LEWIS & SHORT ===")
    print(f"Total leme în dicționar:    {nr_leme_api + len(gratuite):,}")
    print(f"Rezolvate local (0 tokeni): {len(gratuite):,}")
    print(f"De tradus prin API:         {nr_leme_api:,} leme ({len(piese):,} piese în {len(loturi_totale):,} loturi)")
    print(f"Proiecție tokeni total:     ~{tot_in_m:.2f}M IN | ~{tot_out_m:.2f}M OUT")
    print(f"Cost estimat Standard:      ~${cost_std:.2f}")
    print(f"Cost estimat Batch (-50%):  ~${cost_batch:.2f}")


# =============================================================================
# MOD 2 & 3: EXPORT ȘI IMPORT PENTRU BATCH API (-50% COST)
# =============================================================================
def exporta_batch_jsonl(piese: list[Piesa], gratuite: dict[str, str]):
    FOLDER_LUCRU.mkdir(parents=True, exist_ok=True)
    cale_jsonl = FOLDER_LUCRU / "batch_ls_input.jsonl"
    cale_index = FOLDER_LUCRU / "batch_ls_index.json"

    deja_salvate: dict[str, str] = {}
    if FISIER_IESIRE.exists():
        deja_salvate = json.loads(FISIER_IESIRE.read_text(encoding="utf-8"))
    piese = [piesa for piesa in piese if piesa[0] not in deja_salvate]
    gratuite = {
        lema: trad
        for lema, trad in gratuite.items()
        if lema not in deja_salvate
    }

    loturi = construieste_loturi_adaptive(piese)
    afiseaza_statistica_loturi(loturi)
    index_loturi: dict[str, list[list]] = {}

    with open(cale_jsonl, "w", encoding="utf-8") as out:
        for i, lot in enumerate(loturi, start=1):
            cheie_lot = f"lot_{i:05d}"
            index_loturi[cheie_lot] = [[p[0], p[1], p[2]] for p in lot]
            linie_req = {
                "key": cheie_lot,
                "request": {
                    "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": construieste_mesaj_lot(lot)}]}],
                    "generationConfig": {
                        "temperature": 0.1,
                        "maxOutputTokens": 8192,
                        "thinkingConfig": {"thinkingBudget": 0},
                    },
                },
            }
            out.write(json.dumps(linie_req, ensure_ascii=False) + "\n")

    cale_index.write_text(
        json.dumps({"gratuite": gratuite, "loturi": index_loturi}, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Exportat {len(loturi):,} loturi adaptive ({len(piese):,} piese) în: {cale_jsonl}")


def importa_batch_jsonl():
    cale_index = FOLDER_LUCRU / "batch_ls_index.json"
    if not cale_index.exists() or not FISIER_BATCH_REZULTAT.exists():
        print("Lipsește fișierul index sau rezultatul batch.")
        return

    meta = json.loads(cale_index.read_text(encoding="utf-8"))
    rezultat_final: dict[str, str] = {}
    if FISIER_IESIRE.exists():
        rezultat_final.update(json.loads(FISIER_IESIRE.read_text(encoding="utf-8")))
    for lema, trad in meta.get("gratuite", {}).items():
        rezultat_final.setdefault(lema, trad)
    loturi_meta: dict[str, list[list]] = meta.get("loturi", {})

    bucati_colectate: dict[str, dict[int, str]] = defaultdict(dict)
    total_asteptat_pe_lema: dict[str, int] = {}

    for lista_piese in loturi_meta.values():
        for lema, _, tot_b in lista_piese:
            total_asteptat_pe_lema[lema] = tot_b

    with open(FISIER_BATCH_REZULTAT, "r", encoding="utf-8") as fh:
        for linie in fh:
            if not linie.strip():
                continue
            obj = json.loads(linie)
            cheie = obj.get("key", "")
            meta_lot = loturi_meta.get(cheie, [])
            if not meta_lot:
                continue

            parts = (
                obj.get("response", {})
                .get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [])
            )
            text_resp = "\n".join(p.get("text", "") for p in parts if "text" in p)
            lot_fictiv: list[Piesa] = [(m[0], m[1], m[2], "") for m in meta_lot]
            for lema, idx_b, tot_b, trad in parseaza_raspuns_piese(text_resp, lot_fictiv):
                bucati_colectate[lema][idx_b] = trad

    cale_progres_bucati = FOLDER_LUCRU / "progres_bucati.json"
    progres_serializat = {
        lema: {str(k): v for k, v in d.items()} for lema, d in bucati_colectate.items()
    }
    cale_progres_bucati.write_text(
        json.dumps(progres_serializat, ensure_ascii=False), encoding="utf-8"
    )

    incomplete = 0
    for lema, tot_b in total_asteptat_pe_lema.items():
        lipit = lipeste_bucati(bucati_colectate.get(lema, {}), tot_b)
        if lipit:
            rezultat_final.setdefault(lema, lipit)
        else:
            incomplete += 1

    toate_lemele_batch = len(meta.get("gratuite", {})) + len(total_asteptat_pe_lema)
    scrie_json_final(FISIER_IESIRE, rezultat_final)
    print(
        f"Asamblare batch completă: {toate_lemele_batch - incomplete:,}/"
        f"{toate_lemele_batch:,} intrări noi | {len(rezultat_final):,} leme totale "
        f"în {FISIER_IESIRE}"
    )
    if incomplete > 0:
        print(f"Notă: {incomplete:,} leme au avut o bucată lipsă. Rulează MOD_RULARE = 'direct' pentru ele.")


# =============================================================================
# MOD 4: RULARE DIRECTĂ LIVE (SALVEAZĂ PE BUCĂȚI ȘI LIPEȘTE LA FINAL)
# =============================================================================
def ruleaza_direct(piese: list[Piesa], gratuite: dict[str, str]):
    FOLDER_LUCRU.mkdir(parents=True, exist_ok=True)
    cale_progres_bucati = FOLDER_LUCRU / "progres_bucati.json"

    traduse_complete: dict[str, str] = dict(gratuite)
    if FISIER_IESIRE.exists():
        traduse_complete.update(json.loads(FISIER_IESIRE.read_text(encoding="utf-8")))

    bucati_colectate: dict[str, dict[int, str]] = defaultdict(dict)
    if cale_progres_bucati.exists():
        brut_prog = json.loads(cale_progres_bucati.read_text(encoding="utf-8"))
        for lema, d in brut_prog.items():
            for idx_str, val in d.items():
                bucati_colectate[lema][int(idx_str)] = val

    total_pe_lema: dict[str, int] = {}
    piese_ramase: list[Piesa] = []
    for piesa in piese:
        lema, idx_b, tot_b, _ = piesa
        total_pe_lema[lema] = tot_b
        if lema in traduse_complete:
            continue
        if idx_b in bucati_colectate.get(lema, {}):
            continue
        piese_ramase.append(piesa)

    loturi = construieste_loturi_adaptive(piese_ramase)
    print(f"Total leme gratuite local: {len(gratuite):,} | Piese de tradus acum: {len(piese_ramase):,}")
    afiseaza_statistica_loturi(loturi)

    if not loturi:
        scrie_json_final(FISIER_IESIRE, traduse_complete)
        print(f"Totul este deja tradus în: {FISIER_IESIRE}")
        return

    client = creeaza_client()
    config = creeaza_config_generare()

    litera_afisata = None
    for idx_lot, lot in enumerate(loturi, start=1):
        litera = litera_lemei(lot[0][0])
        if litera != litera_afisata:
            print(f"\n=== Litera {litera.upper()} ===")
            litera_afisata = litera

        prompt = construieste_mesaj_lot(lot)
        for incercare in range(4):
            try:
                resp = client.models.generate_content(model=MODEL_ID, contents=prompt, config=config)
                for lema, idx_b, tot_b, trad in parseaza_raspuns_piese(resp.text or "", lot):
                    bucati_colectate[lema][idx_b] = trad
                    lipit = lipeste_bucati(bucati_colectate[lema], tot_b)
                    if lipit:
                        traduse_complete[lema] = lipit
                break
            except Exception as e:
                if incercare < 3:
                    asteptare = 5 * (incercare + 1) if "429" in str(e) else 2 * (incercare + 1)
                    time.sleep(asteptare)
                else:
                    print(f"\n[Eroare lot {idx_lot}]: {e}")

        ultima_litera = (
            idx_lot == len(loturi)
            or litera_lemei(loturi[idx_lot][0][0]) != litera
        )
        if idx_lot % 5 == 0 or ultima_litera:
            serializat = {
                lema: {str(k): v for k, v in d.items()} for lema, d in bucati_colectate.items()
            }
            cale_progres_bucati.write_text(
                json.dumps(serializat, ensure_ascii=False), encoding="utf-8"
            )
            print(
                f"\rLot {idx_lot:,}/{len(loturi):,} | Leme complete: {len(traduse_complete):,}",
                end="",
                flush=True,
            )
        if ultima_litera:
            scrie_json_final(FISIER_IESIRE, traduse_complete)

        if PAUZA_INTRE_CERERI > 0:
            time.sleep(PAUZA_INTRE_CERERI)

    for lema, tot_b in total_pe_lema.items():
        if lema not in traduse_complete:
            lipit = lipeste_bucati(bucati_colectate.get(lema, {}), tot_b)
            if lipit:
                traduse_complete[lema] = lipit

    print()
    scrie_json_final(FISIER_IESIRE, traduse_complete)
    print(f"Gata! Salvat {len(traduse_complete):,} leme complete în: {FISIER_IESIRE}")


def main():
    if MOD_RULARE == "batch_import":
        importa_batch_jsonl()
        return

    fisiere_lipsa = [cale for cale in FISIERE_INTRARE if not cale.exists()]
    if fisiere_lipsa:
        print("Nu am găsit fișierul/fișierele de intrare:")
        for cale in fisiere_lipsa:
            print(f"  {cale}")
        return

    piese, gratuite, nr_sparte = incarca_intrari(FISIERE_INTRARE)

    if MOD_RULARE == "test":
        ruleaza_test(piese, gratuite, nr_sparte)
    elif MOD_RULARE == "batch_export":
        exporta_batch_jsonl(piese, gratuite)
    elif MOD_RULARE == "direct":
        ruleaza_direct(piese, gratuite)


if __name__ == "__main__":
    main()