# GrecLaRo

Aplicație statică pentru căutarea în dicționar, texte clasice și paradigme.

## Structura aplicației

- `index.html`: interfața aplicației.
- `css/`: stiluri și teme.
- `js/`: căutare, corpus, paradigme și citire vocală.
- `data/litere/`: dicționarele active.
- `data/paradigma/`: indexurile și tabelele de paradigme active.
- `data/texte/`: textele și manifestul corpusului.
- `functions/`: handlerul Pages reutilizat de Worker.
- `scripts/`: build și generarea manifestului textelor.
- `tools/`: utilitare locale pentru descărcări și regenerări.

## Cloudflare Workers

- Build: `npm run build`
- Director generat: `public/`
- Deploy: `npm run deploy`
- `worker.js` servește activele și ruta `POST /api/feedback`.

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

## Feedback prin email

Configurează în Cloudflare Worker:

- `RESEND_API_KEY`: secret Resend
- `RESEND_FROM_EMAIL`: expeditor verificat, exemplu `GrecLaRo <mesaje@domeniul.ro>`

Nu păstra cheia API în repository. Endpointul `/api/feedback` include validare, limită de dimensiune și honeypot anti-spam.

## Text-to-Speech

Citirea vocală folosește Web Speech API. Controalele permit pornire, pauză, oprire și viteză 0.5x–2.0x. Disponibilitatea și pronunția depind de vocea sistemului/browserului; Firefox poate avea suport parțial.