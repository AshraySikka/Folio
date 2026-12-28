// Turns WordNet into small files the reader can keep offline, one per opening pair of letters.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'

const require = createRequire(import.meta.url)
const source = join(dirname(require.resolve('wordnet-db/package.json')), 'dict')
const target = join(import.meta.dirname, '../public/dict')
const KINDS = { noun: 'noun', verb: 'verb', adj: 'adjective', adv: 'adverb' }
const SENSES = 4

if (existsSync(join(target, 'index.json'))) process.exit(0)
mkdirSync(target, { recursive: true })

const shards = Object.create(null)
for (const [file, kind] of Object.entries(KINDS)) {
  const data = readFileSync(join(source, `data.${file}`))
  for (const line of readFileSync(join(source, `index.${file}`), 'utf8').split('\n')) {
    if (!line || line.startsWith(' ')) continue
    const parts = line.trim().split(' ')
    const word = parts[0].replaceAll('_', ' ')
    if (word.split(' ').length > 2 || /^\d/.test(word)) continue
    const pointers = Number(parts[3])
    const offsets = parts.slice(6 + pointers, 6 + pointers + SENSES)
    const meanings = offsets.map((offset) => {
      const start = Number(offset)
      const row = data.subarray(start, data.indexOf(10, start)).toString('utf8')
      return row.slice(row.indexOf('| ') + 2).split('; "')[0].trim()
    })
    const shard = shardName(word)
    shards[shard] ??= Object.create(null)
    shards[shard][word] ??= []
    shards[shard][word].push([kind, ...meanings])
  }
}
for (const [name, words] of Object.entries(shards)) {
  writeFileSync(join(target, `${name}.json`), JSON.stringify(words))
}
writeFileSync(join(target, 'index.json'), JSON.stringify(Object.keys(shards).sort()))
writeFileSync(join(target, 'LICENSE.txt'), readFileSync(join(source, 'data.noun'), 'utf8').split('\n').filter((l) => l.startsWith('  ')).slice(0, 29).join('\n'))
console.log(`Dictionary: ${Object.keys(shards).length} files`)

function shardName(word) {
  const key = word.toLowerCase().replace(/[^a-z]/g, '').slice(0, 2)
  return key.length === 2 ? key : 'other'
}
