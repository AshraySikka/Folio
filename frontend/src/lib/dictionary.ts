export interface Meaning {
  kind: string
  senses: string[]
}
export interface Definition {
  word: string
  meanings: Meaning[]
}
type Shard = Record<string, [string, ...string[]][]>

const shards = new Map<string, Promise<Shard>>()
const IRREGULAR: Record<string, string> = Object.fromEntries(
  (
    'was be were be been be is be are be am be had have has have did do done do does do went go gone go said say saw see seen see ' +
    'came come took take taken take gave give given give found find thought think told tell felt feel left leave kept keep held hold ' +
    'brought bring began begin begun begin wrote write written write stood stand heard hear meant mean met meet ran run paid pay ' +
    'sat sit spoke speak spoken speak lay lie led lead grew grow grown grow lost lose fell fall fallen fall sent send built build ' +
    'understood understand drew draw drawn draw broke break broken break spent spend rose rise risen rise drove drive driven drive ' +
    'bought buy wore wear worn wear chose choose chosen choose sought seek threw throw thrown throw caught catch dealt deal won win ' +
    'fought fight taught teach ate eat eaten eat slept sleep forgot forget forgotten forget knew know known know blew blow blown blow ' +
    'flew fly flown fly hid hide hidden hide shook shake shaken shake stole steal stolen steal swore swear sworn swear tore tear torn tear ' +
    'woke wake woken wake bent bend bore bear borne bear bound bind clung cling crept creep dug dig fled flee flung fling forbade forbid ' +
    'forsook forsake froze freeze frozen freeze ground grind hung hang knelt kneel rode ride ridden ride rang ring rung ring sang sing ' +
    'sank sink shone shine shot shoot shrank shrink slain slay slew slay slid slide smote smite spun spin sprang spring stuck stick ' +
    'stung sting strode stride struck strike stricken strike strove strive swam swim swept sweep swung swing trod tread wept weep ' +
    'wound wind wove weave woven weave men man women woman children child feet foot teeth tooth mice mouse geese goose lives life ' +
    'wives wife knives knife leaves leaf thieves thief wolves wolf better good best good worse bad worst bad'
  )
    .split(' ')
    .reduce<[string, string][]>((pairs, word, i, all) => (i % 2 ? pairs : [...pairs, [word, all[i + 1]]]), []),
)

export function shardOf(word: string): string {
  const letters = word.toLowerCase().replace(/[^a-z]/g, '').slice(0, 2)
  return letters.length === 2 ? letters : 'other'
}

function load(name: string): Promise<Shard> {
  let shard = shards.get(name)
  if (!shard) {
    shard = fetch(`/dict/${name}.json`).then((reply) => {
      if (reply.status === 404) return {}
      if (!reply.ok) throw new Error('Dictionary not available offline yet.')
      return reply.json()
    })
    shard.catch(() => shards.delete(name))
    shards.set(name, shard)
  }
  return shard
}

/** Possible dictionary forms, most likely first. */
export function lemmas(word: string): string[] {
  const forms = [word]
  if (Object.hasOwn(IRREGULAR, word)) forms.push(IRREGULAR[word])
  const rules: [RegExp, string[]][] = [
    [/'s$/, ['']],
    [/ies$/, ['y', 'ie']],
    [/ied$/, ['y', 'ie']],
    [/(.)\1(ed|ing|er|est)$/, ['$1']],
    [/(ed|ing|er|est)$/, ['', 'e']],
    [/es$/, ['', 'e']],
    [/s$/, ['']],
    [/ily$/, ['y']],
    [/ly$/, ['', 'le']],
  ]
  for (const [ending, replacements] of rules) {
    if (ending.test(word)) forms.push(...replacements.map((r) => word.replace(ending, r)))
  }
  return [...new Set(forms)].filter((form) => form.length > 1 || form === word)
}

export async function define(selected: string): Promise<Definition | null> {
  const word = selected.toLowerCase().replaceAll('\u2019', "'").replace(/^[^\p{L}]+|[^\p{L}]+$/gu, '')
  if (!word) return null
  for (const form of lemmas(word)) {
    const shard = await load(shardOf(form))
    const entry = Object.hasOwn(shard, form) ? shard[form] : undefined
    if (entry) return { word: form, meanings: entry.map(([kind, ...senses]) => ({ kind, senses })) }
  }
  return null
}

export async function downloadDictionary(progress: (done: number, total: number) => void): Promise<void> {
  const names: string[] = await (await fetch('/dict/index.json')).json()
  const cache = await caches.open('dictionary')
  let done = 0
  const next = async (): Promise<void> => {
    const name = names.pop()
    if (!name) return
    const url = `/dict/${name}.json`
    if (!(await cache.match(url))) await cache.add(url)
    progress(++done, done + names.length)
    return next()
  }
  await Promise.all(Array.from({ length: 6 }, next))
}
