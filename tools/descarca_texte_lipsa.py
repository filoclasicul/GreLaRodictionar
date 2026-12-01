import json
import os
import re
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# =============================================================================
# CONFIGURARE
# =============================================================================
RADACINA_PROIECT = Path(__file__).resolve().parent.parent
FOLDER_IESIRE = RADACINA_PROIECT / "data" / "texte"
FOLDERE_EXISTENTE = [FOLDER_IESIRE]

# True = descarcă la final și papirusurile literare fragmentare (DCLP - mii de fișiere scurte)
INCLUDE_PAPIRUSURI_DCLP = False

# Opțional: token GitHub personal (fără el ai 60 cereri API/oră, suficient pt. 10 rulări;
# cu el ai 5.000/oră). Lasă gol dacă nu ai nevoie.
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")

# Câte fișiere să descarce simultan (4 este rapid și sigur, fără blocări din partea GitHub)
NR_FIRE_DESCARCARE = 4
MAX_FISIERE_PE_SURSA = int(os.environ.get("GRECLARO_MAX_TEXTE_SURSA", "0"))
DOAR_PLAN = os.environ.get("GRECLARO_PLAN_TEXTE", "").lower() in ("1", "true", "yes", "da")

# =============================================================================
# SURSE ORDONATE DE LA CEA MAI BUNĂ LA CEA MAI SLABĂ / FRAGMENTARĂ
# =============================================================================
SURSE = [
    {
        "ordine": 1,
        "folder": "1_first1kgreek_xml",
        "nume": "First1KGreek (TEI XML - Greacă)",
        "repo": "OpenGreekAndLatin/First1KGreek",
        "subfolder": "data",
        "tip": "tei_xml",
        "limba": "gr",
        "extensii": (".xml",),
    },
    {
        "ordine": 2,
        "folder": "2_csel_latina_xml",
        "nume": "CSEL Open Greek & Latin (TEI XML - Latină)",
        "repo": "OpenGreekAndLatin/csel-dev",
        "subfolder": "data",
        "tip": "tei_xml",
        "limba": "lat",
        "extensii": (".xml",),
    },
    {
        "ordine": 3,
        "folder": "3_tesserae_greaca",
        "nume": "Tesserae Greacă (.tess)",
        "repo": "cltk/grc_text_tesserae",
        "subfolder": "texts",
        "tip": "tess",
        "limba": "gr",
        "extensii": (".tess",),
    },
    {
        "ordine": 4,
        "folder": "4_tesserae_latina",
        "nume": "Tesserae Latină (.tess)",
        "repo": "cltk/lat_text_tesserae",
        "subfolder": "texts",
        "tip": "tess",
        "limba": "lat",
        "extensii": (".tess",),
    },
    {
        "ordine": 5,
        "folder": "5_latin_library_txt",
        "nume": "The Latin Library (.txt - acoperire mare, editare brută)",
        "repo": "cltk/lat_text_latin_library",
        "subfolder": "",
        "tip": "txt",
        "limba": "lat",
        "extensii": (".txt",),
    },
]

SURSA_DCLP = {
    "ordine": 6,
    "folder": "6_dclp_papirusuri_xml",
    "nume": "DCLP Papirusuri Literare (EpiDoc XML - foarte fragmentar)",
    "repo": "papyri/idp.data",
    "subfolder": "DCLP",
    "tip": "dclp_xml",
    "limba": "gr",
    "extensii": (".xml",),
}

# Uniformizare nume frecvente de autori (ca să detecteze duplicatele între XML și .tess/.txt)
ALIASE_AUTORI = {
    "vergilius": "vergil",
    "publius vergilius maro": "vergil",
    "virgil": "vergil",
    "marcus tullius cicero": "cicero",
    "tullius cicero": "cicero",
    "cic": "cicero",
    "publius ovidius naso": "ovid",
    "ovidius": "ovid",
    "quintus horatius flaccus": "horace",
    "horatius": "horace",
    "gaius julius caesar": "caesar",
    "julius caesar": "caesar",
    "titus livius": "livy",
    "livius": "livy",
    "cornelius tacitus": "tacitus",
    "lucius annaeus seneca": "seneca",
    "gaius sallustius crispus": "sallust",
    "sallustius": "sallust",
    "titus lucretius carus": "lucretius",
    "gaius valerius catullus": "catullus",
    "marcus valerius martialis": "martial",
    "martialis": "martial",
    "decimus junius juvenalis": "juvenal",
    "juvenalis": "juvenal",
    "publius papinius statius": "statius",
    "marcus annaeus lucanus": "lucan",
    "lucanus": "lucan",
    "titus maccius plautus": "plautus",
    "publius terentius afer": "terence",
    "terentius": "terence",
    "homeros": "homer",
    "homerus": "homer",
    "hesiodos": "hesiod",
    "hesiodus": "hesiod",
    "platon": "plato",
    "aristoteles": "aristotle",
    "herodotos": "herodotus",
    "thoukydides": "thucydides",
    "xenophon": "xenophon",
    "aischylos": "aeschylus",
    "sophokles": "sophocles",
    "euripides": "euripides",
    "aristophanes": "aristophanes",
    "demosthenes": "demosthenes",
    "aischines": "aeschines",
    "ploutarchos": "plutarch",
    "plutarchus": "plutarch",
    "loukianos": "lucian",
    "lucianus": "lucian",
    "apollonios": "apollonius",
    "pindaros": "pindar",
    "pindarus": "pindar",
}

RE_CTS_ID = re.compile(r"\b((?:tlg|phi|stoa|ogl)\d{4}\.(?:tlg|phi|stoa|ogl)\d{3})\b", re.IGNORECASE)
RE_TRADUCERE_MODERNA = re.compile(
    r"[-._](eng|fre|fra|ger|deu|ita|spa|rum|ron)\d*\.xml$", re.IGNORECASE
)
RE_XML_AUTHOR = re.compile(r"<(?:[\w]+:)?(?:author|groupname)[^>]*>(.*?)</(?:[\w]+:)?(?:author|groupname)>", re.I | re.S)
RE_XML_TITLE = re.compile(r"<(?:[\w]+:)?title[^>]*>(.*?)</(?:[\w]+:)?title>", re.I | re.S)


def headers_github() -> dict[str, str]:
    h = {"User-Agent": "GrecLaRo-TextDownloader/1.0"}
    if GITHUB_TOKEN.strip():
        h["Authorization"] = f"Bearer {GITHUB_TOKEN.strip()}"
    return h


def cerere_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=headers_github())
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalizeaza_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return text


def normalizeaza_autor(autor: str) -> str:
    a = normalizeaza_text(autor)
    if a in ALIASE_AUTORI:
        return ALIASE_AUTORI[a]
    for buc in a.split():
        if buc in ALIASE_AUTORI:
            return ALIASE_AUTORI[buc]
    return a.split()[-1] if a else ""


def cheie_autor_titlu(autor: str, titlu: str) -> str | None:
    a = normalizeaza_autor(autor)
    t = normalizeaza_text(titlu)
    # Curățăm numere de cărți/părți din titlu (ex. "book 1", "part 2", "liber i")
    t = re.sub(r"\b(book|liber|part|vol|fragment|frag|carmina|opera)\b", "", t)
    t = re.sub(r"\b\d+\b", "", t)
    t = re.sub(r"\s+", "", t)
    if len(a) >= 3 and len(t) >= 3:
        return f"{a}:{t[:14]}"
    return None


def extrage_cts_id(text: str) -> str | None:
    m = RE_CTS_ID.search(text)
    return m.group(1).lower() if m else None


# =============================================================================
# 1. INDEXAREA TEXTELOR DEJA EXISTENTE (PERSEUS + CE S-A DESCĂRCAT ANTERIOR)
# =============================================================================
class IndexDeduplicare:
    def __init__(self, cale_manifest: Path):
        self.cale_manifest = cale_manifest
        self.cts_ids: set[str] = set()
        self.chei_titlu: set[str] = set()
        self.cai_descarcate: set[str] = set()
        self._incarca_manifest()

    def _incarca_manifest(self):
        if not self.cale_manifest.exists():
            return
        try:
            data = json.loads(self.cale_manifest.read_text(encoding="utf-8"))
            self.cts_ids.update(data.get("cts_ids", []))
            self.chei_titlu.update(data.get("chei_titlu", []))
            self.cai_descarcate.update(data.get("cai_descarcate", []))
        except Exception:
            pass

    def salveaza_manifest(self):
        self.cale_manifest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "cts_ids": sorted(self.cts_ids),
            "chei_titlu": sorted(self.chei_titlu),
            "cai_descarcate": sorted(self.cai_descarcate),
        }
        self.cale_manifest.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def scaneaza_folder_local(self, folder: Path):
        if not folder.exists():
            print(f"  [Info] Folder inexistent (ignorat): {folder}")
            return

        nr_fisiere = 0
        for f in folder.rglob("*"):
            if not f.is_file():
                continue
            ext = f.suffix.lower()
            if ext not in (".xml", ".tess", ".txt"):
                continue

            nr_fisiere += 1
            cts = extrage_cts_id(f.as_posix())
            if cts:
                self.cts_ids.add(cts)

            if ext == ".xml" and f.name != "__cts__.xml":
                self._indexeaza_header_xml(f)
            elif ext == ".tess":
                k = cheie_din_cale_tess(f.name)
                if k:
                    self.chei_titlu.add(k)
            elif ext == ".txt":
                k = cheie_din_cale_txt(f.relative_to(folder).as_posix())
                if k:
                    self.chei_titlu.add(k)

        print(
            f"  Scanat {folder}: {nr_fisiere:,} fișiere -> "
            f"{len(self.cts_ids):,} ID-uri CTS, {len(self.chei_titlu):,} chei autor+titlu"
        )

    def _indexeaza_header_xml(self, fisier: Path):
        try:
            with open(fisier, "rb") as fh:
                antet = fh.read(6000).decode("utf-8", errors="ignore")
            m_a = RE_XML_AUTHOR.search(antet)
            m_t = RE_XML_TITLE.search(antet)
            if m_a and m_t:
                k = cheie_autor_titlu(m_a.group(1), m_t.group(1))
                if k:
                    self.chei_titlu.add(k)
        except Exception:
            pass

    def inregistreaza_fisier_descarcat(self, repo: str, path_rel: str, fisier_local: Path):
        self.cai_descarcate.add(f"{repo}::{path_rel}")
        cts = extrage_cts_id(path_rel)
        if cts:
            self.cts_ids.add(cts)
        if fisier_local.suffix.lower() == ".xml":
            self._indexeaza_header_xml(fisier_local)
        elif fisier_local.suffix.lower() == ".tess":
            k = cheie_din_cale_tess(fisier_local.name)
            if k:
                self.chei_titlu.add(k)
        elif fisier_local.suffix.lower() == ".txt":
            k = cheie_din_cale_txt(path_rel)
            if k:
                self.chei_titlu.add(k)
        elif fisier_local.suffix.lower() == ".json":
            try:
                data = json.loads(fisier_local.read_text(encoding="utf-8"))
                k = cheie_autor_titlu(data.get("author", ""), data.get("title", ""))
                if k:
                    self.chei_titlu.add(k)
            except (OSError, json.JSONDecodeError):
                pass


def cheie_din_cale_tess(nume_fisier: str) -> str | None:
    stem = Path(nume_fisier).stem
    stem = re.sub(r"\.part\.\d+$", "", stem, flags=re.IGNORECASE)
    parti = stem.split(".")
    if len(parti) >= 2:
        return cheie_autor_titlu(parti[0], " ".join(parti[1:]))
    return None


def cheie_din_cale_txt(cale_rel: str) -> str | None:
    p = Path(cale_rel)
    stem = re.sub(r"\d+$", "", p.stem)
    autor = p.parent.name if p.parent.name not in ("", ".") else stem
    return cheie_autor_titlu(autor, stem)


# =============================================================================
# 2. LISTARE ȘI FILTRARE DIN GITHUB (FĂRĂ A DESCĂRCA ARHIVE ÎNTREGI)
# =============================================================================
def obtine_lista_fisiere_github(repo: str, subfolder: str) -> tuple[str, list[str]]:
    """Întoarce (branch_implicit, [cai_fisiere]) printr-un minim de cereri API."""
    info = cerere_json(f"https://api.github.com/repos/{repo}")
    branch = info.get("default_branch", "master")

    # Pentru subfoldere uriașe (ex. DCLP din papyri/idp.data), navigăm la SHA-ul folderului
    if subfolder and repo == "papyri/idp.data":
        root_tree = cerere_json(f"https://api.github.com/repos/{repo}/git/trees/{branch}")
        sha_sub = next(
            (e["sha"] for e in root_tree.get("tree", []) if e["path"] == subfolder and e["type"] == "tree"),
            None,
        )
        if not sha_sub:
            return branch, []
        sub_tree = cerere_json(
            f"https://api.github.com/repos/{repo}/git/trees/{sha_sub}?recursive=1"
        )
        cai = [
            f"{subfolder}/{e['path']}"
            for e in sub_tree.get("tree", [])
            if e.get("type") == "blob"
        ]
        return branch, cai

    tree = cerere_json(f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1")
    prefix = f"{subfolder.strip('/')}/" if subfolder else ""
    cai = [
        e["path"]
        for e in tree.get("tree", [])
        if e.get("type") == "blob" and (not prefix or e["path"].startswith(prefix))
    ]
    return branch, cai


def este_fisier_valid(path_rel: str, sursa: dict) -> bool:
    p = Path(path_rel)
    nume_mic = p.name.lower()

    if not nume_mic.endswith(sursa["extensii"]):
        return False
    if nume_mic in ("__cts__.xml", "readme.txt", "license.txt", "authors.txt"):
        return False
    if any(part.startswith(".") for part in p.parts):
        return False

    # În TEI XML păstrăm doar textele antice (greacă / latină), sărim traducerile moderne
    if sursa["tip"] == "tei_xml":
        if RE_TRADUCERE_MODERNA.search(nume_mic):
            return False
        if not re.search(r"-(grc|lat)\d*\.xml$", nume_mic):
            return False

    return True


def text_in_json(continut: str, sursa: dict, path_rel: str) -> bytes:
    linii = []
    numar = 1
    for linie in continut.splitlines():
        linie = linie.strip()
        if not linie:
            continue
        linie = re.sub(r"^<[^>]+>\s*", "", linie)
        if linie:
            linii.append(linie)
    if not linii:
        raise ValueError("fișierul text nu conține linii utile")

    p = Path(path_rel)
    titlu = re.sub(r"[._-]+", " ", p.stem).strip()
    autor = p.parent.name.replace("_", " ").strip() if p.parent.name not in ("", ".") else p.stem
    if p.parent.name in ("", ".") and p.stem.isdigit():
        autor = "Anonymous"
    if sursa["tip"] == "tess":
        parti = p.stem.split(".", 1)
        if len(parti) == 2:
            autor, titlu = parti[0].replace("_", " "), parti[1].replace("_", " ")
    if not autor.strip():
        autor = "Ἀνώνυμος" if sursa["limba"] == "gr" else "Anonymous"
    if not titlu.strip():
        titlu = "Χωρὶς τίτλου" if sursa["limba"] == "gr" else "Sine titulo"

    payload = {
        "title": titlu,
        "author": autor,
        "language": "grc" if sursa["limba"] == "gr" else "lat",
        "source": sursa["repo"],
        "chapters": [{
            "number": str(numar),
            "paragraphs": linii,
        }],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def descarca_un_fisier(
    repo: str,
    branch: str,
    path_rel: str,
    destinatie: Path,
    sursa: dict,
) -> tuple[bool, str]:
    url = (
        f"https://raw.githubusercontent.com/{repo}/{branch}/"
        f"{urllib.parse.quote(path_rel, safe='/')}"
    )
    destinatie.parent.mkdir(parents=True, exist_ok=True)

    for incercare in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "GrecLaRo-TextDownloader/1.0"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                continut = resp.read()
            if sursa["tip"] in ("tess", "txt"):
                continut = text_in_json(continut.decode("utf-8", errors="replace"), sursa, path_rel)
            destinatie.write_bytes(continut)
            return True, path_rel
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and incercare < 2:
                time.sleep(2 * (incercare + 1))
                continue
            return False, f"{path_rel} (HTTP {e.code})"
        except Exception as e:
            if incercare < 2:
                time.sleep(2 * (incercare + 1))
                continue
            return False, f"{path_rel} ({e})"
    return False, path_rel


# =============================================================================
# 3. FLUX PRINCIPAL PE PRIORITĂȚI
# =============================================================================
def proceseaza_sursa(sursa: dict, index: IndexDeduplicare):
    repo = sursa["repo"]
    print(f"\n=== [{sursa['ordine']}] {sursa['nume']} ({repo}) ===")

    try:
        branch, toate_caile = obtine_lista_fisiere_github(repo, sursa["subfolder"])
    except urllib.error.HTTPError as e:
        print(f"  [Eroare API GitHub HTTP {e.code}] — dacă e 403, ai atins limita pe oră; așteaptă sau pune GITHUB_TOKEN.")
        return
    except Exception as e:
        print(f"  [Eroare conectare]: {e}")
        return

    valide = [c for c in toate_caile if este_fisier_valid(c, sursa)]
    de_descarcat: list[tuple[str, Path]] = []
    sarite = 0
    cts_in_coada: set[str] = set()

    colectie = "texte_greaca" if sursa["limba"] == "gr" else "texte_latina"
    folder_sursa = FOLDER_IESIRE / colectie / sursa["folder"]

    for path_rel in sorted(valide):
        cheie_exacta = f"{repo}::{path_rel}"
        path_sursa = Path(path_rel)
        if sursa["subfolder"]:
            try:
                path_sursa = path_sursa.relative_to(sursa["subfolder"])
            except ValueError:
                pass
        dest_local = folder_sursa / path_sursa
        if sursa["tip"] in ("tess", "txt"):
            dest_local = dest_local.with_suffix(".json")

        # 1. Deja descărcat anterior
        if cheie_exacta in index.cai_descarcate or dest_local.exists():
            sarite += 1
            continue

        # 2. Deduplicare exactă după ID CTS (tlgXXXX.tlgXXX / phiXXXX.phiXXX / stoaXXXX.stoaXXX)
        cts = extrage_cts_id(path_rel)
        if cts and (cts in index.cts_ids or cts in cts_in_coada):
            sarite += 1
            continue

        # 3. Deduplicare pe nume de autor + titlu pentru sursele inferioare (.tess / .txt)
        if sursa["tip"] == "tess":
            k = cheie_din_cale_tess(Path(path_rel).name)
            if k and k in index.chei_titlu:
                sarite += 1
                continue
        elif sursa["tip"] == "txt":
            k = cheie_din_cale_txt(path_rel)
            if k and k in index.chei_titlu:
                sarite += 1
                continue

        if cts:
            cts_in_coada.add(cts)
        de_descarcat.append((path_rel, dest_local))

    print(
        f"  Găsite valide: {len(valide):,} | Sărite (deja le ai): {sarite:,} | "
        f"De descărcat acum: {len(de_descarcat):,}"
    )

    if MAX_FISIERE_PE_SURSA > 0:
        de_descarcat = de_descarcat[:MAX_FISIERE_PE_SURSA]
        print(f"  Limită activată: se descarcă maximum {len(de_descarcat):,} fișiere din această sursă.")

    if DOAR_PLAN:
        print(f"  Mod plan activ: nu s-au descărcat fișiere pentru {sursa['nume']}.")
        return

    if not de_descarcat:
        return

    descarcate_ok = 0
    erori = 0

    with ThreadPoolExecutor(max_workers=NR_FIRE_DESCARCARE) as pool:
        viitoare = {
            pool.submit(descarca_un_fisier, repo, branch, path_rel, dest, sursa): (path_rel, dest)
            for path_rel, dest in de_descarcat
        }
        for i, fut in enumerate(as_completed(viitoare), start=1):
            path_rel, dest = viitoare[fut]
            ok, msg = fut.result()
            if ok:
                descarcate_ok += 1
                index.inregistreaza_fisier_descarcat(repo, path_rel, dest)
            else:
                erori += 1

            if i % 25 == 0 or i == len(de_descarcat):
                print(
                    f"\r  Progres: {i:,}/{len(de_descarcat):,} | Descărcate: {descarcate_ok:,} | Erori: {erori:,}",
                    end="",
                    flush=True,
                )
            if i % 200 == 0:
                index.salveaza_manifest()

    print()
    index.salveaza_manifest()


def main():
    FOLDER_IESIRE.mkdir(parents=True, exist_ok=True)
    manifest = FOLDER_IESIRE / "_istoric_descarcari.json"
    index = IndexDeduplicare(manifest)

    print("=== PASUL 1: Scanez textele pe care le ai deja ===")
    foldere_scanate = {folder.resolve() for folder in FOLDERE_EXISTENTE}
    for folder in FOLDERE_EXISTENTE:
        index.scaneaza_folder_local(folder)
    if FOLDER_IESIRE.resolve() not in foldere_scanate:
        index.scaneaza_folder_local(FOLDER_IESIRE)

    print("\n=== PASUL 2: Descarc textele lipsă în ordinea calității ===")
    lista_surse = list(SURSE)
    if INCLUDE_PAPIRUSURI_DCLP:
        lista_surse.append(SURSA_DCLP)

    for sursa in lista_surse:
        proceseaza_sursa(sursa, index)

    print(f"\nGata! Toate textele noi sunt în: {FOLDER_IESIRE}")
    print(f"Istoricul (pentru reluare fără duplicate) este salvat în: {manifest}")
    if not DOAR_PLAN:
        script_manifest = RADACINA_PROIECT / "scripts" / "build-text-manifest.mjs"
        subprocess.run(["node", str(script_manifest)], cwd=RADACINA_PROIECT, check=True)
        print(f"Manifestul site-ului a fost actualizat automat: {script_manifest.name}")


if __name__ == "__main__":
    main()