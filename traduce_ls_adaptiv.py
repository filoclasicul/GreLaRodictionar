import argparse
import html
import json
import os
import re
import shutil
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from getpass import getpass
from pathlib import Path
from google import genai
from google.genai import types

# =============================================================================
# CONFIGURARE
# =============================================================================
API_KEY = os.getenv("GEMINI_API_KEY", "")

FOLDER_PROIECT = Path(__file__).resolve().parent
# Perseus Lexica is CC BY-SA; cite Perseus Digital Library when redistributing translations.
# Use the uploaded eng1 source for now; eng2 can be added later if needed.
FISIERE_INTRARE = [
    FOLDER_PROIECT / "lat.ls.perseus-eng1.xml",
]
FOLDER_LUCRU = FOLDER_PROIECT / "date_brute" / "lucru_latina"
FISIER_IESIRE = FOLDER_LUCRU / "latina_ro.json"
FOLDER_DICTIONAR_APLICATIE = FOLDER_PROIECT / "data" / "litere" / "lat"
FISIER_CATALOG = FOLDER_PROIECT / "data" / "litere" / "catalog.json"

# "direct"       -> traduce live prin API (cheia vine din GEMINI_API_KEY)
# "test"         -> traduce doar un eșantion mic (scurte + medii + o lemă mare spartă)
# "batch_export" -> generează .jsonl pentru Batch API (-50% preț)
# "batch_import" -> asamblează rezultatul descărcat din Batch API
# "conectare"    -> verifică cheia și modelul cu o singură cerere ieftină
MOD_RULARE = "direct"

FISIER_BATCH_REZULTAT = FOLDER_LUCRU / "batch_ls_output.jsonl"
MODEL_ID = "gemini-3.5-flash-lite"

# Plafon strict per cerere și per bucată de lemă:
MAX_LEME_LOT = 20            # maxim 20 de leme scurte într-o cerere
MAX_CARACTERE_LOT = 3200     # buget maxim de caractere per cerere
MAX_CARACTERE_BUCATA = 2600  # peste acest prag, o lemă mare se sparge în bucăți
PAUZA_INTRE_CERERI = 0.15    # pauză scurtă (secunde) ca să evite blocarea pe rată/minut

# =============================================================================
# PROMPT STRICT PENTRU TRADUCERE FIDELĂ 1:1
# =============================================================================
SYSTEM_PROMPT = (
    "Tradu în română numai explicațiile englezești dintr-un dicționar de latină, păstrând fiecare sens și nuanță, în ordinea sursei.\n"
    "Reguli stricte:\n"
    "1. Nu rezuma și nu omite niciun sens sau nuanță din textul primit. Nu adăuga explicații sau exemple.\n"
    "2. Fragmentele originale netraduse sunt înlocuite temporar cu marcaje de forma `[[KEEP_123]]`. Păstrează fiecare marcaj exact, o singură dată și în aceeași poziție/ordine; nu-l traduce și nu-l muta.\n"
    "3. Traducerile englezești ale citatelor fac parte din definiție și trebuie traduse. Citatele originale, bibliografia, greaca și codurile vor fi restaurate automat după răspuns.\n"
    "4. Păstrează netraduse cuvintele latinești/grecești și numele proprii care au rămas în explicație.\n"
    "5. Păstrează simbolurile din definiție, inclusiv `~` (înlocuitorul lemei), asteriscurile, parantezele, numerotările și etichetele de sens.\n"
    "6. Folosește infinitivul românesc la verbe (`to do` -> `a face`).\n"
    "7. Pentru fiecare linie `ID|text`, răspunde cu exact o linie `ID|traducere`, în aceeași ordine. ID-ul este doar identificator; nu-l traduce. Fără Markdown sau text suplimentar."
)

SYSTEM_PROMPT_SEGMENTAT = (
    "Tradu în română numai explicațiile englezești dintr-un dicționar de latină, păstrând sensurile și ordinea.\n"
    "Fiecare linie `PIESĂ.FRAGMENT|text` este un fragment consecutiv din definiție. Tradu textul fiecărei linii separat, "
    "folosind fragmentele vecine ale aceleiași piese drept context. Nu amesteca fragmente cu numere diferite de piesă.\n"
    "Nu adăuga și nu omite fragmente.\n"
    "Citatele originale, bibliografia, formele grecești și codurile au fost eliminate din textul trimis "
    "și vor fi restaurate automat în pozițiile originale; nu încerca să le ghicești.\n"
    "Păstrează netraduse cuvintele latinești/grecești, numele proprii, simbolurile, numerotările și etichetele de sens.\n"
    "Folosește infinitivul românesc la verbe (`to do` -> `a face`).\n"
    "Pentru fiecare linie de intrare răspunde cu exact o linie `PIESĂ.FRAGMENT|traducere`, folosind același ID o singură dată. "
    "Fără Markdown sau text suplimentar."
)

RE_TAGURI = re.compile(r"<[^>]+>")
ELEMENTE_XML_NETRADUSE = {
    "orth", "quote", "bibl", "author", "foreign", "etym", "pos",
    "itype", "gen", "case", "mood", "usg", "xr", "ref", "lbl", "cb", "pb",
}
RE_FRAGMENT_MARKER = re.compile(r"\[\[KEEP_(\d+)\]\]")
RE_OLD_FRAGMENT_MARKER = re.compile(r"\[\[R(\d+)\]\]")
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


def extrage_text_intrare_xml(
    element: ET.Element,
    fragmente_excluse: dict[str, str] | None = None,
    urmator_marker: list[int] | None = None,
) -> str:
    parti: list[str] = []

    def adauga_text(nod: ET.Element):
        tag = nume_local(nod)
        if tag in ELEMENTE_XML_NETRADUSE:
            if tag not in {"orth", "cb", "pb"} and fragmente_excluse is not None:
                fragment = re.sub(r"\s+", " ", "".join(nod.itertext())).strip()
                if fragment:
                    if urmator_marker is None:
                        index_marker = len(fragmente_excluse) + 1
                    else:
                        urmator_marker[0] += 1
                        index_marker = urmator_marker[0]
                    marker = f"[[KEEP_{index_marker}]]"
                    fragmente_excluse[marker] = fragment
                    parti.append(marker)
            return
        if tag == "sense" and nod.attrib.get("n"):
            parti.append(f"{nod.attrib['n']}.")
        if nod.text:
            parti.append(nod.text)
        idx_copil = 0
        while idx_copil < len(nod):
            copil = nod[idx_copil]
            tag_copil = nume_local(copil)
            grup = [copil]
            if tag_copil in ELEMENTE_XML_NETRADUSE and tag_copil not in {"orth", "cb", "pb"}:
                idx_urmator = idx_copil + 1
                while idx_urmator < len(nod):
                    urmator = nod[idx_urmator]
                    tag_urmator = nume_local(urmator)
                    if tag_urmator not in ELEMENTE_XML_NETRADUSE or tag_urmator in {"orth", "cb", "pb"}:
                        break
                    grup.append(urmator)
                    idx_urmator += 1
            if len(grup) > 1 and fragmente_excluse is not None:
                continut_grup: list[str] = []
                for idx_grup, element_grup in enumerate(grup):
                    if idx_grup:
                        continut_grup.append(grup[idx_grup - 1].tail or " ")
                    continut_grup.append("".join(element_grup.itertext()))
                fragment = re.sub(r"\s+", " ", "".join(continut_grup)).strip()
                if fragment:
                    if urmator_marker is None:
                        index_marker = len(fragmente_excluse) + 1
                    else:
                        urmator_marker[0] += 1
                        index_marker = urmator_marker[0]
                    marker = f"[[KEEP_{index_marker}]]"
                    fragmente_excluse[marker] = fragment
                    parti.append(marker)
                    ultim = grup[-1]
                    coada = ultim.tail or ""
                    if not (
                        nume_local(ultim) in ELEMENTE_XML_NETRADUSE
                        and not coada.strip().strip(".,;:")
                    ) and coada:
                        parti.append(coada)
                    idx_copil += len(grup)
                    continue
            adauga_text(copil)
            coada = copil.tail or ""
            if (
                tag_copil in ELEMENTE_XML_NETRADUSE
                and not coada.strip().strip(".,;:")
            ):
                idx_copil += 1
                continue
            if coada:
                parti.append(coada)
            idx_copil += 1

    adauga_text(element)
    text = re.sub(r"^[\s,;:]+", "", re.sub(r"\s+", " ", " ".join(parti))).strip()
    text = re.sub(r"\s+([,;.:)])", r"\1", text)
    text = re.sub(r":\s*((?:[IVX]+|[A-Z]|\d+)\.)", r". \1", text)
    return re.sub(r"([,:;])\s*[,:;]+", r"\1", text)


def extrage_forme_intrare_xml(element: ET.Element) -> list[str]:
    forme = []
    for nod in element.iter():
        if nume_local(nod) == "orth":
            forma = re.sub(r"\s+", " ", "".join(nod.itertext())).strip()
            if forma and forma not in forme:
                forme.append(forma)
    return forme


def incarca_intrari(
    cai: Path | list[Path],
) -> tuple[
    list[Piesa],
    dict[str, str],
    int,
    dict[str, list[str]],
    dict[str, dict[str, str]],
]:
    if isinstance(cai, Path):
        cai = [cai]

    intrari: dict[str, object] = {}
    fragmente_excluse: dict[str, dict[str, str]] = {}
    urmator_marker = [0]
    for cale in cai:
        if cale.suffix.lower() == ".xml":
            for _, element in ET.iterparse(cale, events=("end",)):
                if nume_local(element) != "entryfree":
                    continue
                lema = str(element.attrib.get("key") or "").strip()
                if lema:
                    fragmente: dict[str, str] = {}
                    intrari[lema] = {
                        "text": extrage_text_intrare_xml(
                            element,
                            fragmente,
                            urmator_marker,
                        ),
                        "variante": extrage_forme_intrare_xml(element),
                    }
                    if fragmente:
                        fragmente_excluse[lema] = fragmente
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
    forme: dict[str, list[str]] = {}
    nr_sparte = 0

    for lema, val in intrari.items():
        if isinstance(val, dict):
            raw_forms = val.get("variante", val.get("forme", val.get("forms", [])))
            if isinstance(raw_forms, list):
                forme[lema] = list(dict.fromkeys(str(forma).strip() for forma in raw_forms if str(forma).strip()))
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

    # Ordine alfabetică strictă; piesele aceleiași leme rămân consecutive și în ordinea lor.
    prima_aparitie = {lema: poz for poz, lema in reversed(list(enumerate(p[0] for p in piese)))}
    piese.sort(key=lambda p: (cheie_sortare_lema(p[0]), prima_aparitie[p[0]], p[1]))

    return piese, gratuite, nr_sparte, forme, fragmente_excluse


def cheie_sortare_lema(lema: str) -> str:
    decompozit = unicodedata.normalize("NFKD", lema.casefold())
    fara_accente = "".join(caracter for caracter in decompozit if not unicodedata.combining(caracter))
    return fara_accente.lstrip("'’`-")


def litera_lemei(lema: str) -> str:
    return next((c for c in cheie_sortare_lema(lema) if c.isalpha()), "#")


def construieste_loturi_adaptive(piese: list[Piesa]) -> list[list[Piesa]]:
    loturi: list[list[Piesa]] = []
    lot_curent: list[Piesa] = []
    caractere_curente = 0
    litera_curenta = ""

    for piesa in piese:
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


def segmenteaza_lot(lot: list[Piesa]) -> tuple[
    list[tuple[int, int, str]],
    list[list[tuple[str, str]]],
]:
    segmente: list[tuple[int, int, str]] = []
    planuri: list[list[tuple[str, str]]] = []

    for idx_piesa, piesa in enumerate(lot):
        sursa = piesa[3]
        plan: list[tuple[str, str]] = []
        cursor = 0
        id_segment_piesa = 0

        def adauga_text_brut(fragment: str):
            nonlocal id_segment_piesa
            if not fragment.strip():
                if fragment:
                    plan.append(("literal", fragment))
                return

            inceput = len(fragment) - len(fragment.lstrip())
            final = len(fragment.rstrip())
            text = fragment[inceput:final]
            if inceput:
                plan.append(("literal", fragment[:inceput]))

            id_segment_piesa += 1
            segmente.append((idx_piesa + 1, id_segment_piesa, text))
            plan.append(("segment", f"{idx_piesa + 1}.{id_segment_piesa}"))

            if final < len(fragment):
                plan.append(("literal", fragment[final:]))

        for marker in RE_FRAGMENT_MARKER.finditer(sursa):
            adauga_text_brut(sursa[cursor:marker.start()])
            plan.append(("literal", marker.group(0)))
            cursor = marker.end()
        adauga_text_brut(sursa[cursor:])
        planuri.append(plan)

    return segmente, planuri


def construieste_mesaj_segmentat(segmente: list[tuple[int, int, str]]) -> str:
    return "\n".join(
        f"{idx_piesa}.{idx_segment}|{text}"
        for idx_piesa, idx_segment, text in segmente
    )


def parseaza_raspuns_segmentat(
    text: str,
    lot: list[Piesa],
    segmente: list[tuple[int, int, str]],
    planuri: list[list[tuple[str, str]]],
) -> list[tuple[str, int, int, str]]:
    asteptate = {(idx_piesa, idx_segment) for idx_piesa, idx_segment, _ in segmente}
    traduceri: dict[tuple[int, int], str] = {}

    for linie in text.splitlines():
        potrivire = re.match(r"^(\d+)\.(\d+)\s*\|\s*(.*?)\s*$", linie.strip())
        if not potrivire:
            continue
        id_segment = (int(potrivire.group(1)), int(potrivire.group(2)))
        id_afisat = f"{id_segment[0]}.{id_segment[1]}"
        traducere = potrivire.group(3).strip()
        if id_segment not in asteptate:
            raise ValueError(f"Gemini a returnat ID-ul de fragment neașteptat {id_afisat}.")
        if id_segment in traduceri:
            raise ValueError(f"Gemini a returnat de mai multe ori fragmentul {id_afisat}.")
        if not traducere:
            raise ValueError(f"Gemini a returnat traducerea goală pentru fragmentul {id_afisat}.")
        traduceri[id_segment] = traducere

    lipsa = sorted(asteptate - traduceri.keys())
    if lipsa:
        lista_lipsa = ", ".join(f"{piesa}.{segment}" for piesa, segment in lipsa[:12])
        sufix = "…" if len(lipsa) > 12 else ""
        raise ValueError(f"Gemini a omis fragmentele de text {lista_lipsa}{sufix}.")

    rezultat = []
    for idx_piesa, piesa in enumerate(lot):
        parti = []
        for tip, valoare in planuri[idx_piesa]:
            if tip == "segment":
                id_segment = tuple(int(parte) for parte in valoare.split("."))
                parti.append(traduceri[id_segment])
            else:
                parti.append(valoare)
        rezultat.append((piesa[0], piesa[1], piesa[2], "".join(parti)))
    return rezultat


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
            lema, idx_b, tot_b, sursa = lot[idx - 1]
            marcaje_sursa = RE_FRAGMENT_MARKER.findall(sursa)
            marcaje_traducere = RE_FRAGMENT_MARKER.findall(trad)
            if marcaje_sursa != marcaje_traducere:
                reparat = False
                if len(marcaje_sursa) == len(marcaje_traducere) + 1:
                    marker = f"[[KEEP_{marcaje_sursa[0]}]]"
                    if marcaje_sursa[1:] == marcaje_traducere and sursa.startswith(marker):
                        rest_sursa = sursa[len(marker):]
                        separator = rest_sursa[:len(rest_sursa) - len(rest_sursa.lstrip())]
                        trad = marker + separator + trad
                        reparat = True
                    elif marcaje_sursa[:-1] == marcaje_traducere and sursa.endswith(marker):
                        rest_sursa = sursa[:-len(marker)]
                        separator = rest_sursa[len(rest_sursa.rstrip()):]
                        trad = trad + separator + marker
                        reparat = True
                if reparat:
                    print(
                        f"Gemini a omis un marcaj de margine pentru {lema!r}; "
                        "marcajul a fost reatașat în poziția originală.",
                        flush=True,
                    )
                    marcaje_traducere = RE_FRAGMENT_MARKER.findall(trad)
            if marcaje_sursa != marcaje_traducere or RE_OLD_FRAGMENT_MARKER.search(trad):
                raise ValueError(
                    f"Răspunsul pentru lema {lema!r}, bucata {idx_b + 1}/{tot_b} "
                    f"(linia {idx} din lot) a modificat sau a omis marcajele "
                    "fragmentelor excluse."
                )
            rezultat.append((lema, idx_b, tot_b, trad))
    return rezultat


def migreaza_marcaje_vechi(text: str) -> str:
    return RE_OLD_FRAGMENT_MARKER.sub(
        lambda match: f"[[KEEP_{int(match.group(1))}]]",
        text,
    )


def este_eroare_cota_sau_billing(eroare: Exception) -> bool:
    cod = getattr(eroare, "code", None)
    if cod is None:
        cod = getattr(eroare, "status_code", None)
    try:
        cod = int(cod)
    except (TypeError, ValueError):
        cod = None

    text = " ".join(
        str(valoare)
        for valoare in (
            eroare,
            getattr(eroare, "status", ""),
            getattr(eroare, "message", ""),
        )
    ).casefold()
    if cod in {402, 403, 429}:
        return True
    if any(
        indicator in text
        for indicator in (
            "free_tier",
            "free tier",
            "billing",
            "payment required",
            "insufficient credit",
            "credits exhausted",
            "credit balance",
            "permission_denied",
            "permission denied",
            "unauthenticated",
            "invalid api key",
            "api key not valid",
            "resource_exhausted",
        )
    ):
        return True
    return "quota" in text and any(
        indicator in text
        for indicator in ("exceed", "exhaust", "insufficient", "limit")
    )


def restaureaza_fragmente_excluse(
    text: str,
    fragmente: dict[str, str],
) -> str:
    for marker, fragment in fragmente.items():
        if text.count(marker) != 1:
            raise ValueError(f"Marcajul de restaurare {marker} lipsește sau apare de mai multe ori.")
        text = text.replace(marker, fragment, 1)
    if RE_FRAGMENT_MARKER.search(text):
        raise ValueError("Au rămas marcaje de restaurare nerecunoscute în definiție.")
    return text


def contine_fragmente_restaurate(text: str, fragmente: dict[str, str]) -> bool:
    aparitii_necesare: dict[str, int] = defaultdict(int)
    for fragment in fragmente.values():
        aparitii_necesare[fragment] += 1
    return all(text.count(fragment) >= nr for fragment, nr in aparitii_necesare.items())


def elimina_traduceri_cu_fragmente_lipsa(
    traduceri: dict[str, str],
    fragmente_excluse: dict[str, dict[str, str]],
):
    for lema in set(traduceri) & set(fragmente_excluse):
        if not contine_fragmente_restaurate(traduceri[lema], fragmente_excluse[lema]):
            del traduceri[lema]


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


def incarca_traduceri_publicate(lema_cautate: set[str]) -> dict[str, str]:
    traduceri: dict[str, str] = {}
    for cale in FOLDER_DICTIONAR_APLICATIE.glob("*.json"):
        intrari = json.loads(cale.read_text(encoding="utf-8"))
        if not isinstance(intrari, dict):
            raise TypeError(f"Fișierul de dicționar nu conține un obiect JSON: {cale}")
        for lema, intrare in intrari.items():
            if lema not in lema_cautate or not isinstance(intrare, dict):
                continue
            definitie = intrare.get("definitie_ro")
            if definitie:
                traduceri[lema] = extrage_text_brut(definitie)
    return traduceri


def publica_dictionar_aplicatie(
    traduceri: dict[str, str],
    forme: dict[str, list[str]] | None = None,
    suprascrie_definitii: bool = False,
):
    FOLDER_DICTIONAR_APLICATIE.mkdir(parents=True, exist_ok=True)
    forme = forme or {}
    grupuri: dict[str, dict[str, str]] = defaultdict(dict)
    for lema, traducere in traduceri.items():
        litera = litera_lemei(lema)
        if litera.isalpha():
            grupuri[litera][lema] = traducere

    litere_publicate: set[str] = set()
    for litera, intrari_noi in grupuri.items():
        cale = FOLDER_DICTIONAR_APLICATIE / f"{litera}.json"
        existente = json.loads(cale.read_text(encoding="utf-8")) if cale.exists() else {}
        if not isinstance(existente, dict):
            raise TypeError(f"Fișierul de dicționar nu conține un obiect JSON: {cale}")

        for lema, traducere in intrari_noi.items():
            intrare = existente.get(lema)
            if intrare is None:
                intrare = {"definitie_ro": traducere, "paradigma": []}
                existente[lema] = intrare
            elif isinstance(intrare, dict) and (
                suprascrie_definitii or not intrare.get("definitie_ro")
            ):
                intrare["definitie_ro"] = traducere

            if isinstance(intrare, dict) and forme.get(lema):
                forme_existente = intrare.get("variante", [])
                if isinstance(forme_existente, str):
                    forme_existente = [forme_existente]
                if not isinstance(forme_existente, list):
                    forme_existente = []
                intrare["variante"] = list(dict.fromkeys(
                    [*forme_existente, *forme[lema]]
                ))

        existente = dict(sorted(existente.items(), key=lambda item: cheie_sortare_lema(item[0])))
        cale_temporara = cale.with_suffix(cale.suffix + ".tmp")
        cale_temporara.write_text(
            json.dumps(existente, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        cale_temporara.replace(cale)
        litere_publicate.add(litera)

    if litere_publicate:
        catalog = json.loads(FISIER_CATALOG.read_text(encoding="utf-8"))
        catalog["lat"] = sorted(set(catalog["lat"]) | litere_publicate)
        cale_temporara = FISIER_CATALOG.with_suffix(FISIER_CATALOG.suffix + ".tmp")
        cale_temporara.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        cale_temporara.replace(FISIER_CATALOG)


def creeaza_client() -> genai.Client:
    api_key = API_KEY.strip() or getpass("Gemini API key (Google AI Studio): ").strip()
    if not api_key:
        raise ValueError("Cheia Gemini API nu poate fi goală.")
    return genai.Client(api_key=api_key)


def creeaza_config_generare(
    system_instruction: str = SYSTEM_PROMPT,
) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=system_instruction,
        max_output_tokens=8192,
        thinking_config=types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.MINIMAL
        ),
    )


def verifica_conexiune_genai():
    client = creeaza_client()
    lot_test: list[Piesa] = [("aqua", 0, 1, "water")]
    segmente, planuri = segmenteaza_lot(lot_test)
    try:
        raspuns = client.models.generate_content(
            model=MODEL_ID,
            contents=construieste_mesaj_segmentat(segmente),
            config=creeaza_config_generare(SYSTEM_PROMPT_SEGMENTAT),
        )
    except Exception as e:
        if este_eroare_cota_sau_billing(e):
            raise SystemExit(
                "ATENȚIE: Google AI Studio a semnalat o problemă de cotă, limită "
                f"de rată, credit, billing sau permisiuni. Nu se reîncearcă. Detalii: {e}"
            ) from e
        raise
    traduceri = parseaza_raspuns_segmentat(
        raspuns.text or "",
        lot_test,
        segmente,
        planuri,
    )
    if not traduceri:
        raise RuntimeError(
            f"Gemini a răspuns, dar formatul nu este cel așteptat: {raspuns.text!r}"
        )
    print(f"Conexiune Gemini reușită ({MODEL_ID}): {traduceri[0][3]}")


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
    config = creeaza_config_generare(SYSTEM_PROMPT_SEGMENTAT)

    tok_in_test = 0
    tok_out_test = 0
    car_test = 0

    for nume_grup, lot in [("SCURTE", lot_scurt), ("MEDII", lot_mediu)]:
        if not lot:
            continue
        segmente, planuri = segmenteaza_lot(lot)
        resp = client.models.generate_content(
            model=MODEL_ID,
            contents=construieste_mesaj_segmentat(segmente),
            config=config,
        )
        parsate = parseaza_raspuns_segmentat(resp.text or "", lot, segmente, planuri)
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
            lot_piesa = [piesa]
            segmente, planuri = segmenteaza_lot(lot_piesa)
            resp = client.models.generate_content(
                model=MODEL_ID,
                contents=construieste_mesaj_segmentat(segmente),
                config=config,
            )
            parsate = parseaza_raspuns_segmentat(
                resp.text or "",
                lot_piesa,
                segmente,
                planuri,
            )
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
    cost_std = tot_in_m * 0.30 + tot_out_m * 2.50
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
def exporta_batch_jsonl(
    piese: list[Piesa],
    gratuite: dict[str, str],
    forme: dict[str, list[str]],
    fragmente_excluse: dict[str, dict[str, str]],
):
    FOLDER_LUCRU.mkdir(parents=True, exist_ok=True)
    cale_jsonl = FOLDER_LUCRU / "batch_ls_input.jsonl"
    cale_index = FOLDER_LUCRU / "batch_ls_index.json"

    deja_salvate = incarca_traduceri_publicate({p[0] for p in piese})
    if FISIER_IESIRE.exists():
        deja_salvate.update(json.loads(FISIER_IESIRE.read_text(encoding="utf-8")))
    elimina_traduceri_cu_fragmente_lipsa(deja_salvate, fragmente_excluse)
    piese = [piesa for piesa in piese if piesa[0] not in deja_salvate]
    gratuite = {
        lema: trad
        for lema, trad in gratuite.items()
        if lema not in deja_salvate
    }
    leme_exportate = set(gratuite) | {piesa[0] for piesa in piese}
    forme_exportate = {
        lema: forme[lema]
        for lema in leme_exportate
        if forme.get(lema)
    }
    fragmente_exportate = {
        lema: fragmente_excluse[lema]
        for lema in leme_exportate
        if fragmente_excluse.get(lema)
    }

    loturi = construieste_loturi_adaptive(piese)
    afiseaza_statistica_loturi(loturi)
    index_loturi: dict[str, list[list]] = {}

    with open(cale_jsonl, "w", encoding="utf-8") as out:
        for i, lot in enumerate(loturi, start=1):
            cheie_lot = f"lot_{i:05d}"
            index_loturi[cheie_lot] = [
                [p[0], p[1], p[2], RE_FRAGMENT_MARKER.findall(p[3])]
                for p in lot
            ]
            linie_req = {
                "key": cheie_lot,
                "request": {
                    "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": construieste_mesaj_lot(lot)}]}],
                    "generationConfig": {
                        "maxOutputTokens": 8192,
                        "thinkingConfig": {"thinkingLevel": "MINIMAL"},
                    },
                },
            }
            out.write(json.dumps(linie_req, ensure_ascii=False) + "\n")

    cale_index.write_text(
        json.dumps(
            {
                "gratuite": gratuite,
                "loturi": index_loturi,
                "forme": forme_exportate,
                "fragmente_excluse": fragmente_exportate,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"Exportat {len(loturi):,} loturi adaptive ({len(piese):,} piese) în: {cale_jsonl}")


def importa_batch_jsonl():
    cale_index = FOLDER_LUCRU / "batch_ls_index.json"
    if not cale_index.exists() or not FISIER_BATCH_REZULTAT.exists():
        print("Lipsește fișierul index sau rezultatul batch.")
        return

    meta = json.loads(cale_index.read_text(encoding="utf-8"))
    fragmente_excluse: dict[str, dict[str, str]] = meta.get("fragmente_excluse", {})
    rezultat_final: dict[str, str] = {}
    if FISIER_IESIRE.exists():
        rezultat_final.update(json.loads(FISIER_IESIRE.read_text(encoding="utf-8")))
    elimina_traduceri_cu_fragmente_lipsa(rezultat_final, fragmente_excluse)
    for lema, trad in meta.get("gratuite", {}).items():
        rezultat_final.setdefault(lema, trad)
    loturi_meta: dict[str, list[list]] = meta.get("loturi", {})

    bucati_colectate: dict[str, dict[int, str]] = defaultdict(dict)
    total_asteptat_pe_lema: dict[str, int] = {}

    for lista_piese in loturi_meta.values():
        for piesa_meta in lista_piese:
            lema, _, tot_b = piesa_meta[:3]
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
            lot_fictiv: list[Piesa] = []
            for m in meta_lot:
                marcaje = " ".join(f"[[KEEP_{cod}]]" for cod in m[3]) if len(m) > 3 else ""
                lot_fictiv.append((m[0], m[1], m[2], marcaje))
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
            rezultat_final.setdefault(
                lema,
                restaureaza_fragmente_excluse(
                    lipit,
                    fragmente_excluse.get(lema, {}),
                ),
            )
        else:
            incomplete += 1

    toate_lemele_batch = len(meta.get("gratuite", {})) + len(total_asteptat_pe_lema)
    scrie_json_final(FISIER_IESIRE, rezultat_final)
    publica_dictionar_aplicatie(rezultat_final, meta.get("forme", {}))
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
def ruleaza_direct(
    piese: list[Piesa],
    gratuite: dict[str, str],
    forme: dict[str, list[str]],
    fragmente_excluse: dict[str, dict[str, str]],
    resetare_totala: bool = False,
):
    FOLDER_LUCRU.mkdir(parents=True, exist_ok=True)
    cale_progres_bucati = FOLDER_LUCRU / "progres_bucati.json"
    cale_jurnal_loturi = FOLDER_LUCRU / "progres_loturi.jsonl"
    cale_traduceri_live = FOLDER_LUCRU / "latina_ro_live.jsonl"
    leme_sursa = {p[0] for p in piese} | set(gratuite)

    traduse_complete = (
        {}
        if resetare_totala
        else incarca_traduceri_publicate({p[0] for p in piese})
    )
    traduse_complete.update(gratuite)
    if not resetare_totala and FISIER_IESIRE.exists():
        traduceri_salvate = json.loads(FISIER_IESIRE.read_text(encoding="utf-8"))
        elimina_traduceri_cu_fragmente_lipsa(traduceri_salvate, fragmente_excluse)
        traduse_complete.update(traduceri_salvate)

    traduceri_live: dict[str, str] = {}
    if not resetare_totala and cale_traduceri_live.exists():
        with open(cale_traduceri_live, "r", encoding="utf-8") as jurnal:
            for linie in jurnal:
                if not linie.endswith("\n"):
                    break
                if not linie.strip():
                    continue
                inregistrare = json.loads(linie)
                lema = inregistrare.get("lema")
                definitie = inregistrare.get("definitie_ro")
                if lema in leme_sursa and isinstance(definitie, str) and definitie:
                    traduceri_live[lema] = definitie
    elimina_traduceri_cu_fragmente_lipsa(traduceri_live, fragmente_excluse)
    traduse_complete.update(traduceri_live)

    def salveaza_traduceri_live(inregistrari: list[tuple[str, str]]):
        if not inregistrari:
            return
        with open(cale_traduceri_live, "a", encoding="utf-8") as jurnal:
            for lema, definitie in inregistrari:
                jurnal.write(
                    json.dumps(
                        {"lema": lema, "definitie_ro": definitie},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
            jurnal.flush()

    bucati_colectate: dict[str, dict[int, str]] = defaultdict(dict)
    surse_dupa_piesa = {(p[0], p[1]): p[3] for p in piese}
    if not resetare_totala and cale_progres_bucati.exists():
        brut_prog = json.loads(cale_progres_bucati.read_text(encoding="utf-8"))
        for lema, d in brut_prog.items():
            for idx_str, val in d.items():
                idx_b = int(idx_str)
                sursa = surse_dupa_piesa.get((lema, idx_b))
                if sursa is None:
                    continue
                val = migreaza_marcaje_vechi(val)
                if RE_FRAGMENT_MARKER.findall(sursa) != RE_FRAGMENT_MARKER.findall(val):
                    continue
                bucati_colectate[lema][idx_b] = val
    if not resetare_totala and cale_jurnal_loturi.exists():
        with open(cale_jurnal_loturi, "r", encoding="utf-8") as jurnal:
            for linie in jurnal:
                if not linie.endswith("\n"):
                    break
                if not linie.strip():
                    continue
                lot_salvat = json.loads(linie)
                for lema, bucati in lot_salvat.items():
                    for idx_str, val in bucati.items():
                        idx_b = int(idx_str)
                        sursa = surse_dupa_piesa.get((lema, idx_b))
                        if sursa is None:
                            continue
                        val = migreaza_marcaje_vechi(val)
                        if RE_FRAGMENT_MARKER.findall(sursa) != RE_FRAGMENT_MARKER.findall(val):
                            continue
                        bucati_colectate[lema][idx_b] = val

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

    for lema, tot_b in total_pe_lema.items():
        if lema not in traduse_complete:
            lipit = lipeste_bucati(bucati_colectate.get(lema, {}), tot_b)
            if lipit:
                traduse_complete[lema] = restaureaza_fragmente_excluse(
                    lipit,
                    fragmente_excluse.get(lema, {}),
                )

    leme_complete = set(traduse_complete) & leme_sursa
    lipsa_din_jurnal_live = [
        (lema, traduse_complete[lema])
        for lema in sorted(leme_complete - traduceri_live.keys(), key=cheie_sortare_lema)
    ]
    salveaza_traduceri_live(lipsa_din_jurnal_live)
    traduceri_live.update(lipsa_din_jurnal_live)

    if leme_complete:
        traduceri_de_publicat = {
            lema: traduse_complete[lema]
            for lema in leme_complete
        }
        publica_dictionar_aplicatie(
            traduceri_de_publicat,
            forme,
            suprascrie_definitii=resetare_totala,
        )

    loturi = construieste_loturi_adaptive(piese_ramase)
    print(f"Total leme gratuite local: {len(gratuite):,} | Piese de tradus acum: {len(piese_ramase):,}")
    afiseaza_statistica_loturi(loturi)
    print(
        f"Intrări complete: {len(leme_complete):,}/{len(leme_sursa):,} | "
        f"Rezultate live: {cale_traduceri_live}",
        flush=True,
    )

    if not loturi:
        scrie_json_final(FISIER_IESIRE, traduse_complete)
        publica_dictionar_aplicatie(
            traduse_complete,
            forme,
            suprascrie_definitii=resetare_totala,
        )
        print(f"Totul este deja tradus în: {FISIER_IESIRE}")
        return

    client = creeaza_client()
    config = creeaza_config_generare(SYSTEM_PROMPT_SEGMENTAT)

    litera_afisata = None
    for idx_lot, lot in enumerate(loturi, start=1):
        litera = litera_lemei(lot[0][0])
        if litera != litera_afisata:
            print(f"\n=== Litera {litera.upper()} ===")
            litera_afisata = litera

        leme_lot = list(dict.fromkeys(p[0] for p in lot))
        interval_leme = leme_lot[0] if len(leme_lot) == 1 else f"{leme_lot[0]} – {leme_lot[-1]}"
        print(
            f"Lot {idx_lot:,}/{len(loturi):,} în lucru | "
            f"leme: {interval_leme} | completate: {len(leme_complete):,}/{len(leme_sursa):,}",
            flush=True,
        )
        segmente, planuri = segmenteaza_lot(lot)
        prompt = construieste_mesaj_segmentat(segmente)
        piese_traduse = (
            parseaza_raspuns_segmentat("", lot, segmente, planuri)
            if not segmente
            else None
        )
        ultima_eroare = None
        if segmente:
            for incercare in range(4):
                try:
                    resp = client.models.generate_content(
                        model=MODEL_ID,
                        contents=prompt,
                        config=config,
                    )
                    parsate = parseaza_raspuns_segmentat(
                        resp.text or "",
                        lot,
                        segmente,
                        planuri,
                    )
                    asteptate = [(p[0], p[1], p[2]) for p in lot]
                    primite = [(p[0], p[1], p[2]) for p in parsate]
                    if primite != asteptate:
                        raise ValueError(
                            "Răspunsul Gemini nu conține exact piesele lotului, "
                            "în ordinea cerută."
                        )
                    piese_traduse = parsate
                    break
                except Exception as e:
                    if este_eroare_cota_sau_billing(e):
                        scrie_json_final(FISIER_IESIRE, traduse_complete)
                        print(
                            "\nATENȚIE: Google AI Studio a semnalat o problemă de cotă, "
                            "limită de rată, credit, billing sau permisiuni. Rularea "
                            "se oprește acum; nu se mai trimit cereri și nu se "
                            "folosește alt serviciu. "
                            f"Progresul valid a fost păstrat. Detalii: {e}",
                            flush=True,
                        )
                        raise SystemExit(1)
                    ultima_eroare = e
                    if incercare < 3:
                        print(
                            f"  Încercarea {incercare + 1}/4 eșuată: {e}; reîncerc.",
                            flush=True,
                        )
                        asteptare = (
                            5 * (incercare + 1)
                            if "429" in str(e)
                            else 2 * (incercare + 1)
                        )
                        time.sleep(asteptare)

        if piese_traduse is None:
            scrie_json_final(FISIER_IESIRE, traduse_complete)
            raise RuntimeError(
                f"Lotul {idx_lot} nu a primit un răspuns valid după 4 încercări: "
                f"{ultima_eroare}. Lotul nu a fost salvat ca tradus. "
                f"Progresul valid este păstrat; rulează din nou scriptul pentru reluare."
            )
        else:
            lot_salvat: dict[str, dict[str, str]] = defaultdict(dict)
            for lema, idx_b, _, trad in piese_traduse:
                lot_salvat[lema][str(idx_b)] = trad
            with open(cale_jurnal_loturi, "a", encoding="utf-8") as jurnal:
                jurnal.write(json.dumps(lot_salvat, ensure_ascii=False) + "\n")
                jurnal.flush()

            completate_nou: list[tuple[str, str]] = []
            for lema, idx_b, tot_b, trad in piese_traduse:
                bucati_colectate[lema][idx_b] = trad
                lipit = lipeste_bucati(bucati_colectate[lema], tot_b)
                if lipit:
                    definitie = restaureaza_fragmente_excluse(
                        lipit,
                        fragmente_excluse.get(lema, {}),
                    )
                    traduse_complete[lema] = definitie
                    leme_complete.add(lema)
                    if lema not in traduceri_live:
                        completate_nou.append((lema, definitie))
                        traduceri_live[lema] = definitie
            salveaza_traduceri_live(completate_nou)
            if completate_nou:
                traduceri_lot = dict(completate_nou)
                publica_dictionar_aplicatie(
                    traduceri_lot,
                    forme,
                    suprascrie_definitii=resetare_totala,
                )
                fisiere_litere = sorted({
                    FOLDER_DICTIONAR_APLICATIE / f"{litera_lemei(lema)}.json"
                    for lema in traduceri_lot
                    if litera_lemei(lema).isalpha()
                })
                print(
                    "  Definiții complete publicate în: "
                    + ", ".join(str(cale) for cale in fisiere_litere),
                    flush=True,
                )
            print(
                f"Lot {idx_lot:,}/{len(loturi):,} salvat | "
                f"intrări complete: {len(leme_complete):,}/{len(leme_sursa):,} | "
                f"definiții noi în acest lot: {len(completate_nou):,}",
                flush=True,
            )

        ultima_litera = (
            idx_lot == len(loturi)
            or litera_lemei(loturi[idx_lot][0][0]) != litera
        )
        if idx_lot % 5 == 0 or ultima_litera:
            serializat = {
                lema: {str(k): v for k, v in d.items()} for lema, d in bucati_colectate.items()
            }
            cale_progres_temporar = cale_progres_bucati.with_suffix(".json.tmp")
            cale_progres_temporar.write_text(
                json.dumps(serializat, ensure_ascii=False),
                encoding="utf-8",
            )
            cale_progres_temporar.replace(cale_progres_bucati)
            if cale_jurnal_loturi.exists():
                cale_jurnal_loturi.write_text("", encoding="utf-8")
        if ultima_litera:
            scrie_json_final(FISIER_IESIRE, traduse_complete)

        if PAUZA_INTRE_CERERI > 0:
            time.sleep(PAUZA_INTRE_CERERI)

    for lema, tot_b in total_pe_lema.items():
        if lema not in traduse_complete:
            lipit = lipeste_bucati(bucati_colectate.get(lema, {}), tot_b)
            if lipit:
                traduse_complete[lema] = restaureaza_fragmente_excluse(
                    lipit,
                    fragmente_excluse.get(lema, {}),
                )

    print()
    scrie_json_final(FISIER_IESIRE, traduse_complete)
    leme_netraduse = sorted(
        {piesa[0] for piesa in piese} - traduse_complete.keys(),
        key=cheie_sortare_lema,
    )
    if leme_netraduse:
        exemple = ", ".join(leme_netraduse[:10])
        raise RuntimeError(
            f"Traducerea este incompletă: {len(leme_netraduse):,} leme lipsesc "
            f"({exemple}). Progresul a fost salvat; rulează din nou scriptul."
        )
    publica_dictionar_aplicatie(
        traduse_complete,
        forme,
        suprascrie_definitii=resetare_totala,
    )
    print(f"Gata! Salvat {len(traduse_complete):,} leme complete în: {FISIER_IESIRE}")


def sterge_progres_direct():
    cai_progres = (
        FISIER_IESIRE,
        FISIER_IESIRE.with_suffix(FISIER_IESIRE.suffix + ".tmp"),
        FOLDER_LUCRU / "progres_bucati.json",
        FOLDER_LUCRU / "progres_bucati.json.tmp",
        FOLDER_LUCRU / "progres_loturi.jsonl",
        FOLDER_LUCRU / "latina_ro_live.jsonl",
    )
    sterse = []
    for cale in cai_progres:
        if cale.exists():
            cale.unlink()
            sterse.append(cale.name)
    fisiere_litere = sorted(FOLDER_DICTIONAR_APLICATIE.glob("*.json"))
    if fisiere_litere:
        copie = FOLDER_LUCRU / f"copie_inainte_de_reset_{time.strftime('%Y%m%d_%H%M%S')}"
        copie.mkdir(parents=True, exist_ok=True)
        for fisier in fisiere_litere:
            shutil.copy2(fisier, copie / fisier.name)
            fisier.write_text("{}\n", encoding="utf-8")
        sterse.append(f"{len(fisiere_litere)} fișiere de litere golite (copie în {copie.name})")
    print(
        "Reset complet: "
        + (", ".join(sterse) if sterse else "nu existau fișiere de progres")
        + ". Traducerea va începe de la prima lemă din XML."
    )


def main():
    parser = argparse.ArgumentParser(description="Tradu dicționarul latin cu Gemini.")
    parser.add_argument(
        "--restart-from-a1",
        action="store_true",
        help="șterge progresul Direct și retraduce sursa de la prima lemă",
    )
    args = parser.parse_args()
    if args.restart_from_a1 and MOD_RULARE != "direct":
        parser.error("--restart-from-a1 este disponibil numai în modul direct.")

    if MOD_RULARE == "conectare":
        verifica_conexiune_genai()
        return

    if MOD_RULARE == "batch_import":
        importa_batch_jsonl()
        return

    fisiere_lipsa = [cale for cale in FISIERE_INTRARE if not cale.exists()]
    if fisiere_lipsa:
        print(
            "Nu am găsit fișierul XML de intrare. Pune "
            f"lat.ls.perseus-eng1.xml lângă scriptul:\n  {FOLDER_PROIECT}"
        )
        for cale in fisiere_lipsa:
            print(f"  {cale}")
        return

    piese, gratuite, nr_sparte, forme, fragmente_excluse = incarca_intrari(FISIERE_INTRARE)
    if args.restart_from_a1:
        sterge_progres_direct()

    if MOD_RULARE == "test":
        ruleaza_test(piese, gratuite, nr_sparte)
    elif MOD_RULARE == "batch_export":
        exporta_batch_jsonl(piese, gratuite, forme, fragmente_excluse)
    elif MOD_RULARE == "direct":
        ruleaza_direct(
            piese,
            gratuite,
            forme,
            fragmente_excluse,
            resetare_totala=args.restart_from_a1,
        )


if __name__ == "__main__":
    main()