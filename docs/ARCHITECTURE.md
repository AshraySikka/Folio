# How Folio works

```
iPad  ->  Vercel  ->  /api, /accounts  ->  Render: API + job supervisor  ->  Neon Postgres
  |                                                   |-> job process  ->  Neon Object Storage
  |-> signed upload and PDF download -------------------------------------------^
```

## Accounts

django-allauth in headless mode behind one origin. `CanonicalHostMiddleware` rewrites the host to `PUBLIC_ORIGIN`, so cookies, CSRF and the Google callback always use the address the reader sees. Every view reaches a book through `apps/library/access.py`, which filters by owner. Tests walk the URL map, so a new route without that check fails them.

## Files to books

1. The browser asks for a signed link and uploads straight to storage. The size is part of the signature.
2. A row is added to `ingest_job`. The supervisor thread wakes, claims it with `SKIP LOCKED`, and starts a separate process. Memory is returned when it ends, and a crash cannot take the API down.
3. The job holds a lease that it renews. If the host stops, the lease runs out and the job is claimed again. Each finished PDF page is saved, so it continues from there.
4. An idle supervisor sleeps with no polling, and `/healthz` does not touch the database, so Neon and Render can both sleep.

PDF: `pdf_pages.py` turns a page into positioned lines, figures and tables, with OCR when there are no words. `pdf_assemble.py` works on all pages together: repeated headers, columns, paragraphs, hyphens, notes, headings, chapters and a confidence score. EPUB: `epub.py` checks for DRM and unsafe archives, parses with entities off, cleans with `nh3`, and keeps only text and marks. HTML from a book never reaches the browser.

Both produce the same `Document`. `store.py` saves it in one transaction.

## The text

A book is a list of blocks. A block has a stable id made from its words, an ordinal across the book, a type, plain text, and marks with offsets. Chapters are ranges of ordinals, so merging and splitting never touches text. When a book is converted again, highlights, bookmarks and positions are found by their words (`annotations/anchors.py`). A highlight that cannot be found stays in the list, marked as detached.

## The page

One chapter at a time is laid out with CSS columns, and pages are a sideways shift of that one element. `PageMap` measures which block and character start and end each page. The DOM text of a block always equals its stored text, so offsets agree everywhere. A place is a block id and an offset, never a page number.

## Offline

Every change goes into a queue in IndexedDB and is sent to `POST /api/sync`, online or not. Each operation can be sent twice without harm. Two different notes on one highlight are both kept. The newest position wins, and the furthest is offered. The service worker keeps the app, covers, figures and dictionary files.

## The spoiler guard

1. **Furthest point.** Only page turns that continue from what was read move it. Jumps do not.
2. **Boundary.** The reader's own answer, kept in `ask_boundary`. Reading on moves it. A new session or a jump asks again.
3. **Retrieval** (`ask/retrieval.py`). The first filter in every query is the boundary. The chunk that straddles it is never ranked, because its vector was made with later words. Its read part is added directly, cut at the character.
4. **Prompt.** Passages with ids, the question, and earlier turns that saw nothing later. No title or author. Blocks that name them, such as title pages, are left out. Angle brackets in book text are escaped, so it cannot close its own tag.
5. **Draft.** JSON sentences, each citing passage ids. An id that was not supplied fails the draft without a model call.
6. **Check.** A second model judges every sentence for support, hints and outside knowledge. A missing verdict counts as a failure.
7. **Result.** One retry, then the same safe reply whatever the reason. The reason is stored but never sent.

What this cannot promise: the models know famous books. A draft could still rest on that knowledge and get past the checker, and characters' names alone can identify a book.

## Moving jobs to their own service

Run `python manage.py worker` elsewhere and set `EMBEDDED_WORKER=false` on the API. Nothing else changes.
