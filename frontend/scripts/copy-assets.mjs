// pdf.js needs its character maps and standard fonts beside it for some PDFs.
import { cpSync, existsSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'

const root = dirname(createRequire(import.meta.url).resolve('pdfjs-dist/package.json'))
for (const folder of ['cmaps', 'standard_fonts', 'wasm']) {
  const target = join(import.meta.dirname, '../public/pdf', folder)
  if (!existsSync(target)) cpSync(join(root, folder), target, { recursive: true })
}
