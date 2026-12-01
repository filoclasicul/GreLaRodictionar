import json
import re
import shutil
import unicodedata
from collections import defaultdict
from pathlib import Path

# =============================================================================
# CONFIGURARE
# =============================================================================
FOLDER_TABELE = Path(r"C:\GrecLaRo\GreLaRodictionar\data\paradigma\greaca\tabele")
FOLDER_IESIRE = Path(r"C:\GrecLaRo\GreLaRodictionar\data\paradigma\greaca\tabele_organizate")

# False = rulează doar testul din consolă pe verbele-exemplu (nu modifică nimic pe disc)
# True  = procesează toate fișierele din FOLDER_TABELE și salvează rezultatul în FOLDER_IESIRE
PROCESEAZA_FISIERE = False

# True = adaugă "(~)" după formele al căror timp a fost dedus de script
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
# PREVERBE (cu variante elidate, aspirate și asimilate)
# =============================================================================
PREVERBE = {
    "αμφι": ("αμφι", "αμφ"),
    "αντι": ("αντι", "αντ", "ανθ"),
    "κατα": ("κατα", "κατ", "καθ"),
    "μετα": ("μετα", "μετ", "μεθ"),
    "παρα": ("παρα", "παρ"),
    "περι": ("περι",),
    "προς": ("προς", "προσ"),
    "υπερ": ("υπερ",),
    "ανα": ("ανα", "αν"),
    "απο": ("απο", "απ", "αφ"),
    "δια": ("δια", "δι"),
    "εις": ("εις", "εισ", "ες", "εσ"),
    "επι": ("επι", "επ", "εφ"),
    "προ": ("προ",),
    "συν": ("συν", "συμ", "συγ", "συλ", "συρ", "συσ", "συζ", "συ", "ξυν", "ξυμ", "ξυγ"),
    "υπο": ("υπο", "υπ", "υφ"),
    "εκ": ("εκ", "εξ"),
    "εν": ("εν", "εμ", "εγ", "ελ", "ερ"),
}

# Listă plată (variantă, canonic) ordonată descrescător după lungime
PREVERBE_PLAT = sorted(
    [(var, canon) for canon, vars_ in PREVERBE.items() for var in vars_],
    key=lambda x: len(x[0]),
    reverse=True,
)

# =============================================================================
# TERMINAȚII DE REFERINȚĂ
# =============================================================================
RE_MMP_ACT = re.compile(r"(ειν|η|εις|ης|ει|εμεν|ειμεν|ετε|ειτε|εσαν|εισαν)$")
RE_MMP_MP = re.compile(r"(μην|σο|το|μεθα|σθε|ντο|ατο)$")
RE_PERF_ACT = re.compile(r"(α|ας|ε|εν|αμεν|ατε|ασι|ασιν)$")
RE_PERF_MP = re.compile(r"(μαι|σαι|ται|μεθα|σθε|νται|αται)$")
RE_VIIT_ACT_MED = re.compile(
    r"(ω|εις|ει|ομεν|ετε|ουσι|ουσιν|ομαι|η|εται|ομεθα|εσθε|ονται|ουμαι|ειται|ουμεθα|εισθε|ουνται)$"
)
RE_AOR1_END = re.compile(r"(α|ας|ε|εν|αμεν|ατε|αν|αμην|ω|ατο|αμεθα|ασθε|αντο)$")
RE_SECUNDARE_TEM = re.compile(r"(ον|ες|ε|εν|ομεν|ετε|ομην|ου|ετο|ομεθα|εσθε|οντο)$")
RE_PRIMARE_TEM = re.compile(r"(ω|εις|ει|ομεν|ετε|ουσι|ουσιν|ομαι|η|εται|ομεθα|εσθε|ονται)$")

# =============================================================================
# VERBE SUPLETIVE ȘI PUTERNIC NEREGULATE (pe forma simplă, fără preverb)
# Format: lema_simpla -> listă de tuple (regex_pe_forma_simpla, timp)
# Regula mai specifică (ex. MMP înainte de Perfect) trebuie pusă prima.
# =============================================================================
SUPLETIVE = {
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
        (r"^(επι(ον|ες|ε|ομεν|ετε)|πι(ον|ες|ε)|εποθ)", "Aorist"),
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
        (r"^(ειλ|ελ(ον|ες|ε|ομ|ου|ετο|ομεθα|εσθε|οντο)|ηρεθ)", "Aorist"),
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
        (r"^(εσχ(ον|ες|ε|ομεν|ετε|ομην|ου|ετο|εθ)|σχ(ον|ες|ε|ομην))", "Aorist"),
        (r"^εσχη(κ|μ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^εσχη(κ|μ|σ|τ)", "Perfect"),
        (r"^ειχ", "Imperfect"),
    ],
    "γιγνομαι": [
        (r"^γενησ", "Viitor"),
        (r"^(εγενομ|εγενου|εγενετ|εγενομεθ|εγενεσθ|εγενοντ|γενομ|εγενηθ)", "Aorist"),
        (r"^(γεγον|γεγενη).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(γεγον|γεγενη)", "Perfect"),
    ],
    "γινομαι": [
        (r"^γενησ", "Viitor"),
        (r"^(εγενομ|εγενου|εγενετ|εγενομεθ|εγενεσθ|εγενοντ|γενομ|εγενηθ)", "Aorist"),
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
        (r"^(ελαβ|λαβ|εληφθ|ελαμφθ)", "Aorist"),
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
        (r"^(ηυρ|ευρ)(ον|ες|ε|ομεν|ετε|ομην|ου|ετο|εθη)", "Aorist"),
        (r"^(ηυρηκ|ευρηκ|ευρημ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(ηυρηκ|ευρηκ|ηυρημ|ευρημ)", "Perfect"),
    ],
    "βαινω": [
        (r"^βησ(ομαι|ει|η|εται|ομεθα|εσθε|ονται|ω|εις|ει|ομεν|ετε|ουσι)", "Viitor"),
        (r"^(εβη(ν|ς||μεν|τε|σαν|σ)|βη(ν|ς|μεν|τε|σαν)|εβαθ)", "Aorist"),
        (r"^(βεβηκ|βεβα).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(βεβηκ|βεβα)", "Perfect"),
    ],
    "γιγνωσκω": [
        (r"^(γνωσ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)|γνωσθησ)", "Viitor"),
        (r"^(εγνω(ν|ς||μεν|τε|σαν|σθ)|γνω(ν|ς|μεν|τε|σαν))", "Aorist"),
        (r"^(εγνωκ|εγνωσμ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εγνωκ|εγνωσμ|εγνωστ)", "Perfect"),
    ],
    "γινωσκω": [
        (r"^(γνωσ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)|γνωσθησ)", "Viitor"),
        (r"^(εγνω(ν|ς||μεν|τε|σαν|σθ)|γνω(ν|ς|μεν|τε|σαν))", "Aorist"),
        (r"^(εγνωκ|εγνωσμ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εγνωκ|εγνωσμ|εγνωστ)", "Perfect"),
    ],
    "διδωμι": [
        (r"^(δωσ|δοθησ)", "Viitor"),
        (r"^(εδωκ|εδο(μεν|τε|σαν|μην|σο|ου|το|μεθα|σθε|ντο|θ))", "Aorist"),
        (r"^(δεδωκ|δεδο).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(δεδωκ|δεδο)", "Perfect"),
        (r"^εδιδ", "Imperfect"),
    ],
    "τιθημι": [
        (r"^(θησ|τεθησ)", "Viitor"),
        (r"^(εθηκ|εθε(μεν|τε|σαν|μην|σο|ου|το|μεθα|σθε|ντο)|ετεθ)", "Aorist"),
        (r"^(τεθεικ|τεθηκ|τεθειμ|τεθεμ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(τεθεικ|τεθηκ|τεθει|τεθεμ)", "Perfect"),
        (r"^ετιθ", "Imperfect"),
    ],
    "ιημι": [
        (r"^(ησ(ω|εις|ει|ομεν|ετε|ουσι|ομαι|εται)|εθησ)", "Viitor"),
        (r"^(ηκ(α|ας|ε|εν)|ει(μεν|τε|σαν|μην|σο|το|μεθα|σθε|ντο|θ))", "Aorist"),
        (r"^(εικ|ειμ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(εικ|ειμαι|εισαι|ειται)", "Perfect"),
        (r"^(ιει|ιην|ιης|ιη|ιεμεν|ιετε|ιεσαν|ιεμην)", "Imperfect"),
    ],
    "ιστημι": [
        (r"^εστηξ", "Viitor anterior"),
        (r"^(στησ|σταθησ)", "Viitor"),
        (r"^(εστησ|εστη(ν|ς||μεν|τε|σαν)|στη(ν|ς|μεν|τε|σαν)|εσταθ)", "Aorist"),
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
        (r"^(οιδ|οισθ|ισμεν|ιστε|ισασι)", "Perfect"),
    ],
    "αγω": [
        (r"^(αξ(ω|εις|ει|ομεν|ετε|ουσι|ομαι|εται)|αχθησ)", "Viitor"),
        (r"^(ηγαγ|αγαγ|ηξ(α|ας|ε|αμεν|ατε|αν|αμην)|ηχθ)", "Aorist"),
        (r"^(αγηγ|αγαγοχ|αγειοχ|αγηοχ|αγεωχ|ηχ).*(ειν|η|εις|ης|ει|εμεν|ειμεν|ετε|ειτε|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(αγηγ|αγαγοχ|αγειοχ|αγηοχ|αγεωχ|ηχ|ηγμ|ηξαι|ηκται)", "Perfect"),
        (r"^(ηγ(ον|ες|ε|ομεν|ετε|ομην|ου|ετο)|αγεσκ)", "Imperfect"),
    ],
    "ακουω": [
        (r"^(ακουσ(ομαι|ει|η|εται|ομεθα|εσθε|ονται)|ακουσθησ)", "Viitor"),
        (r"^(ηκουσ|ακουσ(α|ας|ε|αμεν|ατε|αν)|ηκουσθ)", "Aorist"),
        (r"^(ηκηκο|ακηκο).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^(ακηκο|ηκουσμ)", "Perfect"),
    ],
    "βαλλω": [
        (r"^(βληθησ|βαλ(ω|εις|ει|ομεν|ετε|ουσι|ουμ|ειτ|ουντ))$", "Viitor"),
        (r"^(εβαλ(ον|ες|ε|ομεν|ετε|ομην|ου|ετο|ομεθα|εσθε|οντο)|βαλ(ον|ες|ε)|εβληθ)", "Aorist"),
        (r"^(βεβληκ|βεβλημ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(βεβληκ|βεβλη)", "Perfect"),
    ],
    "καλεω": [
        (r"^(κληθησ|καλεσ(ω|εις|ει|ομεν|ετε|ουσι|ομαι))", "Viitor"),
        (r"^(εκαλεσ|εκληθ)", "Aorist"),
        (r"^(κεκληκ|κεκλημ).*(ειν|η|εις|ει|εσαν|μην|σο|το)$", "Mai-mult-ca-perfect"),
        (r"^(κεκληκ|κεκλη)", "Perfect"),
    ],
    "ολλυμι": [
        (r"^ολ(ω$|εις$|ει$|ουμ|ειτ|ουντ|εσ(ω|εις))", "Viitor"),
        (r"^(ωλεσ|ωλομ|ωλου|ωλετ|ωλομεθ|ωλεσθ|ωλοντ)", "Aorist"),
        (r"^(ολωλ|ωλωλ).*(ειν|η|εις|ει|εσαν)$", "Mai-mult-ca-perfect"),
        (r"^ολωλ", "Perfect"),
    ],
    "πειθω": [
        (r"^(πεισ(ω|εις|ει|ομεν|ετε|ουσι|ομαι|εται)|πεισθησ)", "Viitor"),
        (r"^(επεισ|επιθ|πιθ|επεισθ)", "Aorist"),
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
        (r"^(εσπ|σπ)(ομην|ου|ετο|ομεθα|εσθε|οντο)", "Aorist"),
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
        (r"^(ηλασ|ελασ(α|ας|ε)|ηλαθ)", "Aorist"),
        (r"^(εληλακ|εληλαμ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εληλακ|εληλα)", "Perfect"),
    ],
    "εγειρω": [
        (r"^(εγερω|εγερθησ)", "Viitor"),
        (r"^(ηγειρ|ηγρομ|ηγρετ|ηγερθ)", "Aorist"),
        (r"^(εγρηγορ|εγηγερ).*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^(εγρηγορ|εγηγερ)", "Perfect"),
    ],
    "ομνυμι": [
        (r"^(ομουμ|ομει|ομουντ|ομοθησ)", "Viitor"),
        (r"^(ωμοσ|ωμοθ)", "Aorist"),
        (r"^ομωμο.*(ειν|η|εις|ει|εσαν|μην|το)$", "Mai-mult-ca-perfect"),
        (r"^ομωμο", "Perfect"),
    ],
    "χαιρω": [
        (r"^χαιρησ", "Viitor"),
        (r"^εχαρη(ν|ς||μεν|τε|σαν)$", "Aorist"),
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

# =============================================================================
# UTILITARE FONETICE & MORFOLOGICE
# =============================================================================
CONSOANE = set("βγδζθκλμνξπρστφχψ")
VOCALE = set("αεηιουω")
DISIMILARE_ASPIRATE = {("τ", "θ"), ("π", "φ"), ("κ", "χ")}


def curata_greaca(text: str) -> str:
    """Elimină parantezele dialectale, accentele, spiritele și cantitatea."""
    text = re.sub(r"\s*\([^)]*\)", "", text).strip().lower()
    descompus = unicodedata.normalize("NFD", text)
    fara_semne = "".join(c for c in descompus if unicodedata.category(c) != "Mn")
    fara_semne = fara_semne.replace("ς", "σ")
    return re.sub(r"[^α-ω]", "", fara_semne)


def are_circumflex_pe_final(forma_bruta: str) -> bool:
    """Detectează circumflex (perispomeni, U+0342) pe terminația cuvântului (ex. μενῶ, βαλῶ, κομιῶ)."""
    text = re.sub(r"\s*\([^)]*\)", "", forma_bruta).strip().lower()
    if not text:
        return False
    final = unicodedata.normalize("NFD", text[-5:])
    return "\u0342" in final


def este_verb_contract(lema_bruta: str, lema_simpla: str) -> bool:
    """Verifică dacă lema este un verb contract (-άω, -έω, -όω sau contractat cu circumflex)."""
    if re.search(r"[αεο](ω|ομαι)$", lema_simpla):
        return True
    return are_circumflex_pe_final(lema_bruta)


def extrage_tema_prezent(lema_simpla: str) -> str:
    for term in ("ομαι", "αμαι", "εμαι", "υμαι", "ωμαι", "ω", "μι"):
        if lema_simpla.endswith(term) and len(lema_simpla) > len(term):
            return lema_simpla[: -len(term)]
    return lema_simpla


def descompune_preverbe(lema_norm: str, forma_norm: str) -> tuple[str, str, bool]:
    """
    Scoate preverbele comune dintre lemă și formă (inclusiv compuse duble/triple,
    eliziuni, asimilări și contracția προ + ε -> πρου).
    Întoarce: (lema_simpla, forma_simpla, are_augment_din_prou).
    """
    l_cur, f_cur = lema_norm, forma_norm
    augment_prou = False

    for _ in range(3):
        gasit = False
        for var_l, canon in PREVERBE_PLAT:
            if not l_cur.startswith(var_l):
                continue
            rest_l = l_cur[len(var_l):]
            if len(rest_l) < 3:
                continue

            # Cazul special προ + augment ε -> πρου (ex. προβαίνω -> προὔβην / προὔβαινον)
            if canon == "προ" and f_cur.startswith("πρου") and len(f_cur) >= 6:
                l_cur = rest_l
                f_cur = "ε" + f_cur[4:]
                augment_prou = True
                gasit = True
                break

            # Căutăm orice variantă a aceluiași preverb canonic la începutul formei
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

    return l_cur, f_cur, augment_prou


def are_reduplicare_consoana(f: str) -> bool:
    """Detectează reduplicare consonantică Ce- (cu sau fără augment ε- în față) și disimilare."""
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
    """Detectează reduplicare atică: VC1 + (η|ω|ει) + C1 (ex. ἀγήγοχα, ἀκήκοα, ἐλήλυθα, ὄλωλα)."""
    return bool(
        re.match(r"^[αεηοω]([βγδζθκλμνπρστφχ])(?:η|ω|ει|ᾱ)\1", f)
        or re.match(r"^εγρηγορ", f)
    )


def are_augment_vizibil(f: str, lema_simpla: str) -> bool:
    """Verifică dacă forma prezintă un augment silabic sau temporal față de lema simplă."""
    if not f or not lema_simpla:
        return False
    # Augment silabic ε- înainte de consoană
    if f.startswith("ε") and lema_simpla[0] in CONSOANE:
        return True
    # Augment η- la βούλομαι, δύναμαι, μέλλω
    if f.startswith("η") and lema_simpla.startswith(("βουλ", "δυνα", "μελλ")):
        return True
    # Augment temporal
    if f.startswith("η") and lema_simpla[0] in ("α", "ε"):
        return True
    if f.startswith("ω") and lema_simpla[0] == "ο":
        return True
    if f.startswith("ει") and lema_simpla[0] == "ε":
        return True
    if f.startswith("ηυ") and lema_simpla.startswith(("αυ", "ευ")):
        return True
    # Augment silabic înainte de vocală (ἑώρων, ἔαξα)
    if f.startswith(("εω", "εα", "εου")) and lema_simpla[0] in VOCALE:
        return True
    return False


def variante_fara_augment(tema: str, lema_simpla: str) -> set[str]:
    """Generează toate temele plauzibile după îndepărtarea tuturor tipurilor de augment."""
    variante = {tema}
    if not tema or not lema_simpla:
        return variante

    # 1. Augment silabic (ε- și dublare ερρ- -> ρ-)
    if tema.startswith("ερρ") and lema_simpla.startswith("ρ"):
        variante.add("ρ" + tema[3:])
    if tema.startswith("ε") and len(tema) > 2:
        variante.add(tema[1:])

    # 2. Augment η- la βούλομαι, δύναμαι, μέλλω
    if tema.startswith("η") and lema_simpla.startswith(("βουλ", "δυνα", "μελλ")):
        variante.add(tema[1:])

    # 3. Augment temporal (α/ε -> η, αι/ει -> η, ο/οι -> ω, ε -> ει, αυ/ευ -> ηυ)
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

    # 4. Augment silabic pe vocală (εω -> ο/ω, εα -> α)
    if tema.startswith("εω") and lema_simpla[0] in ("ο", "ω"):
        variante.add(lema_simpla[0] + tema[2:])
    if tema.startswith("εα") and lema_simpla[0] == "α":
        variante.add("α" + tema[2:])

    return variante


def este_imperfect_contract(f: str, tema_prez: str, lema_simpla: str) -> bool:
    """Verifică imperfectul verbelor contracte (-αω, -εω, -οω), activ și mediopasiv."""
    if not tema_prez or tema_prez[-1] not in ("α", "ε", "ο"):
        return False
    rad = tema_prez[:-1]
    voc = tema_prez[-1]
    if not rad:
        return False

    if voc == "ε":
        endings = r"(ουν|εις|ει|ουμεν|ειτε|ουμην|ου|ειτο|ουμεθα|εισθε|ουντο)"
    elif voc == "α":
        endings = r"(ων|ας|α|ωμεν|ατε|ωμην|ω|ατο|ωμεθα|ασθε|ωντο)"
    else:  # voc == "ο"
        endings = r"(ουν|ους|ου|ουμεν|ουτε|ουμην|ουτο|ουμεθα|ουσθε|ουντο)"

    m = re.match(rf"^(.+?){endings}$", f)
    if not m:
        return False
    return rad in variante_fara_augment(m.group(1), lema_simpla)


# =============================================================================
# MOTORUL PRINCIPAL DE CLASIFICARE
# =============================================================================
def ghiceste_timp_greaca(
    forma_bruta: str,
    lema_bruta: str,
    diateza: str = "",
    pers: str = "",
) -> str:
    f_total = curata_greaca(forma_bruta)
    l_total = curata_greaca(lema_bruta)
    if not f_total or not l_total:
        return "Nespecificat"

    # 0. Descompunem preverbele comune (ex. ἐκφέρω + ἐξήνεγκον -> φερω + ηνεγκον)
    lema_s, f, _ = descompune_preverbe(l_total, f_total)
    tema_prez = extrage_tema_prezent(lema_s)
    contract = este_verb_contract(lema_bruta, lema_s)
    lema_deja_redup = are_reduplicare_consoana(lema_s) or are_reduplicare_atica(lema_s)
    forma_redup = (not lema_deja_redup) and (
        are_reduplicare_consoana(f) or are_reduplicare_atica(f)
    )
    are_aug = are_augment_vizibil(f, lema_s)

    # 1. Verificare prioritară: dicționarul de verbe supletive & neregulate
    if lema_s in SUPLETIVE:
        for pattern, timp in SUPLETIVE[lema_s]:
            if re.search(pattern, f):
                return timp

    # 2. Viitor lichid/nazal/atic cu circumflex pe terminație (ex. μενῶ vs. μένω, βαλῶ, κομιῶ)
    if (not contract) and (not are_aug) and are_circumflex_pe_final(forma_bruta):
        if re.search(r"(ω|εις|ει|ουμεν|ειτε|ουσι|ουσιν|ουμαι|ειται|ουμεθα|εισθε|ουνται)$", f):
            if not forma_redup:
                return "Viitor"

    # 3. Formă identică cu lema (fără circumflex de viitor lichid) -> Prezent
    if f == lema_s:
        return "Prezent"

    # 4. Viitor anterior (reduplicare + marcă sigmatică de viitor: λελύσομαι, τεθνήξω, γεγράψομαι)
    if forma_redup and not are_aug:
        if re.search(r"[σξψ]" + RE_VIIT_ACT_MED.pattern, f):
            return "Viitor anterior"

    # 5. Mai-mult-ca-perfect activ (-κειν/-χειν/-φειν, -κη/-χη/-φη sau reduplicare + -ειν/-η/-εσαν)
    if re.search(r"[κχφ]" + RE_MMP_ACT.pattern, f):
        return "Mai-mult-ca-perfect"
    if forma_redup and RE_MMP_ACT.search(f):
        return "Mai-mult-ca-perfect"

    # 6. Mai-mult-ca-perfect mediopasiv (reduplicare + terminații secundare atematice: ἐλελύμην, ἐγεγράμμην)
    if forma_redup and RE_MMP_MP.search(f):
        return "Mai-mult-ca-perfect"

    # 7. Perfect activ I (-κα/-χα/-φα) și Perfect activ II (reduplicare + -α/-ας/-ε)
    if re.search(r"[κχφ]" + RE_PERF_ACT.pattern, f):
        return "Perfect"
    if forma_redup and RE_PERF_ACT.search(f):
        return "Perfect"

    # 8. Perfect mediopasiv (reduplicare + -μαι/-σαι/-ται cu asimilări labiale/velare/dentale)
    if forma_redup and RE_PERF_MP.search(f):
        return "Perfect"

    # 9. Viitor pasiv (-θήσομαι, -ήσομαι)
    if re.search(r"(θησ|ησ)(ομαι|ει|η|εται|ομεθα|εσθε|ονται)$", f) and not are_aug:
        return "Viitor"

    # 10. Aorist pasiv I (-θην/-φθην/-χθην/-σθην) și Aorist pasiv II (-ην pe temă schimbată/augmentată)
    if re.search(r"θη(ν|ς||μεν|τε|σαν)$", f) and len(f) > 3:
        return "Aorist"
    if re.search(r"η(ν|ς||μεν|τε|σαν)$", f) and are_aug and not contract and not lema_s.endswith("μι"):
        return "Aorist"

    # 11. Forme iterative în -σκον (imperfect iterativ vs. aorist iterativ)
    if not tema_prez.endswith("σκ"):
        if re.search(r"[σξψ]ασκ(ον|ες|ε|εν|ομεν|ετε|ομην|ετο)$", f):
            return "Aorist"
        m_iter = re.match(r"^(.+?)[αεο]?σκ(ον|ες|ε|εν|ομεν|ετε|ομην|ου|ετο|ομεθα|εσθε|οντο)$", f)
        if m_iter:
            if tema_prez in variante_fara_augment(m_iter.group(1), lema_s):
                return "Imperfect"
            return "Aorist"

    # 12. Aorist I sigmatic activ/mediu (-σα/-ξα/-ψα; atenție la -σω cu augment = aor. med. 2 sg.)
    m_aor1 = re.search(r"([σξψ])" + RE_AOR1_END.pattern, f)
    if m_aor1:
        if f.endswith(("σω", "ξω", "ψω")):
            if are_aug or (diateza in ("Mediu", "Mediopasiv") and pers == "Pers. II"):
                return "Aorist"
        else:
            return "Aorist"

    # 13. Aorist I lichid/nazal (temă în λ/ρ/μ/ν + -α/-ας/-ε/-αμην, ex. ἔμεινα, ἔστειλα, ἤγγειλα, ἔφηνα)
    if re.search(r"[λρμν](α|ας|ε|εν|αμεν|ατε|αν|αμην|ατο|αμεθα|ασθε|αντο)$", f):
        if are_aug or not forma_redup:
            return "Aorist"

    # 14. Viitor activ/mediu sigmatic (-σω/-ξω/-ψω, -σομαι, -σουμαι)
    m_viit = re.search(r"([σξψ])" + RE_VIIT_ACT_MED.pattern, f)
    if m_viit and not are_aug:
        cons = m_viit.group(1)
        if not tema_prez.endswith(cons):
            return "Viitor"

    # 15. Imperfect pentru verbe contracte (-άω, -έω, -όω)
    if contract and este_imperfect_contract(f, tema_prez, lema_s):
        return "Imperfect"

    # 16. Timpuri trecute tematice (-ον/-ες/-ε/-ομην/-ετο):
    #     dacă tema fără augment == tema de prezent -> Imperfect; altfel -> Aorist II
    m_sec = re.match(r"^(.+?)" + RE_SECUNDARE_TEM.pattern, f)
    if m_sec:
        tema_f = m_sec.group(1)
        variante_t = variante_fara_augment(tema_f, lema_s)
        if tema_prez in variante_t:
            return "Imperfect"
        return "Aorist"

    # 17. Alte forme de prezent pe tema prezentului (fără augment)
    if not are_aug and tema_prez and f.startswith(tema_prez):
        rest = f[len(tema_prez):]
        if RE_PRIMARE_TEM.fullmatch(rest):
            return "Prezent"
    if contract and not are_aug:
        rad = tema_prez[:-1] if tema_prez and tema_prez[-1] in "αεο" else tema_prez
        if rad and f.startswith(rad) and re.search(r"(ω|ας|α|εις|ει|ους|ου|ωμεν|ουμεν|ατε|ειτε|ουτε|ωσι|ουσι|ωμαι|ουμαι|αται|ειται|ουται)$", f):
            return "Prezent"

    return "Nespecificat"


# =============================================================================
# PROCESAREA FIȘIERELOR JSON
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
    """Mută formele din 'Nespecificat' în timpurile deduse. Returnează (mutate, ramase)."""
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
                        timp_nou = ghiceste_timp_greaca(forma, lema, diateza=diateza, pers=pers)
                        if timp_nou != "Nespecificat":
                            mutate += 1
                            text_final = f"{forma} (~)" if MARCHEAZA_DEDUSE else forma
                        else:
                            ramase += 1
                            text_final = forma
                        adauga_in_celula(timpuri, timp_nou, diateza, numar, pers, text_final)

        moduri[mod] = sorteaza_timpuri(timpuri)

    return mutate, ramase


def proceseaza_toate_fisierele():
    if not FOLDER_TABELE.exists():
        print(f"Nu am găsit folderul: {FOLDER_TABELE}")
        return

    if FOLDER_IESIRE.exists():
        shutil.rmtree(FOLDER_IESIRE)
    FOLDER_IESIRE.mkdir(parents=True, exist_ok=True)

    total_mutate = 0
    total_ramase = 0

    for fisier in sorted(FOLDER_TABELE.glob("*.json")):
        date = json.loads(fisier.read_text(encoding="utf-8"))
        for lema, pos_dict in date.items():
            for cheie_pos, bloc in pos_dict.items():
                if cheie_pos.startswith("verb"):
                    m, r = repara_verb(lema, bloc)
                    total_mutate += m
                    total_ramase += r

        elemente = sorted(date.items())
        with open(FOLDER_IESIRE / fisier.name, "w", encoding="utf-8") as out:
            out.write("{\n")
            for i, (k, v) in enumerate(elemente):
                virgula = "," if i < len(elemente) - 1 else ""
                out.write(
                    f"  {json.dumps(k, ensure_ascii=False)}: "
                    f"{json.dumps(v, ensure_ascii=False, separators=(',', ':'))}{virgula}\n"
                )
            out.write("}\n")

    procent = (total_mutate / (total_mutate + total_ramase) * 100) if (total_mutate + total_ramase) else 100.0
    print(
        f"\nGata! Reclasificate: {total_mutate:,} | Rămase Nespecificat: {total_ramase:,} "
        f"({procent:.1f}% rezolvate) -> {FOLDER_IESIRE}"
    )


# =============================================================================
# TEST RAPID PE TOATE CATEGORIILE DE VERBE
# =============================================================================
def ruleaza_teste():
    cazuri = {
        "ἄγω": [
            "ᾰ̓́γω", "ἦγον", "ᾰ̓́γεσκον", "ᾰ̓́ξω", "ἤγᾰγον", "ἦξᾰ", "ᾰ̓́γᾰγον",
            "ἦχᾰ", "ᾰ̓γήγοχᾰ", "ᾰ̓γᾱ́γοχᾰ", "ᾰ̓γείοχᾰ", "ᾰ̓γήοχᾰ", "ᾰ̓γέωχᾰ",
            "ᾰ̓γηόχειν", "ᾰ̓γηόχη",
        ],
        "ἀκαχίζω": ["ἀκᾰχίζω", "ἀκαχήσω", "ἀκάχησᾰ", "ἤκᾰχον"],
        "ἐκφέρω": ["ἐκφέρω", "ἐξέφερον", "ἐξοίσω", "ἐξήνεγκον", "ἐξενήνοχα", "ἐξενηνόχειν"],
        "συμβάλλω": ["συμβάλλω", "συνέβαλλον", "συμβαλῶ", "συνέβαλον", "συμβέβληκα"],
        "προβαίνω": ["προβαίνω", "προὔβαινον", "προβήσομαι", "προὔβην", "προβέβηκα"],
        "μένω": ["μένω", "ἔμενον", "μενῶ", "ἔμεινα", "μεμένηκα"],
        "ποιέω": ["ποιῶ", "ἐποίουν", "ποιήσω", "ἐποίησα", "πεποίηκα", "πεποίημαι", "ἐπεποιήκειν", "ἐπεποιήμην", "ἐποιήθην"],
        "γράφω": ["γράφω", "ἔγραφον", "γράψω", "ἔγραψα", "γέγραφα", "γέγραμμαι", "ἐγεγράφειν", "ἐγεγράμμην", "ἐγράφην", "γεγράψομαι"],
    }

    for lema, forme in cazuri.items():
        print(f"\n=== {lema} ===")
        grupat = defaultdict(list)
        for f in forme:
            grupat[ghiceste_timp_greaca(f, lema)].append(f)
        for timp in ORDINE_TIMPURI:
            if timp in grupat:
                print(f"  {timp:<20}: {', '.join(grupat[timp])}")


if __name__ == "__main__":
    ruleaza_teste()
    if PROCESEAZA_FISIERE:
        proceseaza_toate_fisierele()