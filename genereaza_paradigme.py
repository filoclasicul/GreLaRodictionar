import gzip
import io
import json
import re
import shutil
import unicodedata
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

# Dacă ai deja fișierele .jsonl / .jsonl.gz descărcate aici, le citește local (nu mai descarcă).
# Dacă nu există, face streaming direct de pe Kaikki fără să ocupe spațiu cu fișierele brute.
FOLDER_BRUT_LOCAL = Path(r"C:\GrecLaRo\kaikki_brut")

# Folderul principal de ieșire (va conține subfolderele "latina" și "greaca")
FOLDER_IESIRE = Path(__file__).resolve().parent / "data" / "paradigmă"

# True = șterge și rescrie curat folderul limbii abia după ce a terminat de procesat datele
CURATA_DESTINATIA = True

# Pune # în fața unei limbi dacă vrei să rulezi doar una dintre ele
SURSE = [
    (
        "latina",
        "https://kaikki.org/dictionary/Latin/",
        "https://kaikki.org/dictionary/Latin/kaikki.org-dictionary-Latin.jsonl",
    ),
    (
        "greaca",
        "https://kaikki.org/dictionary/Ancient%20Greek/",
        "https://kaikki.org/dictionary/Ancient%20Greek/kaikki.org-dictionary-AncientGreek.jsonl",
    ),
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; GrecLaRo-Paradigme/1.0)"}

TAGURI_IGNORATE = {
    "table-tags",
    "inflection-template",
    "class",
    "romanization",
    "error-unknown-tag",
}

POS_IGNORATE = {
    "character", "symbol", "punct", "affix", "prefix", "suffix",
    "infix", "interfix", "circumfix", "proverb", "phrase",
}

PRESCURTARI = {
    # Diateză (1)
    "active": (1, "act"), "passive": (1, "pass"), "middle": (1, "mid"),
    "mediopassive": (1, "mp"), "deponent": (1, "dep"),
    # Timp (2)
    "present": (2, "pres"), "imperfect": (2, "impf"), "future": (2, "fut"),
    "aorist": (2, "aor"), "perfect": (2, "perf"), "pluperfect": (2, "plup"),
    "future-perfect": (2, "futp"), "past": (2, "past"),
    # Mod / formă nominală (3)
    "indicative": (3, "ind"), "subjunctive": (3, "subj"), "optative": (3, "opt"),
    "imperative": (3, "imp"), "infinitive": (3, "inf"), "participle": (3, "part"),
    "gerund": (3, "ger"), "gerundive": (3, "gdv"), "supine": (3, "sup"),
    # Persoană (4)
    "first-person": (4, "1"), "second-person": (4, "2"), "third-person": (4, "3"),
    # Caz (5)
    "nominative": (5, "nom"), "genitive": (5, "gen"), "dative": (5, "dat"),
    "accusative": (5, "acc"), "ablative": (5, "abl"), "vocative": (5, "voc"),
    "locative": (5, "loc"), "instrumental": (5, "ins"),
    # Număr (6)
    "singular": (6, "sg"), "plural": (6, "pl"), "dual": (6, "du"),
    # Gen (7)
    "masculine": (7, "m"), "feminine": (7, "f"), "neuter": (7, "n"),
    # Grad (8)
    "positive": (8, "pos"), "comparative": (8, "comp"), "superlative": (8, "sup"),
    # Dialecte (9)
    "Attic": (9, "att"), "Ionic": (9, "ion"), "Doric": (9, "dor"),
    "Aeolic": (9, "aeol"), "Epic": (9, "ep"), "Homeric": (9, "hom"), "Koine": (9, "koi"),
}


def curata_cheie(text: str, nume_limba: str) -> str:
    """Elimină macroni, accente, spirite și iota subscris; uniformizează literele."""
    text = text.strip().lower()
    if nume_limba == "latina":
        text = text.replace("æ", "ae").replace("œ", "oe")
    descompus = unicodedata.normalize("NFD", text)
    fara_semne = "".join(c for c in descompus if unicodedata.category(c) != "Mn")
    if nume_limba == "greaca":
        fara_semne = fara_semne.replace("ς", "σ")
    # Păstrăm doar literele alfabetului (eliminăm semne de punctuație marginale)
    return re.sub(r"[^a-zα-ω]", "", fara_semne)


def litera_tabel(cuvant: str, nume_limba: str) -> str:
    """Prima literă curățată a cuvântului de bază -> numele fișierului din tabele/."""
    curat = curata_cheie(cuvant, nume_limba)
    if not curat:
        return "_altele"
    ch = curat[0]
    if nume_limba == "latina" and "a" <= ch <= "z":
        return ch
    if nume_limba == "greaca" and "α" <= ch <= "ω":
        return ch
    return "_altele"


def grup_cautare(forma_curata: str, nume_limba: str) -> str:
    """Primele 2 litere curățate ale formei declinate -> numele fișierului din cautare/."""
    if len(forma_curata) < 2:
        return "_scurte"
    prefix = forma_curata[:2]
    if nume_limba == "latina" and all("a" <= ch <= "z" for ch in prefix):
        return prefix
    if nume_limba == "greaca" and all("α" <= ch <= "ω" for ch in prefix):
        return prefix
    return "_altele"


def compacteaza_taguri(taguri: list[str]) -> str:
    piese = [
        PRESCURTARI[t] if t in PRESCURTARI else (10, t.lower().replace(" ", "_"))
        for t in taguri
    ]
    piese.sort(key=lambda x: (x[0], x[1]))
    rezultat = []
    for _, cod in piese:
        if cod not in rezultat:
            rezultat.append(cod)
    return ".".join(rezultat)


def gaseste_link_jsonl(url_pagina: str, url_fallback: str) -> str:
    try:
        req = urllib.request.Request(url_pagina, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            html_pagina = resp.read().decode("utf-8", errors="ignore")
        linkuri = re.findall(
            r'href=["\']([^"\']*kaikki\.org-dictionary-[^"\']*\.jsonl(?:\.gz)?)["\']',
            html_pagina,
            flags=re.IGNORECASE,
        )
        principale = [l for l in linkuri if "-by-" not in l.lower() and "raw-" not in l.lower()]
        if principale:
            principale.sort(key=lambda x: (not x.lower().endswith(".gz"), len(x)))
            return urllib.parse.urljoin(url_pagina, principale[0])
    except Exception:
        pass
    return url_fallback


def gaseste_fisier_local(nume_limba: str) -> Path | None:
    if not FOLDER_BRUT_LOCAL.exists():
        return None
    cheie = "latin" if nume_limba == "latina" else "ancientgreek"
    for f in sorted(FOLDER_BRUT_LOCAL.glob("*.jsonl*")):
        if f.name.endswith(".part"):
            continue
        if cheie in f.name.lower().replace(" ", "").replace("-", ""):
            return f
    return None


def scrie_json_pe_linie(cale_fisier: Path, dictionar: dict):
    """Scrie un JSON valid cu câte o singură intrare pe linie (ușor de citit și compact)."""
    elemente = sorted(dictionar.items())
    with open(cale_fisier, "w", encoding="utf-8") as out:
        out.write("{\n")
        for i, (k, v) in enumerate(elemente):
            virgula = "," if i < len(elemente) - 1 else ""
            k_json = json.dumps(k, ensure_ascii=False)
            v_json = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
            out.write(f"  {k_json}: {v_json}{virgula}\n")
        out.write("}\n")


def proceseaza_flux(flux_linii, nume_limba: str):
    tabele_pe_litere: dict[str, dict[str, dict]] = defaultdict(lambda: defaultdict(dict))
    cautare_pe_grup: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))

    nr_linii = 0
    nr_leme = 0
    nr_forme_index = 0

    for linie in flux_linii:
        nr_linii += 1
        if nr_linii % 25000 == 0:
            print(
                f"\r  Citite: {nr_linii:,} | Leme cu paradigmă: {nr_leme:,} | Forme indexate: {nr_forme_index:,}",
                end="",
                flush=True,
            )

        linie = linie.strip()
        if not linie:
            continue

        try:
            obj = json.loads(linie)
        except json.JSONDecodeError:
            continue

        word = (obj.get("word") or "").strip()
        pos = (obj.get("pos") or "").strip().lower()
        forms_brut = obj.get("forms")

        if not word or not forms_brut or pos in POS_IGNORATE:
            continue

        canon = None
        harta_forme: dict[str, list[str]] = defaultdict(list)
        forme_pt_index = set()

        for item in forms_brut:
            forma = (item.get("form") or "").strip()
            taguri = item.get("tags") or []
            if not forma or not taguri or len(forma) > 60:
                continue

            set_taguri = set(taguri)
            if "canonical" in set_taguri:
                if not canon:
                    canon = forma
                continue
            if set_taguri & TAGURI_IGNORATE:
                continue

            cheie_gram = compacteaza_taguri(taguri)
            if forma not in harta_forme[cheie_gram]:
                harta_forme[cheie_gram].append(forma)

            # În indexul de căutare punem doar forme dintr-un singur cuvânt (fără spații/afixe)
            if " " not in forma and not forma.startswith("-") and not forma.endswith("-"):
                forme_pt_index.add(forma)

        if not harta_forme:
            continue

        # 1. Salvăm paradigma completă sub cuvântul de bază (pentru tabel)
        bloc = {}
        if canon and canon != word:
            bloc["_c"] = canon
        for cheie_gram, lista_f in harta_forme.items():
            bloc[cheie_gram] = " / ".join(lista_f)

        lit = litera_tabel(word, nume_limba)
        intrare_cuvant = tabele_pe_litere[lit][word]
        cheie_pos = pos
        idx = 2
        while cheie_pos in intrare_cuvant:
            cheie_pos = f"{pos}_{idx}"
            idx += 1
        intrare_cuvant[cheie_pos] = bloc
        nr_leme += 1

        # 2. Adăugăm toate formele (plus lema curățată) în indexul invers de căutare
        if " " not in word:
            forme_pt_index.add(word)
        if canon and " " not in canon:
            forme_pt_index.add(canon)

        for forma_raw in forme_pt_index:
            forma_norm = curata_cheie(forma_raw, nume_limba)
            if not forma_norm:
                continue
            grup = grup_cautare(forma_norm, nume_limba)
            lista_leme = cautare_pe_grup[grup][forma_norm]
            if word not in lista_leme:
                lista_leme.append(word)
                nr_forme_index += 1

    print(
        f"\r  Citite: {nr_linii:,} | Leme cu paradigmă: {nr_leme:,} | Forme indexate: {nr_forme_index:,}"
    )

    folder_limba = FOLDER_IESIRE / nume_limba
    if CURATA_DESTINATIA and folder_limba.exists():
        shutil.rmtree(folder_limba)

    folder_tabele = folder_limba / "tabele"
    folder_cautare = folder_limba / "cautare"
    folder_tabele.mkdir(parents=True, exist_ok=True)
    folder_cautare.mkdir(parents=True, exist_ok=True)

    sumar_tabele = {}
    for lit, date_lit in sorted(tabele_pe_litere.items()):
        scrie_json_pe_linie(folder_tabele / f"{lit}.json", date_lit)
        sumar_tabele[lit] = len(date_lit)

    sumar_cautare = {}
    for grup, date_grup in sorted(cautare_pe_grup.items()):
        scrie_json_pe_linie(folder_cautare / f"{grup}.json", date_grup)
        sumar_cautare[grup] = len(date_grup)

    (folder_limba / "_index.json").write_text(
        json.dumps(
            {
                "limba": nume_limba,
                "fisiere_tabele": len(sumar_tabele),
                "fisiere_cautare": len(sumar_cautare),
                "leme_totale": nr_leme,
                "forme_indexate": nr_forme_index,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(
        f"  Gata [{nume_limba}]: {len(sumar_tabele)} fișiere în tabele/ și {len(sumar_cautare)} fișiere în cautare/"
    )
    print(f"  Salvat în: {folder_limba}")


def main():
    for nume_limba, url_pagina, url_fallback in SURSE:
        print(f"\n=== {nume_limba.upper()} ===")
        fisier_local = gaseste_fisier_local(nume_limba)

        try:
            if fisier_local:
                print(f"  Citesc local din {fisier_local.name}...")
                deschide = gzip.open if fisier_local.suffix.lower() == ".gz" else open
                with deschide(fisier_local, "rt", encoding="utf-8", errors="ignore") as f:
                    proceseaza_flux(f, nume_limba)
            else:
                url = gaseste_link_jsonl(url_pagina, url_fallback)
                print(f"  Streaming direct de pe Kaikki: {url}")
                req = urllib.request.Request(url, headers=HEADERS)
                with urllib.request.urlopen(req, timeout=180) as resp:
                    if url.lower().endswith(".gz"):
                        with gzip.open(resp, "rt", encoding="utf-8", errors="ignore") as f:
                            proceseaza_flux(f, nume_limba)
                    else:
                        flux = io.TextIOWrapper(resp, encoding="utf-8", errors="ignore")
                        proceseaza_flux(flux, nume_limba)
        except Exception as e:
            print(f"\n  [Eroare la {nume_limba}]: {e}")


if __name__ == "__main__":
    main()