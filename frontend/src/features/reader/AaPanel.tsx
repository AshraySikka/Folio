import { Button, Choices, Panel, Toggle } from '../../components/ui'
import { FONTS, setPreferences, THEMES, TURNS, usePreferences, type Preferences } from '../../lib/preferences'

export function AaPanel({ onClose }: { onClose: () => void }) {
  const p = usePreferences()
  const landscape = window.innerWidth > window.innerHeight
  return (
    <Panel title="Text and page" onClose={onClose}>
      <div className="grid gap-6 pb-6">
        <div role="radiogroup" aria-label="Theme" className="flex justify-between gap-2">
          {Object.entries(THEMES).map(([id, theme]) => (
            <button key={id} type="button" role="radio" aria-checked={p.theme === id} onClick={() => setPreferences({ theme: id as Preferences['theme'] })} className="grid flex-1 justify-items-center gap-1.5 text-sm">
              <span className={`size-12 rounded-full border ${p.theme === id ? 'border-ink ring-2 ring-ink ring-offset-2 ring-offset-raised' : 'border-line'}`} style={{ background: theme.colour }} />
              {theme.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-4">
          <Button kind="line" className="flex-1" aria-label="Smaller text" disabled={p.size <= 14} onClick={() => setPreferences({ size: p.size - 1 })}>
            <span className="font-serif text-base">A</span>
          </Button>
          <span className="w-10 text-center tabular-nums" aria-live="polite">
            {p.size}
          </span>
          <Button kind="line" className="flex-1" aria-label="Larger text" disabled={p.size >= 40} onClick={() => setPreferences({ size: p.size + 1 })}>
            <span className="font-serif text-2xl">A</span>
          </Button>
        </div>

        <div role="radiogroup" aria-label="Font" className="divide-y divide-line border-y border-line">
          {Object.entries(FONTS).map(([id, font]) => (
            <button key={id} type="button" role="radio" aria-checked={p.font === id} onClick={() => setPreferences({ font: id as Preferences['font'] })} className="flex min-h-12 w-full items-center justify-between text-left text-lg" style={{ fontFamily: font.css }}>
              {font.label}
              {p.font === id && <span className="font-sans text-sm text-soft">In use</span>}
            </button>
          ))}
        </div>

        <Labelled label="Weight">
          <Choices label="Weight" value={p.weight} onChange={(weight) => setPreferences({ weight })} options={[{ value: 400, label: 'Regular' }, { value: 500, label: 'Medium' }, { value: 600, label: 'Bold' }]} />
        </Labelled>
        <Labelled label="Margins">
          <Choices label="Margins" value={p.margin} onChange={(margin) => setPreferences({ margin })} options={[{ value: 1, label: 'Narrow' }, { value: 2, label: 'Medium' }, { value: 3, label: 'Wide' }]} />
        </Labelled>
        <Slider label="Line spacing" value={p.leading} min={1.2} max={2.1} step={0.05} onChange={(leading) => setPreferences({ leading })} />
        <Labelled label="Page turn">
          <Choices label="Page turn" value={p.turn} onChange={(turn) => setPreferences({ turn })} options={Object.entries(TURNS).map(([value, label]) => ({ value: value as Preferences['turn'], label }))} />
        </Labelled>
        {landscape && window.innerWidth >= 900 && p.turn !== 'scroll' && (
          <Labelled label="Columns when the screen is wide">
            <Choices label="Columns" value={p.columns} onChange={(columns) => setPreferences({ columns })} options={[{ value: 1, label: 'One' }, { value: 2, label: 'Two' }]} />
          </Labelled>
        )}
        <div className="divide-y divide-line border-y border-line">
          <Toggle label="Justify lines" checked={p.justify} onChange={(justify) => setPreferences({ justify })} />
          <Toggle label="Hyphenate" checked={p.hyphens} onChange={(hyphens) => setPreferences({ hyphens })} />
        </div>
        <Slider label="Warmth" value={p.warmth} min={0} max={1} step={0.05} onChange={(warmth) => setPreferences({ warmth })} />
        <Slider label="Dimming" value={p.dim} min={0} max={0.7} step={0.05} onChange={(dim) => setPreferences({ dim })} />
      </div>
    </Panel>
  )
}

function Labelled({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-2">
      <span className="text-sm text-soft">{label}</span>
      {children}
    </div>
  )
}

function Slider({ label, value, onChange, ...range }: { label: string; value: number; min: number; max: number; step: number; onChange: (value: number) => void }) {
  return (
    <label className="grid text-sm text-soft">
      {label}
      <input type="range" value={value} {...range} onChange={(event) => onChange(Number(event.target.value))} />
    </label>
  )
}
