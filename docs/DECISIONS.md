# Decisions

## Where the build differs from the brief

| Brief | Built | Why |
| --- | --- | --- |
| Pin Python 3.12 on Render | Pinned in a Dockerfile | Render's Python runtime has no Tesseract, so scans could not be read |
| A queue such as Procrastinate | About 150 lines of our own | A worker that listens or polls keeps Neon awake. Ours sleeps fully, runs each job in its own process, and is easy to follow |
| Only permissive licences | One exception: psycopg, LGPL 3.0 | Django's PostgreSQL support works only with psycopg, and both of its versions are LGPL. See below |
| Do not send the title | Not sent, but a name inside the story stays | Frankenstein is also a character. Removing his name would break the passages |
| pypdf among the PDF tools | Used only in tests | pypdfium2 covers opening, text, outline and rendering |
| Highlights everywhere | Not on original pages | They are drawn from the PDF. Text there can be selected and copied |
| Voyage for search | Optional. Word search takes over without it | Ask then needs only one paid key |

Other choices:

- **Answers are not streamed.** The checker must see the whole draft first.
- **Figures and covers go through the API**, not signed links, so they stay private, sit on the one origin and can be kept offline. Uploads and original PDFs go directly to storage.
- **Tables stay as pictures** in the text view, with their words kept for search. Rebuilding tables wrongly would lose content quietly.
- **Very long chapters are cut at 14,000 words** so that page layout stays quick on a tablet.
- **Reading speed ignores** pages under 3 seconds, over 5 minutes, or outside 60 to 900 words a minute, and appears after 2,500 words.

## Licences

Read from the installed packages on 28 December 2026.

Backend: Django, Django REST Framework, drf-spectacular, dj-database-url, lxml, pypdf, httpx (BSD). django-allauth, gunicorn, pdfplumber, pdfminer.six, pgvector, nh3, sentry-sdk (MIT). boto3, pytesseract, anthropic (Apache 2.0). pypdfium2 (BSD or Apache, and PDFium's own permissive notices). Pillow (MIT-CMU). defusedxml (PSF). Tesseract (Apache 2.0).

Not strictly permissive:
- **psycopg and psycopg-binary, LGPL 3.0.** Used unmodified as a library on a server. LGPL is generally understood not to require opening your own code in that case. This is not legal advice, so ask a lawyer before selling the product or shipping the backend to others.
- **certifi, MPL 2.0.** Applies only to changes to its own files.

Frontend: React, React Router, TanStack Query, Zustand, Workbox (MIT). idb (ISC). pdf.js (Apache 2.0). Vite, Tailwind, TypeScript, Vitest and Playwright are build tools (MIT or Apache 2.0).

Content: Literata, Source Serif 4, Newsreader, Atkinson Hyperlegible, OpenDyslexic and Inter (SIL Open Font License). WordNet 3.1 (WordNet licence, permissive, with its notice at `/dict/LICENSE.txt`). Test novels: public domain, from Standard Ebooks (CC0).

PyMuPDF and EbookLib are not used.

## What outside companies receive

Nothing is sent until a reader turns on Ask.

| | Anthropic | Voyage (MongoDB) |
| --- | --- | --- |
| Receives | Passages up to the boundary, questions, earlier turns, selected text to translate | The text of the book in chunks, and questions |
| Not sent | Title, author, email, anything past the boundary | Title, author, email |
| Training | Not used for training by default on the commercial API | MongoDB says it can collect data sent to the API to improve Voyage models, and that organisations manage this setting. **Turn it off** |
| Where to change it | platform.claude.com, Settings, Privacy | Atlas, Organization Settings, model training data |
| Kept for | Up to 30 days by default. Zero retention can be arranged | Not stated on the page checked. Read their current terms |

Note that Voyage receives the whole book, including parts past the boundary, because each book is embedded once. Those vectors are never searched past the boundary.

Sources: privacy.claude.com articles 7996866 and 7996868, mongodb.com/docs/voyageai/management/model-training-data.

Sentry, when configured, receives errors without personal data or local variables.
