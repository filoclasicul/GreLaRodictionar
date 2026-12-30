# GrecLaRo

Aplicație statică pentru căutarea în dicționar, texte clasice și paradigme.

## Structura aplicației

- `index.html`: interfața aplicației.
- `robots.txt` și `sitemap.xml`: indicații pentru crawlere și adresa canonică a paginii publice.
- `css/`: stiluri și teme.
- `js/`: căutare, corpus, paradigme și citire vocală.
- `litere/`: dicționarele active, separate de celelalte date.
- `data/paradigma/`: indexurile și tabelele de paradigme active.
- `texte/`: textele și manifestul corpusului, organizate în dosarul lor.
- `functions/`: handlerul Pages reutilizat de Worker.
- `scripts/`: build și generarea manifestului textelor.
- `tools/`: utilitare locale pentru descărcări și regenerări.

## Cloudflare Workers

- Build: `npm run build`
- Director generat: `public/`
- Deploy: `npm run deploy`
- `worker.js` servește activele și ruta `POST /api/feedback`.

Aplicația are o singură pagină HTML; secțiunile folosesc fragmente URL și nu
sunt pagini indexabile separat. Dacă se adaugă pagini HTML publice, include
adresele lor canonice în `sitemap.xml`.

## Dezvoltare

```bash
npm ci
npm run build
npm run check
```

## Regenerare date

```bash
npm run texts:manifest
npm run texts:download:plan
npm run paradigms:generate
```

Descărcarea reală a textelor se pornește explicit cu:

```bash
python3 tools/descarca_texte_lipsa.py
```

Scriptul nu suprascrie textele existente și regenerează manifestul la final.

## Traducerea dicționarului latin

Scriptul `traduce_ls_adaptiv.py` traduce definițiile Lewis & Short cu Gemini și
le publică în dicționarele folosite de aplicație (`litere/lat/`).
Înainte de trimitere, extrage textul definițiilor și elimină citările,
bibliografia, autorii, formele grecești și codurile gramaticale marcate în XML.
Păstrează explicațiile englezești asociate citatelor pentru a le traduce în
română. În modul direct, textul englezesc este trimis pe fragmente numerotate,
fără marcajele sau textele citărilor excluse; la reasamblare, conținutul
original este pus exact în pozițiile sale. Formele lemei sunt salvate separat
ca variante de căutare; marcajele XML de pagină fără text sunt ignorate.
Exemplele latine inline care nu sunt marcate separat se păstrează pentru a nu
pierde sens din definiții.

1. Pune `lat.ls.perseus-eng1.xml` lângă `traduce_ls_adaptiv.py`. Acesta este
   singurul fișier-sursă folosit momentan.
2. Instalează biblioteca:

   ```bash
   python3 -m pip install google-genai
   ```

   La rulare, scriptul cere cheia Gemini API din Google AI Studio fără să o
   afișeze. Pentru rulări automate, setează `GEMINI_API_KEY` temporar în mediul
   procesului; nu o salva în fișierul Python sau în Git.

3. Pentru traducerea completă, rulează `python3 traduce_ls_adaptiv.py` (în
   PowerShell: `py .\traduce_ls_adaptiv.py`). Modul implicit este `direct`;
   cererile mici se trimit pe rând, iar fiecare răspuns acceptat este notat
   imediat în jurnalul local `progres_loturi.jsonl`, pentru reluare după
   întreruperi. Nu se trimite tot dicționarul într-o singură cerere. Dacă un
   lot eșuează de 4 ori din cauza altor erori, scriptul se oprește, păstrează
   progresul valid și poate fi reluat fără să marcheze lotul eșuat ca tradus.
   La erori API HTTP
   402, 403 sau 429 (inclusiv limite de rată), se oprește imediat fără
   reîncercări. Terminalul afișează lotul și lemele procesate. După fiecare
   răspuns acceptat, definițiile complete se scriu imediat în
   `litere/lat/<literă>.json` și în `latina_ro_live.jsonl`; lemele lungi
   sunt publicate doar după asamblarea tuturor bucăților, niciodată ca definiții
   parțiale.

   Scriptul nu poate verifica soldul sau dacă o cerere va fi taxată înainte de
   trimitere. Dacă proiectul Google Cloud are billing activat, Google poate
   accepta cereri contra cost fără să trimită o eroare de cotă; pentru a
   preveni taxarea, folosește un proiect fără billing activat. La prima eroare
   explicită de cotă/billing, scriptul salvează progresul și se oprește.
4. Dacă vrei doar să verifici cheia și modelul, schimbă `MOD_RULARE` în
   `conectare`; acesta trimite o singură cerere și nu traduce dicționarul.
5. Pentru o resetare intenționată de la A1, oprește mai întâi orice rulare
   activă și pornește `python3 traduce_ls_adaptiv.py --restart-from-a1`.
   Aceasta șterge fișierele de progres/live și reface traducerea; dicționarele
   aplicației sunt actualizate pe măsură ce sunt acceptate definițiile complete.
   Arhiva `litere/litere vechi/` nu este atinsă.

Progresul pe bucăți și rezultatul intermediar sunt salvate în
`date_brute/lucru_latina/`, ca să poată continua după întreruperi.
`latina_ro.json` se actualizează pe măsură ce se termină literele, iar
`catalog.json` se actualizează la fiecare publicare. Definițiile aplicației
deja existente nu sunt suprascrise în rulările normale. Fișierul XML sursă și
progresul sunt excluse din Git.

## Feedback prin email

Formularul trimite mesajele la `greclaro2026@gmail.com` prin Resend. Pentru
activare:

1. Creează un cont Resend și verifică un domeniu sau subdomeniu propriu,
   adăugând în DNS înregistrările cerute de Resend.
2. Creează o cheie API Resend cu permisiune de trimitere.
3. În Cloudflare, la Workerul care deservește `greclaro.com` (în prezent
   `dictionargrecolatin`), adaugă următoarele secrete și publică modificările:
   - `RESEND_API_KEY`: cheia API Resend.
   - `RESEND_FROM_EMAIL`: expeditor de pe domeniul verificat, în prezent
     `GrecLaRo <mesaje@outbound.greclaro.com>`.
4. Trimite un mesaj de test din formular și verifică inboxul și folderul spam.

Adresa destinatarului nu trebuie folosită ca expeditor decât dacă aparține unui
domeniu verificat în Resend. Nu păstra cheia API în repository și nu o trimite
prin formular sau chat. Pagina Contact oferă și o legătură directă către
adresa de email, care folosește aplicația de email a vizitatorului.
Endpointul `/api/feedback` include validare, limită de dimensiune și honeypot
anti-spam.

Configurația `wrangler.toml` din acest repository folosește numele
`grelarodictionar`, diferit de Workerul de producție. Verifică ținta înainte
de orice deploy și configurează separat secretele pentru fiecare Worker.

Proiectul Cloudflare Pages `dictionar-greco-latin` este conectat la repository-ul
`filoclasicul/dictionar-greco-latin`. Middleware-ul din `functions/_middleware.js`
redirecționează adresa de producție `dictionar-greco-latin.pages.dev` către
`https://greclaro.com`, păstrând calea și parametrii. Pentru activare, modificarea
trebuie publicată în repository-ul conectat la Pages; previzualizările rămân
independente.

## Text-to-Speech

Citirea vocală folosește Web Speech API. Controalele permit pornire, pauză, oprire și viteză 0.5x–2.0x. Disponibilitatea și pronunția depind de vocea sistemului/browserului; Firefox poate avea suport parțial.