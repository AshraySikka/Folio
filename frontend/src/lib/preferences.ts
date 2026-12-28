import { create } from 'zustand'
import { api } from './api'

export const FONTS = {
  literata: { label: 'Literata', css: '"Literata", Georgia, serif' },
  source: { label: 'Source Serif 4', css: '"Source Serif 4", Georgia, serif' },
  newsreader: { label: 'Newsreader', css: '"Newsreader", Georgia, serif' },
  atkinson: { label: 'Atkinson Hyperlegible', css: '"Atkinson Hyperlegible", Verdana, sans-serif' },
  dyslexic: { label: 'OpenDyslexic', css: '"OpenDyslexic", Verdana, sans-serif' },
} as const
export const THEMES = {
  paper: { label: 'Paper', colour: '#f7f3ea' },
  white: { label: 'White', colour: '#ffffff' },
  sepia: { label: 'Sepia', colour: '#efe1c8' },
  dark: { label: 'Dark', colour: '#1f1e1c' },
  black: { label: 'Black', colour: '#000000' },
} as const
export const TURNS = { slide: 'Slide', fade: 'Fade', none: 'None', scroll: 'Scroll' } as const
export const FOOTERS = ['page', 'location', 'percent', 'chapter-time', 'book-time', 'none'] as const

export interface Preferences {
  font: keyof typeof FONTS
  size: number
  weight: 400 | 500 | 600
  leading: number
  margin: 1 | 2 | 3
  justify: boolean
  hyphens: boolean
  theme: keyof typeof THEMES
  warmth: number
  dim: number
  turn: keyof typeof TURNS
  columns: 1 | 2
  footer: (typeof FOOTERS)[number]
  colour: string
  language: string
  goalOn: boolean
  goalMinutes: number
  libraryView: 'grid' | 'list'
  librarySort: 'recent' | 'title' | 'author' | 'added'
}

export const DEFAULTS: Preferences = {
  font: 'literata',
  size: 20,
  weight: 400,
  leading: 1.55,
  margin: 2,
  justify: true,
  hyphens: true,
  theme: 'paper',
  warmth: 0,
  dim: 0,
  turn: 'slide',
  columns: 2,
  footer: 'page',
  colour: 'sand',
  language: 'English',
  goalOn: false,
  goalMinutes: 30,
  libraryView: 'grid',
  librarySort: 'recent',
}
const KEY = 'folio-preferences'
let saving: ReturnType<typeof setTimeout> | undefined

function stored(): Partial<Preferences> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '{}')
  } catch {
    return {}
  }
}

export const usePreferences = create<Preferences>(() => ({ ...DEFAULTS, ...stored() }))

export function setPreferences(change: Partial<Preferences>): void {
  usePreferences.setState(change)
  const all = usePreferences.getState()
  localStorage.setItem(KEY, JSON.stringify(all))
  clearTimeout(saving)
  saving = setTimeout(() => {
    // Saved to the account for the next device. This device already has its own copy.
    api('/api/account', { method: 'PATCH', body: { preferences: all } }).catch(() => undefined)
  }, 1500)
}

/** A new device starts from the account. A device with its own settings keeps them. */
export function adoptAccountPreferences(fromAccount: Record<string, unknown>): void {
  if (localStorage.getItem(KEY) || !Object.keys(fromAccount).length) return
  const known = Object.fromEntries(Object.entries(fromAccount).filter(([key]) => key in DEFAULTS))
  usePreferences.setState(known)
  localStorage.setItem(KEY, JSON.stringify(usePreferences.getState()))
}

export function applyTheme(theme: Preferences['theme']): void {
  document.documentElement.dataset.theme = theme
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', THEMES[theme].colour)
}
