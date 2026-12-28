import { expect, test } from '@playwright/test'
import { statSync } from 'node:fs'
import { addBook, book, pageNumber, selectText, signUp, tap, text, visibleText } from './helpers'

const PRIDE = () => book('pride.pdf', 'f.novel_pdf(chapters=8)')

test('upload, read, highlight, ask and export', async ({ page }) => {
  await signUp(page)
  await addBook(page, PRIDE())

  await expect(text(page)).toContainText('truth universally acknowledged')
  await expect(page.getByRole('banner')).toHaveCount(0) // nothing but the page
  const opening = await visibleText(page)
  await tap(page, 'right')
  await expect.poll(() => pageNumber(page)).toBe(1)
  await page.waitForTimeout(300)
  expect(await visibleText(page)).not.toBe(opening)
  await tap(page, 'left')
  await expect.poll(() => pageNumber(page)).toBe(0)

  await test.step('highlight with a note', async () => {
    await selectText(page, 'truth universally acknowledged')
    await page.getByRole('toolbar', { name: 'Selection' }).getByRole('button', { name: 'Note' }).click()
    await page.getByLabel('Your note').fill('Irony from the first line')
    await page.getByRole('button', { name: 'Save' }).click()
    await expect(text(page).locator('mark')).toHaveText('truth universally acknowledged')
  })

  await test.step('look up a word', async () => {
    await selectText(page, 'acknowledged')
    const bar = page.getByRole('toolbar', { name: 'Selection' })
    await expect(bar.getByRole('heading', { name: 'acknowledge' })).toBeVisible()
    await bar.getByRole('button', { name: 'Add to words' }).click()
    await expect(bar.getByRole('button', { name: 'Added to words' })).toBeVisible()
    await page.keyboard.press('Escape')
  })

  await test.step('ask without being spoiled', async () => {
    await page.keyboard.press('q')
    await page.getByRole('button', { name: 'Turn on Ask' }).click()
    await expect(page.getByLabel(/^This page \(Chapter 1, page 2\)/)).toBeChecked()
    await page.getByLabel('I have finished it').check()
    await page.getByRole('button', { name: 'Continue' }).click()
    await expect(page.getByRole('alert')).toContainText('well past the furthest page')
    await page.getByLabel(/^This page/).check()
    await page.getByRole('button', { name: 'Continue' }).click()
    await expect(page.getByTestId('boundary')).toHaveText('Answering up to Chapter 1, page 2')
    const ask = async (question: string) => {
      await page.getByLabel('Your question').fill(question)
      await page.getByRole('button', { name: 'Ask', exact: true }).click()
    }
    await ask('Lydia officers Meryton') // chapter 7
    await expect(page.getByText('Nothing up to this point answers that.')).toBeVisible()
    await ask('possession fortune wife')
    await page.getByRole('button', { name: 'Go to passage 1' }).click()
    await expect(page.getByRole('button', { name: 'Back to where I was' })).toBeVisible()
    await page.getByRole('button', { name: 'Stay here' }).click()
  })

  await test.step('exports', async () => {
    await tap(page, 'middle')
    await page.getByRole('button', { name: 'Library' }).click()
    await expect(page.getByRole('link', { name: 'Continue reading Pride and Prejudice' })).toBeVisible()
    await page.getByRole('button', { name: 'Options for Pride and Prejudice' }).click()
    const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Export as EPUB' }).click()])
    expect(file.suggestedFilename()).toBe('Pride and Prejudice.epub')
    expect(statSync(await file.path()).size).toBeGreaterThan(20_000)
    await page.keyboard.press('Escape')
    await page.getByRole('link', { name: 'Words' }).click()
    await expect(page.getByRole('heading', { name: 'acknowledge' })).toBeVisible()
    await page.getByRole('button', { name: 'Review 1' }).click()
    await page.getByRole('button', { name: 'Show meaning' }).click()
    await page.getByRole('button', { name: 'I knew it' }).click()
    await expect(page.getByText('That is all for now.')).toBeVisible()
  })
})

test('reopens offline at the same place and syncs later @chromium', async ({ page, context }) => {
  await signUp(page)
  await addBook(page, PRIDE())
  await expect(text(page)).toContainText('truth universally')
  await page.evaluate(async () => void (await navigator.serviceWorker.ready))
  for (let i = 1; i <= 2; i++) {
    await tap(page, 'right')
    await expect.poll(() => pageNumber(page)).toBe(i)
    await page.waitForTimeout(260)
  }
  const before = await visibleText(page)
  // The first visit installs the app. A second one runs from the copy on the device.
  await page.goto('/')
  await expect(page.getByRole('link', { name: /Continue reading/ })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('link', { name: /Continue reading/ })).toBeVisible()

  await context.setOffline(true)
  await page.goto('/')
  await expect(page.getByText('You are offline')).toBeVisible()
  await page.getByRole('link', { name: /Continue reading/ }).click()
  await expect(text(page)).toBeVisible()
  await expect.poll(() => visibleText(page)).toBe(before)
  const words = before.split(' ').slice(12, 15).join(' ')
  await selectText(page, words)
  await page.getByRole('button', { name: 'Highlight Sage' }).click()
  await expect(text(page).locator('mark.sage')).toHaveText(words)
  await page.reload()
  await expect(text(page).locator('mark.sage')).toHaveText(words)

  await context.setOffline(false)
  await page.goto('/')
  await expect
    .poll(async () => {
      const [saved] = await (await page.request.get('/api/books')).json()
      return (await (await page.request.get(`/api/books/${saved.id}/marks`)).json()).highlights.map((h: { text: string }) => h.text)
    })
    .toEqual([words])
})

test('search hides what is ahead, contents jump, and there is a way back', async ({ page }) => {
  await signUp(page)
  await addBook(page, PRIDE())
  await expect(text(page)).toContainText('truth universally')
  await page.keyboard.press('/')
  await page.getByLabel('Search this book').fill('Meryton')
  await page.keyboard.press('Enter')
  await expect(page.getByText('0 results')).toBeVisible()
  await page.getByRole('button', { name: 'Show them anyway' }).click()
  await expect(page.getByText('Page 23').first()).toBeVisible()
  await page.keyboard.press('Escape')
  await page.keyboard.press('t')
  await page.getByRole('switch', { name: /Hide titles/ }).click()
  await expect(page.getByText('Title hidden').first()).toBeVisible()
  await page.getByRole('button', { name: '6 Title hidden' }).click()
  await expect(text(page).getByRole('heading')).toHaveText('Chapter 5')
  await page.getByRole('button', { name: 'Back to where I was' }).click()
  await expect(text(page).getByRole('heading')).toHaveText('Chapter 1')
})

test('every page turn style, bookmarks and the page overview', async ({ page }) => {
  await signUp(page)
  await addBook(page, PRIDE())
  await expect(text(page)).toContainText('truth universally')
  for (const style of ['Fade', 'None', 'Slide']) {
    await page.keyboard.press('a')
    await page.getByRole('radio', { name: style, exact: true }).click()
    await page.keyboard.press('Escape')
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => pageNumber(page)).toBe(1)
    await page.keyboard.press('ArrowLeft')
    await expect.poll(() => pageNumber(page)).toBe(0)
  }
  await tap(page, 'middle')
  await page.getByRole('button', { name: 'Bookmark this page' }).click()
  await expect(page.getByRole('button', { name: 'Remove bookmark' })).toBeVisible()
  await page.getByRole('button', { name: 'Pages' }).click()
  await page.getByRole('button', { name: 'Page 2 of this chapter' }).click()
  await expect.poll(() => pageNumber(page)).toBe(1)
  await page.keyboard.press('a')
  await page.getByRole('radio', { name: 'Scroll', exact: true }).click()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('scroller')).toBeVisible()
  await page.keyboard.press('PageDown')
  await expect.poll(() => page.getByTestId('scroller').evaluate((el) => el.scrollTop)).toBeGreaterThan(300)
})

test('swipes turn pages, but not from the edge of the screen', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'Synthetic touch events need Chromium')
  await signUp(page)
  await addBook(page, PRIDE())
  await expect(text(page)).toContainText('truth universally')
  const cdp = await page.context().newCDPSession(page)
  const swipe = async (from: number, to: number) => {
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: from, y: 600 }] })
    for (let i = 1; i <= 5; i++) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: from + ((to - from) * i) / 5, y: 602 }] })
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  }
  await swipe(600, 300)
  await expect.poll(() => pageNumber(page)).toBe(1)
  await swipe(8, 400)
  await page.waitForTimeout(400)
  expect(await pageNumber(page)).toBe(1)
  await swipe(300, 600)
  await expect.poll(() => pageNumber(page)).toBe(0)
})

test('original pages for a two column paper', async ({ page }) => {
  await signUp(page)
  await addBook(page, book('paper.pdf', 'f.paper_pdf()'))
  const canvas = page.getByTestId('pdf-page')
  await expect(canvas).toHaveAttribute('data-page', '1')
  await expect(page.locator('.textLayer')).toContainText('Still Water')
  await tap(page, 'right')
  await expect(canvas).toHaveAttribute('data-page', '2')
  await tap(page, 'middle')
  await page.getByRole('button', { name: 'Zoom in' }).click()
  await expect.poll(() => canvas.evaluate((el) => el.getBoundingClientRect().width)).toBeGreaterThan(900)
})

test('figures, notes and a file that cannot be read', async ({ page }) => {
  await signUp(page)
  await addBook(page, book('hills.pdf', 'f.illustrated_pdf()'))
  await expect(text(page).locator('figure img').first()).toBeVisible()
  // A finger lands near the tiny number, not on it.
  const { x, y } = await text(page).locator('[data-note]').first().evaluate((el) => el.getBoundingClientRect().toJSON())
  await page.touchscreen.tap(x + 12, y + 10)
  await expect(page.getByRole('dialog', { name: 'Note' })).toContainText('See the survey of 1810')
  await page.keyboard.press('Escape')
  await page.goto('/')
  await page.getByTestId('file').setInputFiles(book('locked.pdf', 'f.locked_pdf()'))
  await expect(page.getByText('Could not be added')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('link', { name: /locked/ }).click()
  await expect(page.getByText('This PDF is locked with a password.')).toBeVisible()
})

test('Kindle clippings are placed or kept in a list', async ({ page }) => {
  await signUp(page)
  await addBook(page, PRIDE())
  await expect(text(page)).toContainText('truth universally')
  await page.goto('/kindle')
  const entry = (title: string, words: string) => `${title}\r\n- Your Highlight on page 1 | Location 5-6 | Added on Sunday\r\n\r\n${words}\r\n==========\r\n`
  const body = entry('Pride and Prejudice (Jane Austen)', 'must be in want of a wife') + entry('Missing Book (No One)', 'nothing to match')
  await page.getByTestId('clippings').setInputFiles({ name: 'My Clippings.txt', mimeType: 'text/plain', buffer: Buffer.from(body) })
  await expect(page.getByText('1 were placed in your books')).toBeVisible()
  await expect(page.getByText('nothing to match')).toBeVisible()
  await page.goto('/')
  await page.getByRole('link', { name: /Continue reading/ }).click()
  await expect(text(page).locator('mark')).toHaveText('must be in want of a wife')
})
