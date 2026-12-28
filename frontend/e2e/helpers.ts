import { expect, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync } from 'node:fs'
import { join } from 'node:path'

const FILES = '/tmp/folio-e2e-books'
let count = 0

/** Test books are built from public domain text by the backend's own helpers. */
export function book(name: string, make: string): string {
  mkdirSync(FILES, { recursive: true })
  const path = join(FILES, name)
  if (!existsSync(path)) {
    const code = `from tests import sample_files as f; open(${JSON.stringify(path)}, 'wb').write(${make})`
    execFileSync(process.env.PYTHON || 'python', ['-c', code], { cwd: join(import.meta.dirname, '../../backend') })
  }
  return path
}

export async function signUp(page: Page): Promise<string> {
  const email = `reader-${Date.now()}-${count++}@example.com`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('a long password here')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'Add your first book' })).toBeVisible()
  return email
}

export async function addBook(page: Page, path: string, mode?: 'Original pages' | 'As text'): Promise<void> {
  await page.getByTestId('file').setInputFiles(path)
  const review = page.getByRole('listitem').filter({ hasText: 'Ready to review' }).getByRole('link').first()
  await expect(page.getByText('Ready to review').first()).toBeVisible({ timeout: 60_000 })
  await review.click()
  await expect(page.getByRole('heading', { name: 'Check your book' })).toBeVisible()
  if (mode) await page.getByRole('radio', { name: mode }).click()
  await page.getByRole('button', { name: 'Start reading' }).click()
}

export const text = (page: Page) => page.getByTestId('page')
export const pageNumber = async (page: Page) => Number(await text(page).getAttribute('data-page'))

export async function tap(page: Page, where: 'left' | 'middle' | 'right'): Promise<void> {
  const { width, height } = page.viewportSize()!
  await page.touchscreen.tap(width * { left: 0.12, middle: 0.5, right: 0.88 }[where], height * 0.5)
}

/** Words that can be seen on the page, in order. */
export function visibleText(page: Page): Promise<string> {
  return page.evaluate(() => {
    const root = document.querySelector('[data-testid="page"]')!
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    const range = document.createRange()
    let seen = ''
    while (walker.nextNode()) {
      const node = walker.currentNode as Text
      for (const word of node.data.matchAll(/\S+/g)) {
        range.setStart(node, word.index)
        range.setEnd(node, word.index + word[0].length)
        const rect = range.getClientRects()[0]
        if (rect && rect.right > 0 && rect.left < innerWidth && rect.bottom > 0 && rect.top < innerHeight) seen += `${word[0]} `
      }
    }
    return seen.trim()
  })
}

export async function selectText(page: Page, words: string): Promise<void> {
  await page.evaluate((wanted) => {
    const walker = document.createTreeWalker(document.querySelector('[data-testid="page"]')!, NodeFilter.SHOW_TEXT)
    while (walker.nextNode()) {
      const node = walker.currentNode as Text
      const at = node.data.indexOf(wanted)
      if (at < 0) continue
      const range = document.createRange()
      range.setStart(node, at)
      range.setEnd(node, at + wanted.length)
      getSelection()!.removeAllRanges()
      getSelection()!.addRange(range)
      return
    }
    throw new Error(`"${wanted}" is not in this chapter`)
  }, words)
}
