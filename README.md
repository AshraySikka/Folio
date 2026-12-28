# Folio

A private reading app for adults. PDFs and EPUBs become full screen, well set pages on an iPad, with highlights, notes, a dictionary, offline reading, and questions answered only from what you have read.

- `backend/` Django API, file conversion and the spoiler guard
- `frontend/` React app, installable on the Home Screen
- `docs/SETUP.md` putting it online, step by step
- `docs/ARCHITECTURE.md` how it works
- `docs/DECISIONS.md` choices, licences, provider data settings
- `STATUS.md` what is done, tested and not tested

## Run it on your computer

You need Python 3.12, Node 22 or newer, and a PostgreSQL database with pgvector. The simplest database is a free Neon project: create one and copy its connection string. Tesseract is only needed for scanned PDFs (Mac: `brew install tesseract`. Windows: the installer linked from the Tesseract site. Ubuntu: `sudo apt install tesseract-ocr`).

Backend, in one terminal:

```
cd backend
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.lock
cp .env.example .env               # Windows: copy .env.example .env
```

Open `backend/.env`. Set `ALLOWED_EMAILS` to your address and `DATABASE_URL` to your connection string. Then:

```
python manage.py migrate
python manage.py runserver
```

Frontend, in a second terminal:

```
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173, choose Create an account, and use the address you allowed. Files are kept in `backend/.localstorage` until you set up a bucket.

## Tests

```
cd backend && pip install -r requirements-dev.txt && pytest      # Java is needed for EPUBCheck
cd frontend && npm test
cd frontend && npx playwright install chromium webkit && npm run e2e
```

The browser tests start both servers themselves and need an empty database called `folio_e2e` (or set `E2E_DATABASE_URL`).

The spoiler questions run against the real models with `python manage.py eval_spoilers`. This costs roughly one to two US dollars.

## Change the name

Set `APP_NAME` in the backend and `VITE_APP_NAME` in the frontend.
