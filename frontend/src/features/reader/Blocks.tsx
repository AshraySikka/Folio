import { Fragment, memo, type ReactNode } from 'react'
import { figureUrl } from '../../lib/api'
import type { Block } from '../../lib/types'
import { segments, type Decoration, type Segment } from './text'

interface Props {
  bookId: string
  version: number
  blocks: Block[]
  decorations: Map<string, Decoration[]>
}

const NONE: Decoration[] = []
const TAG = { heading: 'h2', quote: 'blockquote', code: 'pre' } as const

/** One chapter. Taps are handled by the reading surface through data attributes. */
export const Blocks = memo(function Blocks({ bookId, version, blocks, decorations }: Props) {
  return blocks.map((block, i) => {
    // A note that its page links to is shown when tapped, not in the running text.
    if (block.t === 'footnote' && block.e?.referenced) return null
    const before = blocks[i - 1]?.t
    const opens = !before || before === 'heading' || before === 'break' || before === 'figure'
    return <BlockView key={block.id} block={block} opens={opens} bookId={bookId} version={version} decorations={decorations.get(block.id) ?? NONE} />
  })
})

const BlockView = memo(function BlockView({ block, opens, bookId, version, decorations }: { block: Block; opens: boolean; bookId: string; version: number; decorations: Decoration[] }) {
  if (block.t === 'break') {
    return (
      <div data-bid={block.id} className="break" role="separator">
        * * *
      </div>
    )
  }
  if (block.t === 'figure') {
    const { asset, w, h, alt } = (block.e ?? {}) as { asset?: string; w?: number; h?: number; alt?: string }
    return (
      <figure data-bid={block.id} className="figure">
        {asset && <img src={figureUrl(bookId, version, asset)} width={w} height={h} alt={alt || block.x || 'Figure'} draggable={false} />}
        {block.x && (
          <figcaption data-text="">
            <Inline block={block} decorations={decorations} />
          </figcaption>
        )}
      </figure>
    )
  }
  const Tag = TAG[block.t as keyof typeof TAG] ?? 'p'
  const level = block.t === 'heading' ? ` level-${block.e?.level ?? 2}` : ''
  return (
    <Tag data-bid={block.id} data-text="" className={`${block.t}${level}${opens && block.t === 'paragraph' ? ' first' : ''}`}>
      <Inline block={block} decorations={decorations} />
    </Tag>
  )
})

function Inline({ block, decorations }: { block: Block; decorations: Decoration[] }) {
  return segments(block.x, block.m, decorations).map((segment, i) => <Fragment key={i}>{dress(segment)}</Fragment>)
}

function dress({ text, marks, decorations }: Segment): ReactNode {
  let node: ReactNode = text
  for (const mark of marks) {
    if (mark.t === 'em') node = <em>{node}</em>
    else if (mark.t === 'strong') node = <strong>{node}</strong>
    else if (mark.t === 'sup') node = <sup>{node}</sup>
    else if (mark.t === 'sub') node = <sub>{node}</sub>
  }
  const target = marks.find((mark) => mark.t === 'note' || mark.t === 'link')
  if (target?.t === 'note') {
    node = (
      <button type="button" className="note" data-note={target.ref} aria-label={`Note ${text}`}>
        {node}
      </button>
    )
  } else if (target?.ref) {
    const outside = /^https?:/.test(target.ref)
    node = outside ? (
      <a href={target.ref} target="_blank" rel="noreferrer noopener">
        {node}
      </a>
    ) : (
      <a href={`#${target.ref}`} data-link={target.ref}>
        {node}
      </a>
    )
  }
  for (const item of decorations) {
    const look = item.kind === 'highlight' ? `${item.colour}${item.noted ? ' noted' : ''}` : item.kind
    node = (
      <mark className={look} data-highlight={item.id}>
        {node}
      </mark>
    )
  }
  return node
}
