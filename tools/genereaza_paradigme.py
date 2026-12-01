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

from testare import ghiceste_timp_greaca

# Folderul principal unde rescrie subfolderele "latina" și "greaca"
FOLDER_IESIRE = Path(__file__).resolve().parent.parent / "data" / "paradigma"

# True = descarcă întotdeauna din nou de pe Kaikki (streaming direct, fără să salveze fișiere brute)
FORTEAZA_DESCARCARE = True
FOLDER_BRUT_LOCAL = Path(r"C:\GrecLaRo\kaikki_brut")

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

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; GrecLaRo-Paradigme/2.0)"}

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

ORDINE_MODURI = ["Indicativ", "Conjunctiv", "Optativ", "Imperativ", "Alte moduri"]
ORDINE_TIMPURI = [
    "Prezent", "Imperfect", "Viitor", "Aorist",
    "Perfect", "Mai-mult-ca-perfect", "Viitor anterior", "Trecut", "Nespecificat",
]
ORDINE_DIATEZE = ["Activ", "Mediu", "Mediopasiv", "Pasiv", "Deponent", "Standard"]
ORDINE_NUMERE = ["Singular", "Dual", "Plural"]
ORDINE_PERSOANE = ["Pers. I", "Pers. II", "Pers. III"]
ORDINE_CAZURI = [
    "Nominativ", "Genitiv", "Dativ", "Acuzativ",
    "Ablativ", "Vocativ", "Locativ", "Instrumental",
]
ORDINE_GENURI = ["Masculin", "Feminin", "Neutru"]

DIALECTE = {
    "Attic": "att.",
    "Ionic": "ion.",
    "Doric": "dor.",
    "Aeolic": "eol.",
    "Epic": "ep.",
    "Homeric": "hom.",
    "Koine": "koine",
    "Old-Latin": "lat. arh.",
    "Late-Latin": "lat. târz.",
}


def sorteaza_dict(d: dict, ordine: list[str]) -> dict:
    rang = {k: i for i, k in enumerate(ordine)}
    return {k: d[k] for k in sorted(d.keys(), key=lambda x: (rang.get(x, 999), x))}


def curata_cheie(text: str, nume_limba: str) -> str:
    """Elimină macroni, accente, spirite și iota subscris pentru indexul de căutare."""
    text = text.strip().lower()
    if nume_limba == "latina":
        text = text.replace("æ", "ae").replace("œ", "oe")
    descompus = unicodedata.normalize("NFD", text)
    fara_semne = "".join(c for c in descompus if unicodedata.category(c) != "Mn")
    if nume_limba == "greaca":
        fara_semne = fara_semne.replace("ς", "σ")
    return re.sub(r"[^a-zα-ω]", "", fara_semne)


def litera_tabel(cuvant: str, nume_limba: str) -> str:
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
    if len(forma_curata) < 2:
        return "_scurte"
    prefix = forma_curata[:2]
    if nume_limba == "latina" and all("a" <= ch <= "z" for ch in prefix):
        return prefix
    if nume_limba == "greaca" and all("α" <= ch <= "ω" for ch in prefix):
        return prefix
    return "_altele"


def extrage_mod(tags: set[str]) -> str | None:
    if "indicative" in tags:
        return "Indicativ"
    if "subjunctive" in tags:
        return "Conjunctiv"
    if "optative" in tags:
        return "Optativ"
    if "imperative" in tags:
        return "Imperativ"
    return None


def extrage_nepersonal(tags: set[str]) -> str | None:
    if "infinitive" in tags:
        return "Infinitiv"
    if "participle" in tags:
        return "Participiu"
    if "gerundive" in tags:
        return "Gerundiv"
    if "gerund" in tags:
        return "Gerunziu"
    if "supine" in tags:
        return "Supin"
    return None


def extrage_timp(tags: set[str]) -> str | None:
    if "future-perfect" in tags or ("future" in tags and "perfect" in tags):
        return "Viitor anterior"
    if "pluperfect" in tags:
        return "Mai-mult-ca-perfect"
    if "imperfect" in tags:
        return "Imperfect"
    if "aorist" in tags:
        return "Aorist"
    if "perfect" in tags:
        return "Perfect"
    if "future" in tags:
        return "Viitor"
    if "present" in tags:
        return "Prezent"
    if "past" in tags:
        return "Trecut"
    return None


def extrage_diateza(tags: set[str]) -> str | None:
    if "mediopassive" in tags or ("middle" in tags and "passive" in tags):
        return "Mediopasiv"
    if "deponent" in tags:
        return "Deponent"
    if "active" in tags:
        return "Activ"
    if "middle" in tags:
        return "Mediu"
    if "passive" in tags:
        return "Pasiv"
    return None


def extrage_numar(tags: set[str]) -> str | None:
    if "singular" in tags:
        return "Singular"
    if "dual" in tags:
        return "Dual"
    if "plural" in tags:
        return "Plural"
    return None


def extrage_persoana(tags: set[str]) -> str | None:
    if "first-person" in tags or "first" in tags:
        return "Pers. I"
    if "second-person" in tags or "second" in tags:
        return "Pers. II"
    if "third-person" in tags or "third" in tags:
        return "Pers. III"
    return None


def extrage_caz(tags: set[str]) -> str | None:
    if "nominative" in tags:
        return "Nominativ"
    if "genitive" in tags:
        return "Genitiv"
    if "dative" in tags:
        return "Dativ"
    if "accusative" in tags:
        return "Acuzativ"
    if "ablative" in tags:
        return "Ablativ"
    if "vocative" in tags:
        return "Vocativ"
    if "locative" in tags:
        return "Locativ"
    if "instrumental" in tags:
        return "Instrumental"
    return None


def extrage_gen(tags: set[str]) -> str | None:
    if "masculine" in tags:
        return "Masculin"
    if "feminine" in tags:
        return "Feminin"
    if "neuter" in tags:
        return "Neutru"
    return None


def extrage_grad(tags: set[str]) -> str | None:
    if "comparative" in tags:
        return "Comparativ"
    if "superlative" in tags:
        return "Superlativ"
    if "positive" in tags:
        return "Pozitiv"
    return None


def extrage_dialecte(tags: set[str]) -> str:
    gasite = [DIALECTE[t] for t in DIALECTE if t in tags]
    return ", ".join(gasite)


def adauga_forma(lista: list[str], forma: str, dialect: str):
    text = f"{forma} ({dialect})" if dialect else forma
    if text not in lista:
        lista.append(text)


def construieste_verb(
    forme_brute: list[tuple[str, set[str]]],
    canon: str | None,
    word: str,
    nume_limba: str,
) -> dict | None:
    # Sortăm astfel încât formele standard (fără dialect) să intre primele în celulă
    forme_ordonate = sorted(
        forme_brute,
        key=lambda x: (bool(extrage_dialecte(x[1])), "uncontracted" in x[1]),
    )

    moduri = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(list)))))
    nepersonale = defaultdict(lambda: defaultdict(list))
    alte_forme = defaultdict(list)

    for forma, tags in forme_ordonate:
        mod = extrage_mod(tags)
        timp = extrage_timp(tags)
        if not timp and nume_limba == "greaca":
            timp = ghiceste_timp_greaca(forma, word)
            if timp == "Nespecificat":
                timp = None
        diateza = extrage_diateza(tags)
        nepers = extrage_nepersonal(tags)
        numar = extrage_numar(tags)
        pers = extrage_persoana(tags)
        caz = extrage_caz(tags)
        gen = extrage_gen(tags)
        dialect = extrage_dialecte(tags)

        if nepers:
            eticheta = " ".join(x for x in [diateza, timp, caz, numar, gen] if x) or "Formă"
            adauga_forma(nepersonale[nepers][eticheta], forma, dialect)
        elif pers and numar:
            m = mod or "Alte moduri"
            t = timp or "Nespecificat"
            d = diateza or "Standard"
            adauga_forma(moduri[m][t][d][numar][pers], forma, dialect)
        else:
            eticheta = " ".join(x for x in [mod, timp, diateza, caz, numar, gen] if x) or "Alte forme"
            adauga_forma(alte_forme[eticheta], forma, dialect)

    if not moduri and not nepersonale and not alte_forme:
        return None

    rezultat = {}
    if canon and canon != word:
        rezultat["_c"] = canon

    if moduri:
        moduri_curat = {}
        for m, t_dict in sorteaza_dict(moduri, ORDINE_MODURI).items():
            moduri_curat[m] = {}
            for t, d_dict in sorteaza_dict(t_dict, ORDINE_TIMPURI).items():
                moduri_curat[m][t] = {}
                for d, n_dict in sorteaza_dict(d_dict, ORDINE_DIATEZE).items():
                    moduri_curat[m][t][d] = {}
                    for n, p_dict in sorteaza_dict(n_dict, ORDINE_NUMERE).items():
                        moduri_curat[m][t][d][n] = {
                            p: " / ".join(valori)
                            for p, valori in sorteaza_dict(p_dict, ORDINE_PERSOANE).items()
                        }
        rezultat["moduri"] = moduri_curat

    if nepersonale:
        rezultat["nepersonale"] = {
            tip: {et: " / ".join(valori) for et, valori in sub.items()}
            for tip, sub in nepersonale.items()
        }

    if alte_forme:
        rezultat["alte_forme"] = {et: " / ".join(valori) for et, valori in alte_forme.items()}

    return rezultat


def construieste_nominal(forme_brute: list[tuple[str, set[str]]], canon: str | None, word: str) -> dict | None:
    forme_ordonate = sorted(
        forme_brute,
        key=lambda x: (bool(extrage_dialecte(x[1])), "uncontracted" in x[1]),
    )

    are_gen_sau_grad = any(
        extrage_gen(tags) is not None or extrage_grad(tags) in {"Comparativ", "Superlativ"}
        for _, tags in forme_ordonate
    )

    decl_simplu = defaultdict(lambda: defaultdict(list))
    decl_pe_gen = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    alte_forme = defaultdict(list)

    for forma, tags in forme_ordonate:
        caz = extrage_caz(tags)
        numar = extrage_numar(tags)
        gen = extrage_gen(tags)
        grad = extrage_grad(tags)
        dialect = extrage_dialecte(tags)

        if caz and numar:
            if are_gen_sau_grad:
                piese = []
                if grad and grad != "Pozitiv":
                    piese.append(grad)
                if gen:
                    piese.append(gen)
                grup = " — ".join(piese) if piese else "General"
                adauga_forma(decl_pe_gen[grup][caz][numar], forma, dialect)
            else:
                adauga_forma(decl_simplu[caz][numar], forma, dialect)
        else:
            eticheta = " ".join(x for x in [grad, gen, caz, numar] if x) or "Alte forme"
            adauga_forma(alte_forme[eticheta], forma, dialect)

    if not decl_simplu and not decl_pe_gen and not alte_forme:
        return None

    rezultat = {}
    if canon and canon != word:
        rezultat["_c"] = canon

    if decl_pe_gen:
        ordine_grupuri = (
            ORDINE_GENURI
            + [f"{g} — {gen}" for g in ("Comparativ", "Superlativ") for gen in ORDINE_GENURI]
            + ["Comparativ", "Superlativ", "General"]
        )
        rezultat["declinare_gen"] = {
            grup: {
                caz: {
                    n: " / ".join(valori)
                    for n, valori in sorteaza_dict(n_dict, ORDINE_NUMERE).items()
                }
                for caz, n_dict in sorteaza_dict(caz_dict, ORDINE_CAZURI).items()
            }
            for grup, caz_dict in sorteaza_dict(decl_pe_gen, ordine_grupuri).items()
        }
    elif decl_simplu:
        rezultat["declinare"] = {
            caz: {
                n: " / ".join(valori)
                for n, valori in sorteaza_dict(n_dict, ORDINE_NUMERE).items()
            }
            for caz, n_dict in sorteaza_dict(decl_simplu, ORDINE_CAZURI).items()
        }

    if alte_forme:
        rezultat["alte_forme"] = {et: " / ".join(valori) for et, valori in alte_forme.items()}

    return rezultat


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
    if FORTEAZA_DESCARCARE or not FOLDER_BRUT_LOCAL.exists():
        return None
    cheie = "latin" if nume_limba == "latina" else "ancientgreek"
    for f in sorted(FOLDER_BRUT_LOCAL.glob("*.jsonl*")):
        if f.name.endswith(".part"):
            continue
        if cheie in f.name.lower().replace(" ", "").replace("-", ""):
            return f
    return None


def scrie_json_pe_linie(cale_fisier: Path, dictionar: dict):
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
        forme_valide: list[tuple[str, set[str]]] = []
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

            forme_valide.append((forma, set_taguri))
            if " " not in forma and not forma.startswith("-") and not forma.endswith("-"):
                forme_pt_index.add(forma)

        if not forme_valide:
            continue

        if pos == "verb":
            bloc = construieste_verb(forme_valide, canon, word, nume_limba)
        else:
            bloc = construieste_nominal(forme_valide, canon, word)

        if not bloc:
            continue

        lit = litera_tabel(word, nume_limba)
        intrare_cuvant = tabele_pe_litere[lit][word]
        cheie_pos = pos
        idx = 2
        while cheie_pos in intrare_cuvant:
            cheie_pos = f"{pos}_{idx}"
            idx += 1
        intrare_cuvant[cheie_pos] = bloc
        nr_leme += 1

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
    if folder_limba.exists():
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
    print(f"  Rescris curat în: {folder_limba}")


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
                print(f"  Descarc și structurez direct de pe Kaikki: {url}")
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