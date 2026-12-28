import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { create } from 'zustand'

export function Button({ kind = 'plain', className = '', ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: 'solid' | 'line' | 'plain' }) {
  const look = {
    solid: 'bg-ink text-paper px-5',
    line: 'border border-line px-5 hover:border-soft',
    plain: 'px-3 text-ink hover:text-soft',
  }[kind]
  return (
    <button
      type="button"
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-full transition-colors duration-150 disabled:opacity-45 ${look} ${className}`}
      {...rest}
    />
  )
}

export function IconButton({ label, className = '', ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex size-11 shrink-0 items-center justify-center rounded-full transition-colors duration-150 hover:bg-line/50 disabled:opacity-40 aria-pressed:bg-line/70 ${className}`}
      {...rest}
    />
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-sm text-soft">
        {label}
      </label>
      {children(id)}
      {hint && <p className="text-sm text-soft">{hint}</p>}
    </div>
  )
}

export const inputLook = 'min-h-11 w-full rounded-lg border border-line bg-raised px-3 py-2 placeholder:text-soft/70 focus-visible:outline-1'

export function Toggle({ label, hint, checked, onChange, disabled }: { label: string; hint?: string; checked: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="flex min-h-11 w-full items-center justify-between gap-6 py-2 text-left disabled:opacity-45"
    >
      <span>
        {label}
        {hint && <span className="block text-sm text-soft">{hint}</span>}
      </span>
      <span className={`relative h-7 w-12 shrink-0 rounded-full border transition-colors duration-150 ${checked ? 'border-ink bg-ink' : 'border-soft bg-transparent'}`}>
        <span className={`absolute top-1 size-4.5 rounded-full transition-all duration-150 ${checked ? 'left-6 bg-paper' : 'left-1 bg-soft'}`} />
      </span>
    </button>
  )
}

export function Choices<T extends string | number>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: ReactNode; name?: string }[]; onChange: (value: T) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex rounded-xl border border-line p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          aria-label={option.name}
          onClick={() => onChange(option.value)}
          className={`min-h-11 flex-1 rounded-[10px] px-2 text-sm transition-colors duration-150 ${option.value === value ? 'bg-ink text-paper' : 'text-soft hover:text-ink'}`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

const openModals: object[] = []

/** Keeps focus inside, closes on Escape, and returns focus where it was. */
function useModal(onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    const panel = ref.current!
    if (!panel.contains(document.activeElement)) panel.focus({ preventScroll: true })
    const self = {}
    openModals.push(self)
    // On the document, because focus is lost when a focused button becomes disabled.
    const onKey = (event: KeyboardEvent) => {
      if (openModals.at(-1) !== self) return
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
        close.current()
        return
      }
      if (event.key !== 'Tab') return
      const stops = [...panel.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input, select, textarea, [tabindex="0"]')]
      if (!stops.length) return
      const [first, last] = [stops[0], stops[stops.length - 1]]
      if (event.shiftKey && (document.activeElement === first || !panel.contains(document.activeElement) || document.activeElement === panel)) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && (document.activeElement === last || !panel.contains(document.activeElement))) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      openModals.splice(openModals.indexOf(self), 1)
      before?.focus?.({ preventScroll: true })
    }
  }, [])
  return ref
}

/** Side panel on a tablet, full height sheet on a phone. */
export function Panel({ title, onClose, children, actions }: { title: string; onClose: () => void; children: ReactNode; actions?: ReactNode }) {
  const ref = useModal(onClose)
  return (
    <div className="fixed inset-0 z-40">
      <div className="appear absolute inset-0 bg-black/15" onClick={onClose} aria-hidden="true" />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        className="rise absolute inset-x-0 bottom-0 top-[max(env(safe-area-inset-top),12px)] flex flex-col rounded-t-2xl border-line bg-raised outline-none sm:inset-y-0 sm:left-auto sm:right-0 sm:w-[420px] sm:rounded-none sm:border-l sm:pt-[env(safe-area-inset-top)]"
      >
        <header className="flex items-center gap-1 py-2 pl-5 pr-2">
          <h2 className="mr-auto font-serif text-xl">{title}</h2>
          {actions}
          <IconButton label="Close" onClick={onClose}>
            <Icon name="close" />
          </IconButton>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pb-[max(env(safe-area-inset-bottom),20px)]">{children}</div>
      </div>
    </div>
  )
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useModal(onClose)
  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4">
      <div className="appear absolute inset-0 bg-black/25" onClick={onClose} aria-hidden="true" />
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} className="rise relative max-h-[90dvh] w-full max-w-md overflow-y-auto rounded-2xl bg-raised p-6 outline-none">
        <h2 className="mb-3 font-serif text-2xl">{title}</h2>
        {children}
      </div>
    </div>
  )
}

const PATHS = {
  back: 'M15 5l-7 7 7 7',
  next: 'M9 5l7 7-7 7',
  close: 'M6 6l12 12M18 6L6 18',
  list: 'M5 7h14M5 12h14M5 17h9',
  search: 'M11 18a7 7 0 100-14 7 7 0 000 14zM16 16l4.5 4.5',
  bookmark: 'M7 4h10v16l-5-4-5 4z',
  note: 'M5 5h14v10l-5 5H5zM14 20v-5h5',
  ask: 'M5 5h14v11h-8l-4 4v-4H5z',
  grid: 'M5 5h5v6H5zM14 5h5v6h-5zM5 14h5v5H5zM14 14h5v5h-5z',
  more: 'M6 12h.01M12 12h.01M18 12h.01',
  speak: 'M5 10v4h3l4 4V6l-4 4zM16 9a4 4 0 010 6M18.5 6.5a8 8 0 010 11',
  pause: 'M9 6v12M15 6v12',
  play: 'M8 5l11 7-11 7z',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  trash: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13',
  down: 'M12 5v11M7 12l5 5 5-5M6 20h12',
  settings: 'M5 8h9M18 8h1M5 16h1M10 16h9M16 6v4M8 14v4',
  check: 'M5 12.5l4.5 4.5L19 7.5',
} as const

export function Icon({ name, filled }: { name: keyof typeof PATHS; filled?: boolean }) {
  const strong = name === 'more'
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth={strong ? 2.6 : 1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

// Short messages at the foot of the screen

const useToast = create<{ text: string; id: number }>(() => ({ text: '', id: 0 }))
let hide: ReturnType<typeof setTimeout> | undefined

export function say(text: string): void {
  clearTimeout(hide)
  useToast.setState({ text, id: Date.now() })
  hide = setTimeout(() => useToast.setState({ text: '' }), 4500)
}

export function Toasts() {
  const { text, id } = useToast()
  return (
    <div role="status" className="pointer-events-none fixed inset-x-0 bottom-[calc(env(safe-area-inset-bottom)+28px)] z-[60] flex justify-center px-4">
      {text && (
        <p key={id} className="rise max-w-md rounded-full bg-ink px-5 py-2.5 text-sm text-paper">
          {text}
        </p>
      )}
    </div>
  )
}

export function Waiting({ label = 'Loading' }: { label?: string }) {
  return (
    <p role="status" className="appear py-16 text-center text-soft" style={{ animationDelay: '250ms', animationFillMode: 'backwards' }}>
      {label}
    </p>
  )
}

export function Notice({ children, onRetry }: { children: ReactNode; onRetry?: () => void }) {
  return (
    <div role="alert" className="py-10 text-center">
      <p>{children}</p>
      {onRetry && (
        <Button kind="line" className="mt-4" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}
