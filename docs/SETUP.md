# Putting Folio online

About an hour the first time. Prices were checked on 28 December 2026 and can change.

| Service | What it does | Cost for one reader |
| --- | --- | --- |
| Neon | Database and files | Free: 1 GB of database, 5 GB of files, 5 GB of downloads a month |
| Render | The API and file conversion | Free, sleeps after 15 minutes. $7 a month to stay awake |
| Vercel | The website | Free for personal use |
| Anthropic | Answers in Ask | Pay per use. Roughly 2 to 5 cents a question (an estimate) |
| Voyage | Search index for Ask | 200 million free tokens, then $0.06 per million. A long novel is under 1 million |
| Google | Continue with Google | Free |

Anthropic, Voyage and Google are optional. Everything except Ask works without the first two.

## 1. GitHub

Push this folder to a private repository. `.env` files are ignored, so keys stay on your computer.

## 2. Neon

1. Create a **new** project in **AWS US East 2 (Ohio)**. File storage is not offered in every region.
2. On the project page choose Connect, keep connection pooling on, and copy the string. This is `DATABASE_URL`. pgvector is switched on by the first migration.
3. Open **Object storage** and create a **Private** bucket, for example `folio-books`. This is `S3_BUCKET`.
4. Create a storage credential with read and write access. The secret is shown once. These are `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. The endpoint shown with them is `AWS_ENDPOINT_URL_S3`.
   If you cannot find this in the console, use the command line: `npx neonctl@latest link`, then `npx neonctl@latest credentials create --scope storage:read --scope storage:write`.
5. Browser uploads need a CORS rule. The API sets it by itself each time it starts. Look for "Bucket ... is ready" in the Render log.

## 3. Render

Choose New, Web Service, and pick the repository.

| Field | Value |
| --- | --- |
| Name | folio-api, or any free name |
| Language | **Docker** |
| Branch | main |
| Region | **Ohio (US East)** |
| Root Directory | `backend` |
| Dockerfile Path | `./Dockerfile` |
| Docker Command | leave empty |
| Instance Type | Free, or Starter |
| Health Check Path (Advanced) | `/healthz` |
| Auto-Deploy | On |

There is no build or start command to fill in: the Dockerfile holds both and pins Python 3.12. Docker is used because Render's Python runtime does not include Tesseract, which reads scanned pages.

Environment variables:

| Name | Value |
| --- | --- |
| `SECRET_KEY` | press Generate |
| `ALLOWED_EMAILS` | your email address |
| `PUBLIC_ORIGIN` | your Vercel address, once you have it. For now `https://example.com` |
| `DATABASE_URL`, `S3_BUCKET`, `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | from Neon |
| `S3_REGION` | `us-east-2` |

Do not set `DEBUG`. When the deploy finishes, `https://YOUR-NAME.onrender.com/healthz` says `ok`.

`render.yaml` does the same through New, Blueprint.

## 4. Vercel

1. In `frontend/vercel.json`, replace `YOUR-RENDER-SERVICE` in **both** lines with your Render name. Commit and push.
2. Choose Add New, Project, import the repository, and set **Root Directory** to `frontend`. Vercel finds the rest. Deploy.
3. Copy the production address, for example `https://folio-abc.vercel.app`. In Render set `PUBLIC_ORIGIN` to it, with no final slash, and let it deploy again.
4. Open the address and create your account **straight away**. Email addresses are not verified in stage one, so whoever first signs up with an allowed address gets that account.

The browser only ever talks to the Vercel address, which passes `/api` and `/accounts` on to Render. Safari needs this for sign in to last.

## 5. Google sign in (optional)

1. In Google Cloud Console create a project, then open **Google Auth Platform**. Set the app name and your email, choose External, and add yourself as a test user.
2. Create a client of type **Web application**.
   - Authorised JavaScript origin: `https://YOUR-APP.vercel.app`
   - Authorised redirect URI: `https://YOUR-APP.vercel.app/accounts/google/login/callback/` with the final slash
   - For local work add `http://localhost:5173` and `http://localhost:5173/accounts/google/login/callback/`
3. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in Render.

Google sign in does not work on Vercel preview addresses, because each has a new address that Google does not know.

## 6. Ask (optional)

1. Anthropic: create a key at platform.claude.com, add credit, and set a spend limit there too. Put it in Render as `ANTHROPIC_API_KEY`.
2. Voyage: create a key and put it in Render as `VOYAGE_API_KEY`. Turn off use of your data for training first. See `DECISIONS.md`.
3. `ASK_MONTHLY_CAP_USD` stops Ask when a reader's month reaches that amount.
4. Before trusting it, run `python manage.py eval_spoilers` in `backend/` on your computer with both keys in `.env`.

## 7. On the iPad

Open the Vercel address in Safari, tap Share, then Add to Home Screen. Open it from there for a true full screen. Run the checklist in `STATUS.md`.

## How well does it run on the free plan

Measured on one full processor core with the same settings as the Dockerfile:

| File | Time | Peak memory of the job |
| --- | --- | --- |
| 517 page novel, PDF | 19 s | 178 MB |
| 460,000 word EPUB | 7 s | 174 MB |
| 120 page scan at 300 dpi, 58 MB | 191 s (1.6 s a page) | 213 MB |

The API itself uses about 155 MB, so the total is near 370 MB. Both the free and $7 instances have 512 MB, so memory is enough and does not grow with page count. Speed is the limit. Render gives the $7 instance half a core and the free one about a tenth, so expect roughly:

- $7 instance: 3 seconds a page. A 300 page scan takes about 15 minutes.
- Free instance: 16 seconds or more a page. A 300 page scan takes well over an hour, and only while the app is open, because the free instance sleeps after 15 minutes without visits. It carries on from the same page when it wakes.

These two lines are arithmetic from the measurements, not measurements on Render. For scans, use the $7 instance, at least while importing.

## At launch

1. Set `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and `DEFAULT_FROM_EMAIL` from any SMTP provider. This turns on password reset, which emails a 6 digit code. On Render's free plan set `EMAIL_PORT=2525`, because ports 25, 465 and 587 are blocked.
2. Set `REQUIRE_EMAIL_VERIFICATION=true` so new accounts confirm their address with a 6 digit code, then widen `ALLOWED_EMAILS` or set `SIGNUP_OPEN=true`.
3. Move conversion to its own Render background worker: same repository and Docker settings, command `python manage.py worker`, same variables, and `EMBEDDED_WORKER=false` on the API.
4. Sign in rate limits live in the memory of one process. With more than one API instance, add a shared cache first.

## When something is wrong

| What you see | Likely cause |
| --- | --- |
| "Waking up" for a minute | The free Render instance was asleep |
| Signing in seems to work, then asks again | `PUBLIC_ORIGIN` does not match the address in the browser |
| "Storage refused the file" or "The upload was interrupted" | Bucket CORS or keys. Read the Render log for "The bucket is not ready" |
| Google shows redirect_uri_mismatch | The redirect address in Google Cloud is missing its final slash or has another host |
| "This address is not on the invite list" | Add it to `ALLOWED_EMAILS` in Render |
