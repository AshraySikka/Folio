import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { SCREENS } from '../playwright.config'
import { addBook, book, pageNumber, signUp, text, visibleText } from './helpers'

const sizes = SCREENS.flatMap(({ name, width, height }) => [
  { name, width, height },
  { name: `${name}-landscape`, width: height, height: width },
])

/** Text that shows where it should not: cut by the screen edge or under the footer. */
function strays(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const root = document.querySelector<HTMLElement>('[data-testid="page"]')!
    const box = root.getBoundingClientRect()
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    const range = document.createRange()
    const found: string[] = []
    while (walker.nextNode()) {
      range.selectNodeContents(walker.currentNode)
      for (const rect of range.getClientRects()) {
        const shown = rect.right > 0 && rect.left < innerWidth
        const whole = rect.left >= 8 && rect.right <= innerWidth - 8 && rect.top >= 8 && rect.bottom <= box.top + root.clientHeight + 4 && rect.bottom < innerHeight - 24
        if (shown && !whole) found.push(`${walker.currentNode.textContent!.slice(0, 30)} ${JSON.stringify(rect)}`)
      }
    }
    return found
  })
}

test('pages fit all ten screens, and no word is lost or repeated', async ({ page }) => {
  test.setTimeout(240_000)
  await signUp(page)
  await addBook(page, book('pride.pdf', 'f.novel_pdf(chapters=8)'))
  await expect(text(page)).toContainText('truth universally')
  const whole = (await text(page).textContent())!.replace(/\s+/g, '')
  await page.evaluate(() => document.fonts.ready)
  for (const { name, width, height } of sizes) {
    await page.setViewportSize({ width, height })
    await page.waitForTimeout(350)
    while ((await pageNumber(page)) > 0) {
      const at = await pageNumber(page)
      await page.keyboard.press('ArrowLeft')
      await expect.poll(() => pageNumber(page)).toBe(at - 1)
    }
    await page.waitForTimeout(260)
    let read = ''
    for (let i = 0; i < 60; i++) {
      expect(await strays(page), `${name} page ${i + 1}`).toEqual([])
      read += await visibleText(page)
      await page.keyboard.press('ArrowRight')
      await page.waitForTimeout(240)
      const heading = await text(page).getByRole('heading').first().textContent()
      if (heading !== 'Chapter 1') break
      if ((await pageNumber(page)) === i) break
    }
    expect(read.replace(/\s+/g, ''), name).toBe(whole)
    await page.keyboard.press('ArrowLeft')
    await expect(text(page).getByRole('heading').first()).toHaveText('Chapter 1')
  }
})

test('the place survives font, size and rotation changes', async ({ page }) => {
  await signUp(page)
  await addBook(page, book('pride.pdf', 'f.novel_pdf(chapters=8)'))
  await expect(text(page)).toContainText('truth universally')
  for (let i = 1; i <= 2; i++) {
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => pageNumber(page)).toBe(i)
  }
  await page.waitForTimeout(300)
  const words = (await visibleText(page)).split(' ').slice(0, 6).join(' ')
  const change = async (act: () => Promise<void>) => {
    await act()
    await page.waitForTimeout(400)
    expect((await visibleText(page)).replace(/\s+/g, ' ')).toContain(words)
  }
  const aa = (name: string, role: 'radio' | 'button' = 'radio') => async () => {
    await page.keyboard.press('a')
    await page.getByRole(role, { name, exact: true }).click()
    await page.keyboard.press('Escape')
  }
  await change(aa('Atkinson Hyperlegible'))
  await change(aa('Larger text', 'button'))
  await change(aa('Wide'))
  await change(() => page.setViewportSize({ width: 1180, height: 820 }))
  await change(aa('OpenDyslexic'))
  await change(() => page.setViewportSize({ width: 390, height: 844 }))
  await change(aa('Literata'))
  await change(aa('Smaller text', 'button'))
  await change(aa('Narrow'))
  await change(() => page.setViewportSize({ width: 820, height: 1180 }))
})

test('a 500 page novel turns pages in under 100 ms', async ({ page }) => {
  test.setTimeout(180_000)
  await signUp(page)
  await addBook(page, book('long.pdf', "f.novel_pdf('cristo', chapters=46)"))
  await expect(text(page)).toBeVisible()
  const detail = (await (await page.request.get('/api/books')).json())[0]
  expect(detail.page_count).toBeGreaterThan(500)
  const times: number[] = []
  for (let i = 0; i < 40; i++) {
    times.push(
      await page.evaluate(
        () =>
          new Promise<number>((resolve) => {
            const start = performance.now()
            const done = () => requestAnimationFrame(() => resolve(performance.now() - start))
            const watcher = new MutationObserver(() => {
              watcher.disconnect()
              done()
            })
            watcher.observe(document.querySelector('main')!, { attributes: true, childList: true, subtree: true })
            document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
          }),
      ),
    )
    await page.waitForTimeout(220)
  }
  times.sort((a, b) => a - b)
  console.log(`page turn: median ${times[20].toFixed(1)} ms, slowest ${times.at(-1)!.toFixed(1)} ms, ${detail.page_count} pages`)
  expect(times[37]).toBeLessThan(100)
})

test('no accessibility violations on any screen', async ({ page }) => {
  test.setTimeout(150_000)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const check = async (name: string) => {
    await page.waitForTimeout(150)
    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
    expect(violations.map((v) => `${name}: ${v.id} ${v.nodes[0].html.slice(0, 160)} ${v.nodes[0].failureSummary?.slice(0, 200)}`)).toEqual([])
  }
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
  await check('login')
  await signUp(page)
  await check('empty library')
  await page.getByTestId('file').setInputFiles(book('hills.pdf', 'f.illustrated_pdf()'))
  await expect(page.getByText('Ready to review')).toBeVisible({ timeout: 30_000 })
  await check('library')
  await page.getByRole('button', { name: /Options/ }).click()
  await check('book details')
  await page.keyboard.press('Escape')
  await page.getByRole('link', { name: /Small Hills/ }).click()
  await expect(page.getByRole('heading', { name: 'Check your book' })).toBeVisible()
  await check('review')
  await page.getByRole('button', { name: 'Start reading' }).click()
  await expect(text(page)).toBeVisible()
  for (const theme of ['White', 'Sepia', 'Dark', 'Black', 'Paper']) {
    await page.keyboard.press('a')
    await page.getByRole('radio', { name: theme }).click()
    await check(`text panel, ${theme}`)
    await page.keyboard.press('Escape')
    await check(`page, ${theme}`)
  }
  await page.keyboard.press('m')
  await check('controls')
  for (const [key, name] of [['t', 'contents'], ['n', 'notes'], ['/', 'search'], ['q', 'ask']]) {
    await page.keyboard.press(key)
    await expect(page.getByRole('dialog')).toBeVisible()
    await check(name)
    await page.keyboard.press('Escape')
  }
  for (const path of ['/kindle', '/words', '/settings']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await check(path)
  }
})

test('touch targets are at least 44 px', async ({ page }) => {
  await signUp(page)
  await addBook(page, book('pride.pdf', 'f.novel_pdf(chapters=8)'))
  await expect(text(page)).toContainText('truth universally')
  const small = () =>
    page.evaluate(() =>
      [...document.querySelectorAll<HTMLElement>('button, a[href], input:not([type=file]):not([type=radio]), select, [role=switch]')]
        .filter((el) => el.offsetParent !== null || getComputedStyle(el).position === 'fixed')
        .map((el) => ({ name: el.getAttribute('aria-label') ?? el.textContent?.slice(0, 30), rect: el.getBoundingClientRect(), after: getComputedStyle(el, '::after').content !== 'none' }))
        .filter(({ rect, after }) => rect.width > 0 && !after && (rect.height < 43.5 || rect.width < 43.5))
        .map(({ name, rect }) => `${name} ${Math.round(rect.width)}x${Math.round(rect.height)}`),
    )
  await page.keyboard.press('m')
  expect(await small()).toEqual([])
  for (const key of ['a', 't', 'n', '/', 'q']) {
    await page.keyboard.press(key)
    await expect(page.getByRole('dialog')).toBeVisible()
    await page.waitForTimeout(250)
    expect(await small(), key).toEqual([])
    await page.keyboard.press('Escape')
  }
  await page.goto('/')
  await page.waitForTimeout(500)
  expect(await small()).toEqual([])
})
