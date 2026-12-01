import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

# =============================================================================
# CONFIGURARE
# =============================================================================
FOLDER_GREACA = Path(__file__).resolve().parent.parent / "data" / "paradigma" / "greaca"
FOLDER_TABELE = FOLDER_GREACA / "tabele"
FOLDER_BACKUP = FOLDER_GREACA / "tabele_backup"
FOLDER_TMP = FOLDER_GREACA / "tabele_tmp"

# True = adaugă "(~)" după formele al căror timp a fost dedus automat
MARCHEAZA_DEDUSE = False

ORDINE_TIMPURI = [
    "Prezent",
    "Imperfect",
    "Viitor",
    "Aorist",
    "Perfect",
    "Mai-mult-ca-perfect",
    "Viitor anterior",
    "Trecut",
    "Nespecificat",
]

# =============================================================================
# PREVERBE (toate normalizate cu σ, fără ς final)
# =============================================================================
PREVERBE = {
    "αμφι": ("αμφι", "αμφ"),
    "αντι": ("αντι", "αντ", "ανθ"),
    "κατα": ("κατα", "κατ", "καθ"),
    "μετα": ("μετα", "μετ", "μεθ"),
    "παρα": ("παρα", "παρ"),
    "περι": ("περι",),
    "προσ": ("προσ",),
    "υπερ": ("υπερ",),
    "ανα": ("ανα", "αν"),
    "απο": ("απο", "απ", "αφ"),
    "δια": ("δια", "δι"),
    "εισ": ("εισ", "εσ"),
    "επι": ("επι", "επ", "εφ"),
    "προ": ("προ",),
    "συν": ("συν", "συμ", "συγ", "συλ", "συρ", "συσ", "συζ", "συ", "ξυν", "ξυμ", "ξυγ"),
    "υπο": ("υπο", "υπ", "υφ"),
    "εκ": ("εκ", "εξ"),
    "εν": ("εν", "εμ", "εγ", "ελ", "ερ"),
}

PREVERBE_PLAT = sorted(
    [(var, canon) for canon, vars_ in PREVERBE.items() for var in vars_],
    key=lambda x: len(x[0]),
    reverse=True,
)


def compile_gr(pattern: str) -> re.Pattern:
    """Compilează un regex grecesc uniformizând sigma final (ς -> σ)."""
    return re.compile(pattern.replace("ς", "σ"))


# =============================================================================
# TERMINAȚII (Indicativ + moduri oblice)
# =============================================================================
RE_MMP_ACT = compile_gr(r"(ειν|η|εις|ης|ει|εμεν|ειμεν|ετε|ειτε|εσαν|εισαν)$")
RE_MMP_MP = compile_gr(r"(μην|σο|το|μεθα|σθε|ντο|ατο)$")
RE_PERF_ACT = compile_gr(r"(α|ας|ε|εν|αμεν|ατε|ασι|ασιν)$")
RE_PERF_MP = compile_gr(r"(μαι|σαι|ται|μεθα|σθε|νται|αται)$")
RE_VIIT_ACT_MED = compile_gr(
    r"(ω|εις|ει|ομεν|ετε|ουσι|ουσιν|ομαι|η|εται|ομεθα|εσθε|ονται|ουμαι|ειται|ουμεθα|εισθε|ουνται)$"
)
RE_AOR1_IND = compile_gr(r"(α|ας|ε|εν|αμεν|ατε|αν|αμην|ω|ατο|αμεθα|ασθε|αντο)$")
RE_SECUNDARE_TEM = compile_gr(r"(ον|ες|ε|εν|ομεν|ετε|ομην|ου|ετο|ομεθα|εσθε|οντο)$")
RE_PRIMARE_TEM = compile_gr(r"(ω|εις|ει|ομεν|ετε|ουσι|ουσιν|ομαι|η|εται|ομεθα|εσθε|ονται)$")

# Moduri oblice (fără augment)
RE_SUBJ_END = compile_gr(r"(ω|ης|η|ωμεν|ητε|ωσι|ωσιν|ωμαι|ηται|ωμεθα|ησθε|ωνται)$")
RE_OPT_AOR1 = compile_gr(r"[σξψ](αιμι|αις|ειας|αι|ειε|ειεν|αιμεν|αιτε|αιεν|ειαν|αιμην|αιο|αιτο|αιμεθα|αισθε|αιντο)$")
RE_OPT_VIIT = compile_gr(r"[σξψ](οιμι|οις|οι|οιμεν|οιτε|οιεν|οιμην|οιο|οιτο|οιμεθα|οισθε|οιντο)$")
RE_IMP_AOR1 = compile_gr(r"[σξψ](ον|ατω|ατε|αντων|ατωσαν|αι|ασθω|ασθε|ασθων|ασθωσαν)$")

# =============================================================================
# VERBE SUPLETIVE ȘI PUTERNIC NEREGULATE (valabile și în compuse cu preverbe)
# =============================================================================
SUPLETIVE_BRUT = {
    "φερω": [
        (r"^οισθησ", "Viitor"),
        (r"^οισ", "Viitor"),
        (r"^(ηνεγκ|ενεγκ|ηνεικ|ενεικ|ηνεχθ|ενεχθ)", "Aorist"),
        (r"^(ενηνοχ|ενηνεγ|ενηνεκ).*(ειν|η|εις|ης|ει|εμεν|ειμεν|ετε|ειτε|εσαν|μην|σο|το|μεθα|σθε|ντο)$", "Mai-mult-ca-perfect"),
        (r"^(ενηνοχ|ενηνεγ|ενηνεκ)", "Perfect"),
    ],
    "οραω": [
        (r"^(οψ|οφθησ)", "Viitor"),
        (r"^(ειδ|ιδ|ωφθ|οφθ)", "Aorist"),
        (r"^(εωρακ|εορακ|ωπ|οπωπ).*(ειν|η|εις|ης|ει|εμεν|ειμεν|ετε|ειτε|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εωρακ|εορακ|εωραμ|ωμμ|ωπ|οπωπ)", "Perfect"),
        (r"^(εωρων|εωρας|εωρα|εωρωμ|εωρατ|ωρων)", "Imperfect"),
    ],
    "ερχομαι": [
        (r"^(ελευσ|ειμι$|ει$|εισι$|ιμεν$|ιτε$|ιασι)", "Viitor"),
        (r"^(ηλθ|ελθ|ηλυθ|ελυθ)", "Aorist"),
        (r"^εληλυθ.*(ειν|η|εις|ης|ει|εμεν|ειμεν|ετε|ειτε|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^εληλυθ", "Perfect"),
        (r"^(ηρχ|ηα$|ηει|ημεν$|ητε$|ησαν$)", "Imperfect"),
    ],
    "λεγω": [
        (r"^(ερω$|ερεις$|ερει$|ερουμεν$|ερειτε$|ερουσι|ερε|ρηθησ|λεχθησ|λεξ)", "Viitor"),
        (r"^(ειπ|ερρηθ|ελεξ|ελεχθ|ελεγην)", "Aorist"),
        (r"^(ειρηκ|ειρημ|λελεγ|λελεκ|λελοχ).*(ειν|η|εις|ης|ει|εμεν|ετε|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(ειρηκ|ειρημ|λελεγ|λελεκ|λελοχ)", "Perfect"),
    ],
    "εσθιω": [
        (r"^(εδομ|εδει|εδεται|εδεσθ|φαγομ|φαγει)", "Viitor"),
        (r"^(εφαγ|φαγ|ηδεσθ)", "Aorist"),
        (r"^(εδηδοκ|εδηδεσ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εδηδοκ|εδηδεσ)", "Perfect"),
    ],
    "πινω": [
        (r"^(πιομ|πιει$|πιεται|πιουμεθ|πιεσθ|πιοντ|ποθησ)", "Viitor"),
        (r"^(επι(ον|ες|ε|ομεν|ετε)|πι(ον|ες|ε|ω|ης|η|οι|θι)|εποθ)", "Aorist"),
        (r"^(πεπωκ|πεπομ|πεποτ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(πεπωκ|πεπο)", "Perfect"),
    ],
    "τρεχω": [
        (r"^(δραμουμ|δραμει|δραμουντ|θρεξ)", "Viitor"),
        (r"^(εδραμ|δραμ|εθρεξ)", "Aorist"),
        (r"^(δεδραμηκ|δεδρομ).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(δεδραμηκ|δεδρομ)", "Perfect"),
    ],
    "αιρεω": [
        (r"^(αιρησ|αιρεθησ)", "Viitor"),
        (r"^(ειλ|ελ(ον|ες|ε|ω|ης|η|οι|ομ|ου|ετο|ομεθα|εσθε|οντο)|ηρεθ|αιρεθ)", "Aorist"),
        (r"^(ηρηκ|ηρημ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(ηρηκ|ηρημ)", "Perfect"),
    ],
    "ωνεομαι": [
        (r"^(ωνησ|ωνηθησ)", "Viitor"),
        (r"^(επρια|πρια|εωνηθ)", "Aorist"),
        (r"^εωνημ.*(μην|σο|το|μεθα|σθε|ντο)$", "Mai-mult-ca-perfect"),
        (r"^εωνημ", "Perfect"),
    ],
    "πασχω": [
        (r"^πεισ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)$", "Viitor"),
        (r"^(επαθ|παθ)", "Aorist"),
        (r"^πεπονθ.*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^πεπονθ", "Perfect"),
    ],
    "πιπτω": [
        (r"^(πεσουμ|πεσει|πεσουντ)", "Viitor"),
        (r"^(επεσ|πεσ)", "Aorist"),
        (r"^πεπτωκ.*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^πεπτωκ", "Perfect"),
    ],
    "εχω": [
        (r"^(εξ(ω|εις|ει|ομεν|ετε|ουσι|ομαι|εται)|σχησ)", "Viitor"),
        (r"^(εσχ(ον|ες|ε|ομεν|ετε|ομην|ου|ετο|εθ)|σχ(ον|ες|ε|ω|ης|η|οι|ες$|ομην))", "Aorist"),
        (r"^εσχη(κ|μ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^εσχη(κ|μ|σ|τ)", "Perfect"),
        (r"^ειχ", "Imperfect"),
    ],
    "γιγνομαι": [
        (r"^γενησ", "Viitor"),
        (r"^(εγενομ|εγενου|εγενετ|εγενομεθ|εγενεσθ|εγενοντ|γενομ|γενωμ|γενοιμ|γενου$|εγενηθ|γενηθ)", "Aorist"),
        (r"^(γεγον|γεγενη).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(γεγον|γεγενη)", "Perfect"),
    ],
    "γινομαι": [
        (r"^γενησ", "Viitor"),
        (r"^(εγενομ|εγενου|εγενετ|εγενομεθ|εγενεσθ|εγενοντ|γενομ|γενωμ|γενοιμ|γενου$|εγενηθ|γενηθ)", "Aorist"),
        (r"^(γεγον|γεγενη).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(γεγον|γεγενη)", "Perfect"),
    ],
    "τικτω": [
        (r"^(τεξ|τεκουμ)", "Viitor"),
        (r"^(ετεκ|τεκ)", "Aorist"),
        (r"^τετοκ.*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^τετοκ", "Perfect"),
    ],
    "θνησκω": [
        (r"^τεθνηξ", "Viitor anterior"),
        (r"^θαν(ουμ|ει|ουντ)", "Viitor"),
        (r"^(εθαν|θαν)", "Aorist"),
        (r"^(τεθνηκ|τεθνα).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(τεθνηκ|τεθνα)", "Perfect"),
    ],
    "λαμβανω": [
        (r"^(ληψ|λαμψ|ληφθησ)", "Viitor"),
        (r"^(ελαβ|λαβ|εληφθ|ελαμφθ|ληφθ)", "Aorist"),
        (r"^(ειληφ|ειλημ|λεληφ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(ειληφ|ειλημ|ειληπ|λεληφ)", "Perfect"),
    ],
    "μανθανω": [
        (r"^μαθησ", "Viitor"),
        (r"^(εμαθ|μαθ)", "Aorist"),
        (r"^μεμαθηκ.*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^μεμαθηκ", "Perfect"),
    ],
    "λανθανω": [
        (r"^(λησ|λασ)", "Viitor"),
        (r"^(ελαθ|λαθ)", "Aorist"),
        (r"^(λεληθ|λελησ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(λεληθ|λελησ)", "Perfect"),
    ],
    "τυγχανω": [
        (r"^τευξ", "Viitor"),
        (r"^(ετυχ|τυχ)", "Aorist"),
        (r"^(τετυχηκ|τετευχ).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(τετυχηκ|τετευχ)", "Perfect"),
    ],
    "ευρισκω": [
        (r"^(ευρησ|ευρεθησ)", "Viitor"),
        (r"^(ηυρ|ευρ)(ον|ες|ε|ομεν|ετε|ομην|ου|ετο|εθη|ω|ης|η|οι)", "Aorist"),
        (r"^(ηυρηκ|ευρηκ|ευρημ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(ηυρηκ|ευρηκ|ηυρημ|ευρημ)", "Perfect"),
    ],
    "βαινω": [
        (r"^βησ(ομαι|ει|η|εται|ομεθα|εσθε|ονται|ω|εις|ει|ομεν|ετε|ουσι)", "Viitor"),
        (r"^(εβη(ν|ς|μεν|τε|σαν|σ)?$|βη(ν|ς|μεν|τε|σαν|θι)|βω$|βης$|βη$|βαιην|εβαθ)", "Aorist"),
        (r"^(βεβηκ|βεβα).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(βεβηκ|βεβα)", "Perfect"),
    ],
    "γιγνωσκω": [
        (r"^(γνωσ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)|γνωσθησ)", "Viitor"),
        (r"^(εγνω(ν|ς|μεν|τε|σαν|σθ)?$|γνω(ν|ς|μεν|τε|σαν|θι|ω|ης|η|οι)|εγνωσθ)", "Aorist"),
        (r"^(εγνωκ|εγνωσμ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εγνωκ|εγνωσμ|εγνωστ)", "Perfect"),
    ],
    "γινωσκω": [
        (r"^(γνωσ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)|γνωσθησ)", "Viitor"),
        (r"^(εγνω(ν|ς|μεν|τε|σαν|σθ)?$|γνω(ν|ς|μεν|τε|σαν|θι|ω|ης|η|οι)|εγνωσθ)", "Aorist"),
        (r"^(εγνωκ|εγνωσμ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εγνωκ|εγνωσμ|εγνωστ)", "Perfect"),
    ],
    "διδωμι": [
        (r"^(δωσ|δοθησ)", "Viitor"),
        (r"^(εδωκ|εδο(μεν|τε|σαν|μην|σο|ου|το|μεθα|σθε|ντο|θ)|δω$|δως$|δωμεν|δοι|δος$|δοτε$)", "Aorist"),
        (r"^(δεδωκ|δεδο).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(δεδωκ|δεδο)", "Perfect"),
        (r"^εδιδ", "Imperfect"),
    ],
    "τιθημι": [
        (r"^(θησ|τεθησ)", "Viitor"),
        (r"^(εθηκ|εθε(μεν|τε|σαν|μην|σο|ου|το|μεθα|σθε|ντο)|ετεθ|θω$|θης$|θη$|θειην|θες$|θετε$)", "Aorist"),
        (r"^(τεθεικ|τεθηκ|τεθειμ|τεθεμ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(τεθεικ|τεθηκ|τεθει|τεθεμ)", "Perfect"),
        (r"^ετιθ", "Imperfect"),
    ],
    "ιημι": [
        (r"^(ησ(ω|εις|ει|ομεν|ετε|ουσι|ομαι|εται)|εθησ)", "Viitor"),
        (r"^(ηκ(α|ας|ε|εν)|ει(μεν|τε|σαν|μην|σο|το|μεθα|σθε|ντο|θ)|εθ(ην|ης|η))", "Aorist"),
        (r"^(εικ|ειμ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(εικ|ειμαι|εισαι|ειται)", "Perfect"),
        (r"^(ιει|ιην|ιης|ιη|ιεμεν|ιετε|ιεσαν|ιεμην)", "Imperfect"),
    ],
    "ιστημι": [
        (r"^εστηξ", "Viitor anterior"),
        (r"^(στησ|σταθησ)", "Viitor"),
        (r"^(εστησ|εστη(ν|ς|μεν|τε|σαν)?$|στη(ν|ς|μεν|τε|σαν|θι)|στω$|στης$|σταιην|εσταθ)", "Aorist"),
        (r"^(ειστηκ|εστηκ|εστα).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(εστηκ|εστα(μεν|τε|ασι|σι))", "Perfect"),
        (r"^(ιστη|ιστα)", "Imperfect"),
    ],
    "ειμι": [
        (r"^εσ(ομαι|ει|η|ται|ομεθα|εσθε|ονται)$", "Viitor"),
        (r"^(ην$|η$|ησθα$|ης$|ημεν$|ητε$|ησαν$|ηα$|ηει)", "Imperfect"),
    ],
    "οιδα": [
        (r"^εισ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)$", "Viitor"),
        (r"^(ηδει|ηδη|ηδης|ηδεισθα|ησμεν|ηστε|ησαν)$", "Mai-mult-ca-perfect"),
        (r"^(οιδ|οισθ|ισμεν|ιστε|ισασι|ειδω|ειδειην|ισθι)", "Perfect"),
    ],
    "αγω": [
        (r"^(αξ(ω|εις|ει|ομεν|ετε|ουσι|ομαι|εται)|αχθησ)", "Viitor"),
        (r"^(αγηγ|αγαγοχ|αγειοχ|αγηοχ|αγεωχ|ηχ).*(ειν|η|εις|ης|ει|εμεν|ειμεν|ετε|ειτε|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(αγηγ|αγαγοχ|αγειοχ|αγηοχ|αγεωχ|ηχ|ηγμ|ηξαι|ηκται)", "Perfect"),
        (r"^(ηγαγ|αγαγ|ηξ(α|ας|ε|αμεν|ατε|αν|αμην)|ηχθ|αχθ)", "Aorist"),
        (r"^(ηγ(ον|ες|ε|ομεν|ετε|ομην|ου|ετο)|αγεσκ)", "Imperfect"),
    ],
    "ακουω": [
        (r"^(ακουσ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)|ακουσθησ)", "Viitor"),
        (r"^(ηκουσ|ακουσ(α|ας|ε|αμεν|ατε|αν|ω|ης|η|αι|ον$)|ηκουσθ)", "Aorist"),
        (r"^(ηκηκο|ακηκο).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(ακηκο|ηκουσμ)", "Perfect"),
    ],
    "βαλλω": [
        (r"^(βληθησ|βαλ(ω|εις|ει|ομεν|ετε|ουσι|ουμ|ειτ|ουντ))$", "Viitor"),
        (r"^(εβαλ(ον|ες|ε|ομεν|ετε|ομην|ου|ετο|ομεθα|εσθε|οντο)|βαλ(ον|ες|ε|οι)|εβληθ|βληθ)", "Aorist"),
        (r"^(βεβληκ|βεβλημ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(βεβληκ|βεβλη)", "Perfect"),
    ],
    "καλεω": [
        (r"^(κληθησ|καλεσ(ω|εις|ει|ομεν|ετε|ουσι|ομαι))", "Viitor"),
        (r"^(εκαλεσ|εκληθ|κληθ)", "Aorist"),
        (r"^(κεκληκ|κεκλημ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(κεκληκ|κεκλη)", "Perfect"),
    ],
    "ολλυμι": [
        (r"^ολ(ω$|εις$|ει$|ουμ|ειτ|ουντ|εσ(ω|εις))", "Viitor"),
        (r"^(ωλεσ|ωλομ|ωλου|ωλετ|ωλομεθ|ωλεσθ|ωλοντ|ολεσ|ολωμ|ολοιμ)", "Aorist"),
        (r"^(ολωλ|ωλωλ).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^ολωλ", "Perfect"),
    ],
    "πειθω": [
        (r"^(πεισ(ω|εις|ει|ομεν|ετε|ουσι|ομαι|εται)|πεισθησ)", "Viitor"),
        (r"^(επεισ|επιθ|πιθ|επεισθ|πεισθ)", "Aorist"),
        (r"^(πεπεικ|πεποιθ|πεπεισ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(πεπεικ|πεποιθ|πεπεισ)", "Perfect"),
    ],
    "πυνθανομαι": [
        (r"^πευσ", "Viitor"),
        (r"^(επυθ|πυθ)", "Aorist"),
        (r"^πεπυσ.*(μην|σο|το|μεθα|σθε|ντο)$", "Mai-mult-ca-perfect"),
        (r"^πεπυσ", "Perfect"),
    ],
    "επομαι": [
        (r"^εψ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)", "Viitor"),
        (r"^(εσπ|σπ)(ομην|ου|ετο|ομεθα|εσθε|οντο|ωμαι|οιμην)", "Aorist"),
        (r"^ειπ(ομην|ου|ετο|ομεθα|εσθε|οντο)", "Imperfect"),
    ],
    "φευγω": [
        (r"^φευξ", "Viitor"),
        (r"^(εφυγ|φυγ)", "Aorist"),
        (r"^πεφευγ.*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^πεφευγ", "Perfect"),
    ],
    "ελαυνω": [
        (r"^(ελω$|ελας$|ελα$|ελωμεν$|ελατε$|ελωσι|ελασ(ω|εις)|ελαθησ)", "Viitor"),
        (r"^(ηλασ|ελασ(α|ας|ε)|ηλαθ|ελαθ)", "Aorist"),
        (r"^(εληλακ|εληλαμ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εληλακ|εληλα)", "Perfect"),
    ],
    "εγειρω": [
        (r"^(εγερω|εγερθησ)", "Viitor"),
        (r"^(ηγειρ|ηγρομ|ηγρετ|ηγερθ|εγερθ)", "Aorist"),
        (r"^(εγρηγορ|εγηγερ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εγρηγορ|εγηγερ)", "Perfect"),
    ],
    "ομνυμι": [
        (r"^(ομουμ|ομει|ομουντ|ομοθησ)", "Viitor"),
        (r"^(ωμοσ|ωμοθ|ομοσ)", "Aorist"),
        (r"^ομωμο.*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^ομωμο", "Perfect"),
    ],
    "χαιρω": [
        (r"^χαιρησ", "Viitor"),
        (r"^(εχαρη|χαρη)(ν|ς|μεν|τε|σαν|ναι)?$", "Aorist"),
        (r"^(κεχαρηκ|κεχαρμ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(κεχαρηκ|κεχαρμ)", "Perfect"),
    ],
    "οιομαι": [
        (r"^οιησ", "Viitor"),
        (r"^(ωηθ|οιηθ)", "Aorist"),
        (r"^(ωμην|ωου|ωετο|ωμεθα|ωεσθε|ωντο|ωομην)$", "Imperfect"),
    ],
    "οιμαι": [
        (r"^οιησ", "Viitor"),
        (r"^(ωηθ|οιηθ)", "Aorist"),
        (r"^(ωμην|ωου|ωετο|ωμεθα|ωεσθε|ωντο|ωομην)$", "Imperfect"),
    ],
}

# Precompilăm toate regulile supletive cu uniformizarea ς -> σ
SUPLETIVE = {
    lema: [(compile_gr(pat), timp) for pat, timp in reguli]
    for lema, reguli in SUPLETIVE_BRUT.items()
}

# =============================================================================
# UTILITARE FONETICE & MORFOLOGICE
# =============================================================================
CONSOANE = set("βγδζθκλμνξπρστφχψ")
VOCALE = set("αεηιουω")
DISIMILARE_ASPIRATE = {("τ", "θ"), ("π", "φ"), ("κ", "χ")}


def curata_greaca(text: str) -> str:
    """Elimină parantezele dialectale, accentele, spiritele, cantitatea și transformă ς -> σ."""
    text = re.sub(r"\s*\([^)]*\)", "", text).strip().lower()
    descompus = unicodedata.normalize("NFD", text)
    fara_semne = "".join(c for c in descompus if unicodedata.category(c) != "Mn")
    fara_semne = fara_semne.replace("ς", "σ")
    return re.sub(r"[^α-ω]", "", fara_semne)


def are_circumflex_pe_final(forma_bruta: str) -> bool:
    """Detectează circumflex (perispomeni, U+0342) pe terminația cuvântului (ex. μενῶ, βαλῶ)."""
    text = re.sub(r"\s*\([^)]*\)", "", forma_bruta).strip().lower()
    if not text:
        return False
    final = unicodedata.normalize("NFD", text[-5:])
    return "\u0342" in final


def este_verb_contract(lema_bruta: str, lema_simpla: str) -> bool:
    if re.search(r"[αεο](ω|ομαι)$", lema_simpla):
        return True
    return are_circumflex_pe_final(lema_bruta)


def extrage_tema_prezent(lema_simpla: str) -> str:
    for term in ("ομαι", "αμαι", "εμαι", "υμαι", "ωμαι", "ω", "μι"):
        if lema_simpla.endswith(term) and len(lema_simpla) > len(term):
            return lema_simpla[: -len(term)]
    return lema_simpla


def descompune_preverbe(lema_norm: str, forma_norm: str) -> tuple[str, str]:
    """Scoate preverbele comune dintre lemă și formă (inclusiv eliziuni, asimilări și προ+ε -> πρου)."""
    l_cur, f_cur = lema_norm, forma_norm

    for _ in range(3):
        gasit = False
        for var_l, canon in PREVERBE_PLAT:
            if not l_cur.startswith(var_l):
                continue
            rest_l = l_cur[len(var_l):]
            if len(rest_l) < 3:
                continue

            if canon == "προ" and f_cur.startswith("πρου") and len(f_cur) >= 6:
                l_cur = rest_l
                f_cur = "ε" + f_cur[4:]
                gasit = True
                break

            for var_f in sorted(PREVERBE[canon], key=len, reverse=True):
                if f_cur.startswith(var_f) and len(f_cur) - len(var_f) >= 2:
                    l_cur = rest_l
                    f_cur = f_cur[len(var_f):]
                    gasit = True
                    break

            if gasit:
                break

        if not gasit:
            break

    return l_cur, f_cur


def are_reduplicare_consoana(f: str) -> bool:
    candidati = [f]
    if f.startswith("ε") and len(f) > 4:
        candidati.append(f[1:])

    for c in candidati:
        if len(c) < 4:
            continue
        c1, v, c2 = c[0], c[1], c[2]
        if v == "ε" and c1 in CONSOANE and c2 in CONSOANE:
            if c1 == c2 or (c1, c2) in DISIMILARE_ASPIRATE:
                return True
    return False


def are_reduplicare_atica(f: str) -> bool:
    return bool(
        re.match(r"^[αεηοω]([βγδζθκλμνπρστφχ])(?:η|ω|ει|α)\1", f)
        or re.match(r"^εγρηγορ", f)
    )


def are_augment_vizibil(f: str, lema_simpla: str) -> bool:
    if not f or not lema_simpla:
        return False
    if f.startswith("ε") and lema_simpla[0] in CONSOANE:
        return True
    if f.startswith("η") and lema_simpla.startswith(("βουλ", "δυνα", "μελλ")):
        return True
    if f.startswith("η") and lema_simpla[0] in ("α", "ε"):
        return True
    if f.startswith("ω") and lema_simpla[0] == "ο":
        return True
    if f.startswith("ει") and lema_simpla[0] == "ε":
        return True
    if f.startswith("ηυ") and lema_simpla.startswith(("αυ", "ευ")):
        return True
    if f.startswith(("εω", "εα", "εου")) and lema_simpla[0] in VOCALE:
        return True
    return False


def variante_fara_augment(tema: str, lema_simpla: str) -> set[str]:
    variante = {tema}
    if not tema or not lema_simpla:
        return variante

    if tema.startswith("ερρ") and lema_simpla.startswith("ρ"):
        variante.add("ρ" + tema[3:])
    if tema.startswith("ε") and len(tema) > 2:
        variante.add(tema[1:])
    if tema.startswith("η") and lema_simpla.startswith(("βουλ", "δυνα", "μελλ")):
        variante.add(tema[1:])
    if tema.startswith("η") and lema_simpla[0] in ("α", "ε"):
        variante.add(lema_simpla[0] + tema[1:])
        if lema_simpla.startswith(("αι", "ει", "αυ", "ευ")):
            variante.add(lema_simpla[:2] + tema[1:])
    if tema.startswith("ω") and lema_simpla[0] == "ο":
        variante.add("ο" + tema[1:])
        if lema_simpla.startswith("οι"):
            variante.add("οι" + tema[1:])
    if tema.startswith("ει") and lema_simpla[0] == "ε":
        variante.add("ε" + tema[2:])
    if tema.startswith("ηυ") and lema_simpla.startswith(("αυ", "ευ")):
        variante.add(lema_simpla[:2] + tema[2:])
    if tema.startswith("εω") and lema_simpla[0] in ("ο", "ω"):
        variante.add(lema_simpla[0] + tema[2:])
    if tema.startswith("εα") and lema_simpla[0] == "α":
        variante.add("α" + tema[2:])

    return variante


def este_imperfect_contract(f: str, tema_prez: str, lema_simpla: str) -> bool:
    if not tema_prez or tema_prez[-1] not in ("α", "ε", "ο"):
        return False
    rad, voc = tema_prez[:-1], tema_prez[-1]
    if not rad:
        return False

    if voc == "ε":
        endings = r"(ουν|εισ|ει|ουμεν|ειτε|ουμην|ου|ειτο|ουμεθα|εισθε|ουντο)"
    elif voc == "α":
        endings = r"(ων|ασ|α|ωμεν|ατε|ωμην|ω|ατο|ωμεθα|ασθε|ωντο)"
    else:
        endings = r"(ουν|ουσ|ου|ουμεν|ουτε|ουμην|ουτο|ουμεθα|ουσθε|ουντο)"

    m = re.match(rf"^(.+?){endings}$", f)
    if not m:
        return False
    return rad in variante_fara_augment(m.group(1), lema_simpla)


# =============================================================================
# MOTORUL PRINCIPAL DE CLASIFICARE (PE TOATE MODURILE)
# =============================================================================
def ghiceste_timp_greaca(
    forma_bruta: str,
    lema_bruta: str,
    mod: str = "Indicativ",
    diateza: str = "",
    pers: str = "",
) -> str:
    f_total = curata_greaca(forma_bruta)
    l_total = curata_greaca(lema_bruta)
    if not f_total or not l_total:
        return "Nespecificat"

    lema_s, f = descompune_preverbe(l_total, f_total)
    tema_prez = extrage_tema_prezent(lema_s)
    contract = este_verb_contract(lema_bruta, lema_s)
    lema_deja_redup = are_reduplicare_consoana(lema_s) or are_reduplicare_atica(lema_s)
    forma_redup = (not lema_deja_redup) and (
        are_reduplicare_consoana(f) or are_reduplicare_atica(f)
    )
    are_aug = are_augment_vizibil(f, lema_s)

    # 1. Verbe supletive și puternic neregulate (inclusiv compusele lor)
    if lema_s in SUPLETIVE:
        for pat, timp in SUPLETIVE[lema_s]:
            if pat.search(f):
                return timp

    # 2. Moduri oblice (Conjunctiv, Optativ, Imperativ) — nu au augment și nici imperfect/MMP
    if mod in ("Conjunctiv", "Optativ", "Imperativ"):
        if forma_redup:
            return "Perfect"
        if re.search(r"θ(ω|ησ|η|ωμεν|ητε|ωσι|ειην|ειησ|ειη|ειμεν|ειτε|ειεν|ητι|ητω|ητε|εντων)$", f):
            return "Aorist"
        if mod == "Optativ":
            if RE_OPT_AOR1.search(f):
                return "Aorist"
            if RE_OPT_VIIT.search(f) and not tema_prez.endswith(("σ", "ξ", "ψ")):
                return "Viitor"
        if mod == "Imperativ" and RE_IMP_AOR1.search(f):
            return "Aorist"
        if mod == "Conjunctiv" and re.search(r"[σξψ]" + RE_SUBJ_END.pattern, f):
            if not tema_prez.endswith(("σ", "ξ", "ψ")):
                return "Aorist"
        if tema_prez and f.startswith(tema_prez):
            return "Prezent"
        return "Nespecificat"

    # 3. Indicativ (și "Alte moduri")
    # Viitor lichid/nazal/atic cu circumflex pe terminație (ex. μενῶ vs. μένω)
    if (not contract) and (not are_aug) and are_circumflex_pe_final(forma_bruta):
        if compile_gr(r"(ω|εις|ει|ουμεν|ειτε|ουσι|ουσιν|ουμαι|ειται|ουμεθα|εισθε|ουνται)$").search(f):
            if not forma_redup:
                return "Viitor"

    if f == lema_s:
        return "Prezent"

    # Viitor anterior (reduplicare + sigmatic de viitor)
    if forma_redup and not are_aug:
        if compile_gr(r"[σξψ]" + RE_VIIT_ACT_MED.pattern).search(f):
            return "Viitor anterior"

    # Mai-mult-ca-perfect activ și mediopasiv
    if compile_gr(r"[κχφ]" + RE_MMP_ACT.pattern).search(f):
        return "Mai-mult-ca-perfect"
    if forma_redup and RE_MMP_ACT.search(f):
        return "Mai-mult-ca-perfect"
    if forma_redup and RE_MMP_MP.search(f):
        return "Mai-mult-ca-perfect"

    # Perfect activ și mediopasiv
    if compile_gr(r"[κχφ]" + RE_PERF_ACT.pattern).search(f):
        return "Perfect"
    if forma_redup and RE_PERF_ACT.search(f):
        return "Perfect"
    if forma_redup and RE_PERF_MP.search(f):
        return "Perfect"

    # Viitor pasiv (-θήσομαι, -ήσομαι)
    if compile_gr(r"(θησ|ησ)(ομαι|ει|η|εται|ομεθα|εσθε|ονται)$").search(f) and not are_aug:
        return "Viitor"

    # Aorist pasiv I (-θην/-φθην/-χθην/-σθην) și II (-ην)
    if compile_gr(r"θη(ν|ς|μεν|τε|σαν)?$").search(f) and len(f) > 3:
        return "Aorist"
    if compile_gr(r"η(ν|ς|μεν|τε|σαν)?$").search(f) and are_aug and not contract and not lema_s.endswith("μι"):
        return "Aorist"

    # Forme iterative în -σκον (imperfect iterativ vs. aorist iterativ)
    if not tema_prez.endswith("σκ"):
        if compile_gr(r"[σξψ]ασκ(ον|ες|ε|εν|ομεν|ετε|ομην|ετο)$").search(f):
            return "Aorist"
        m_iter = compile_gr(
            r"^(.+?)[αεο]?σκ(ον|ες|ε|εν|ομεν|ετε|ομην|ου|ετο|ομεθα|εσθε|οντο)$"
        ).match(f)
        if m_iter:
            if tema_prez in variante_fara_augment(m_iter.group(1), lema_s):
                return "Imperfect"
            return "Aorist"

    # Aorist I sigmatic activ/mediu (-σα/-ξα/-ψα)
    m_aor1 = compile_gr(r"([σξψ])" + RE_AOR1_IND.pattern).search(f)
    if m_aor1:
        if f.endswith(("σω", "ξω", "ψω")):
            if are_aug or (diateza in ("Mediu", "Mediopasiv") and pers == "Pers. II"):
                return "Aorist"
        else:
            return "Aorist"

    # Aorist I lichid/nazal (-λα/-ρα/-μα/-να)
    if compile_gr(r"[λρμν](α|ας|ε|εν|αμεν|ατε|αν|αμην|ατο|αμεθα|ασθε|αντο)$").search(f):
        if are_aug or not forma_redup:
            return "Aorist"

    # Viitor activ/mediu sigmatic (-σω/-ξω/-ψω, -σομαι)
    m_viit = compile_gr(r"([σξψ])" + RE_VIIT_ACT_MED.pattern).search(f)
    if m_viit and not are_aug:
        if not tema_prez.endswith(m_viit.group(1)):
            return "Viitor"

    # Imperfect verbe contracte (-άω, -έω, -όω)
    if contract and este_imperfect_contract(f, tema_prez, lema_s):
        return "Imperfect"

    # Timpuri trecute tematice (-ον/-ες/-ε/-ομην): Imperfect vs. Aorist II
    m_sec = compile_gr(r"^(.+?)" + RE_SECUNDARE_TEM.pattern).match(f)
    if m_sec:
        if tema_prez in variante_fara_augment(m_sec.group(1), lema_s):
            return "Imperfect"
        return "Aorist"

    # Prezent (tematic sau contract)
    if not are_aug and tema_prez and f.startswith(tema_prez):
        if RE_PRIMARE_TEM.fullmatch(f[len(tema_prez):]):
            return "Prezent"
    if contract and not are_aug:
        rad = tema_prez[:-1] if tema_prez and tema_prez[-1] in "αεο" else tema_prez
        if rad and f.startswith(rad) and compile_gr(
            r"(ω|ας|α|εις|ει|ους|ου|ωμεν|ουμεν|ατε|ειτε|ουτε|ωσι|ουσι|ωμαι|ουμαι|αται|ειται|ουται)$"
        ).search(f):
            return "Prezent"

    return "Nespecificat"


# =============================================================================
# PROCESARE PE TOATE FIȘIERELE
# =============================================================================
def sorteaza_timpuri(timpuri_dict: dict) -> dict:
    rang = {t: i for i, t in enumerate(ORDINE_TIMPURI)}
    return {
        t: timpuri_dict[t]
        for t in sorted(timpuri_dict.keys(), key=lambda x: (rang.get(x, 999), x))
    }


def adauga_in_celula(dest: dict, timp: str, diateza: str, numar: str, pers: str, forma: str):
    celule_num = dest.setdefault(timp, {}).setdefault(diateza, {}).setdefault(numar, {})
    existent = celule_num.get(pers, "")
    lista = [x.strip() for x in existent.split(" / ") if x.strip()]
    if forma not in lista:
        lista.append(forma)
    celule_num[pers] = " / ".join(lista)


def repara_verb(lema: str, bloc_verb: dict) -> tuple[int, int]:
    moduri = bloc_verb.get("moduri")
    if not moduri:
        return 0, 0

    mutate = 0
    ramase = 0
    for mod, timpuri in list(moduri.items()):
        if "Nespecificat" not in timpuri:
            continue

        nespec = timpuri.pop("Nespecificat")
        for diateza, numere in nespec.items():
            for numar, persoane in numere.items():
                for pers, valoare in persoane.items():
                    for forma in (x.strip() for x in valoare.split(" / ") if x.strip()):
                        timp_nou = ghiceste_timp_greaca(
                            forma, lema, mod=mod, diateza=diateza, pers=pers
                        )
                        if timp_nou != "Nespecificat":
                            mutate += 1
                            text_final = f"{forma} (~)" if MARCHEAZA_DEDUSE else forma
                        else:
                            ramase += 1
                            text_final = forma
                        adauga_in_celula(timpuri, timp_nou, diateza, numar, pers, text_final)

        moduri[mod] = sorteaza_timpuri(timpuri)

    return mutate, ramase


def scrie_json_pe_linie(cale: Path, date: dict):
    elemente = sorted(date.items())
    with open(cale, "w", encoding="utf-8") as out:
        out.write("{\n")
        for i, (k, v) in enumerate(elemente):
            virgula = "," if i < len(elemente) - 1 else ""
            out.write(
                f"  {json.dumps(k, ensure_ascii=False)}: "
                f"{json.dumps(v, ensure_ascii=False, separators=(',', ':'))}{virgula}\n"
            )
        out.write("}\n")


def main():
    if not FOLDER_TABELE.exists():
        print(f"Nu am găsit folderul: {FOLDER_TABELE}")
        return

    # Copie de siguranță automată (doar prima dată, ca să rămână originalul intact)
    if not FOLDER_BACKUP.exists():
        print(f"Creez backup inițial în: {FOLDER_BACKUP}")
        shutil.copytree(FOLDER_TABELE, FOLDER_BACKUP)

    if FOLDER_TMP.exists():
        shutil.rmtree(FOLDER_TMP)
    FOLDER_TMP.mkdir(parents=True, exist_ok=True)

    foloseste_backup = "--from-backup" in sys.argv
    folder_sursa = FOLDER_BACKUP if foloseste_backup else FOLDER_TABELE
    if not folder_sursa.exists():
        raise FileNotFoundError(f"Nu am găsit sursa: {folder_sursa}")
    if foloseste_backup:
        print(f"Refac tabelele din backupul original: {FOLDER_BACKUP}")

    fisiere = sorted(folder_sursa.glob("*.json"))
    total_verbe = 0
    total_mutate = 0
    total_ramase = 0

    for fisier in fisiere:
        date = json.loads(fisier.read_text(encoding="utf-8"))
        m_fis, r_fis, v_fis = 0, 0, 0

        for lema, pos_dict in date.items():
            for cheie_pos, bloc in pos_dict.items():
                if cheie_pos.startswith("verb"):
                    v_fis += 1
                    m, r = repara_verb(lema, bloc)
                    m_fis += m
                    r_fis += r

        scrie_json_pe_linie(FOLDER_TMP / fisier.name, date)
        total_verbe += v_fis
        total_mutate += m_fis
        total_ramase += r_fis
        print(f"  {fisier.name:<12} | verbe: {v_fis:>5,} | reclasificate: {m_fis:>6,} | ramase: {r_fis:>5,}")

    # Înlocuim curat folderul tabele/ doar după ce toate fișierele au fost scrise fără erori
    shutil.rmtree(FOLDER_TABELE)
    FOLDER_TMP.rename(FOLDER_TABELE)

    total_gasite = total_mutate + total_ramase
    procent = (total_mutate / total_gasite * 100) if total_gasite else 100.0
    print("\n" + "=" * 65)
    print(f"GATA! Verbe procesate: {total_verbe:,}")
    print(f"Forme reclasificate:   {total_mutate:,}")
    print(f"Rămase Nespecificat:   {total_ramase:,} ({procent:.1f}% rezolvate)")
    print(f"Salvat direct în:      {FOLDER_TABELE}")
    print(f"Original păstrat în:   {FOLDER_BACKUP}")


if __name__ == "__main__":
    main()