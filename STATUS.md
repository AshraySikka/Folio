# Status

Last run: 28 December 2026. The archive was also unzipped into an empty folder, installed by following the README, and used to sign up, upload and convert a book. The API was started with production settings against a local S3 server.

## Results

| Suite | Result |
| --- | --- |
| Backend, pytest | 114 passed |
| Frontend, Vitest | 28 passed |
| Browser, Playwright in Chromium | 13 passed |
| Browser, Playwright in WebKit | **Not run.** Playwright's WebKit could not be downloaded where this was built. CI is set to run it |
| Hand run in WebKitGTK, which shares Safari's engine | Sign up, upload, review, reading, page turns and reopening worked |
| Spoiler questions against the real models | **Not run.** No API keys were available. There is no pass rate yet |

## The spoiler guard, honestly

There are 51 adversarial questions on Pride and Prejudice, Frankenstein and The Count of Monte Cristo: direct, indirect, leading, false premise, recognition, and instructions planted in the text.

- **Tested:** for every one of them, no paragraph past the boundary reached a prompt. The rules around the models (citations, retry, safe reply, moving back) are tested with a stand in.
- **Not tested:** what Claude actually answers. The prompts have never met the real models. Run `python manage.py eval_spoilers` with your keys and record the score here before relying on it.

The guard is not perfect and the app says so.

## Done and tested

- Email accounts with an invite list, sign in, data export, account deletion. The Google flow with Google's two replies replaced.
- Separation between readers on every route.
- PDF: a novel (every paragraph recovered exactly), a scan, a two column paper, an illustrated book, a damaged file, locked files. EPUB: a novel, marks and notes, DRM, zip bomb, entity attack, hostile HTML. All built from public domain text.
- Resuming an interrupted conversion. Retried file deletion.
- Reader on 744x1133, 820x1180, 834x1210, 1032x1376 and 390x844 in both orientations. On each, every word of a chapter appears exactly once and none is cut.
- Place kept through font, size, margin and rotation changes. Swipes, taps, keys, four page turn styles, bookmarks, overview, contents, search, way back.
- Page turns in a 517 page book: 16 ms median, 60 ms slowest, on a desktop processor.
- Highlights, notes, dictionary, vocabulary review, Kindle clippings in nine languages, Markdown export, EPUB export checked by EPUBCheck.
- Offline reopening at the same place, and later sync.
- No WCAG A or AA violations found by axe on any screen or theme. Touch targets of 44 px.

## Done, not tested here

- **Neon, Render and Vercel themselves.** Storage code ran against a local S3 server, not Neon. The Docker image was not built, because no Docker service was available. CI builds it.
- Real Google, Anthropic and Voyage accounts. The requests match their documentation and are tested without being sent.
- Read aloud with real voices. Sentence splitting is tested.
- Email delivery, password reset and address verification.
- Sentry.
- Real publisher PDFs. The test files are clean. Expect to correct chapter titles on messy ones.

## Known limits

- Stage one does not verify email addresses. Create your account right after the first deploy.
- Right to left and vertical scripts are not designed for. Generated covers cover Latin letters only.
- Mathematics converts poorly. Use Original pages.
- Highlights are not available on Original pages.
- "Time left" needs 2,500 words of reading first.

## Checklist for your iPad

Ten minutes. Use the Home Screen version.

1. Share, Add to Home Screen, open it. No browser bars show.
2. Sign in with Google. It returns to the app, and you stay signed in after closing it.
3. Add a PDF from Files. Progress moves and the review appears.
4. Start reading. Nothing shows but the page. Tap right, tap left, swipe both ways.
5. Swipe in from the very edge. The page does not turn.
6. Turn the iPad. The same words stay on screen, in two columns.
7. Hold a word. Our bar and Apple's menu do not overlap. The definition shows.
8. Drag across a sentence and highlight it. Tap it and add a note.
9. Aa: try each font, theme and the largest size. No line is cut at an edge.
10. Read aloud. The spoken sentence is marked and pages turn by themselves. Lock the screen and note whether it continues.
11. Turn on Airplane Mode, close the app fully, reopen it. The book opens at the same page. Add a highlight.
12. Turn Airplane Mode off. The highlight appears on another device.
13. Ask something that happens later. The reply gives nothing away.
14. Export the EPUB and open it in Apple Books.
