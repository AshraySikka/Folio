import { useEffect, useMemo, useState } from 'react'
import { FONTS, usePreferences } from '../../lib/preferences'
import { frameFor, type Frame } from './pages'

function readInsets(): { insetTop: number; insetBottom: number } {
  const probe = document.createElement('div')
  probe.style.cssText = 'position:fixed;visibility:hidden;padding-top:env(safe-area-inset-top);padding-bottom:env(safe-area-inset-bottom)'
  document.body.append(probe)
  const style = getComputedStyle(probe)
  const insets = { insetTop: Number.parseFloat(style.paddingTop) || 0, insetBottom: Number.parseFloat(style.paddingBottom) || 0 }
  probe.remove()
  return insets
}

export function useScreen() {
  const measure = () => ({ width: window.innerWidth, height: window.innerHeight, ...readInsets() })
  const [screen, setScreen] = useState(measure)
  useEffect(() => {
    const update = () =>
      setScreen((old) => {
        const next = measure()
        // The on screen keyboard shrinks the window. That must not repaginate the book.
        const typing = document.activeElement?.matches('input, textarea') && next.width === old.width
        return typing || (next.width === old.width && next.height === old.height) ? old : next
      })
    window.addEventListener('resize', update)
    window.addEventListener('orientationchange', update)
    return () => {
      window.removeEventListener('resize', update)
      window.removeEventListener('orientationchange', update)
    }
  }, [])
  return screen
}

export function useTypography() {
  const p = usePreferences()
  return useMemo(
    () => ({
      fontFamily: FONTS[p.font].css,
      fontSize: `${p.size}px`,
      fontWeight: p.weight,
      lineHeight: p.leading,
      textAlign: p.justify ? ('justify' as const) : ('left' as const),
      hyphens: p.hyphens ? ('auto' as const) : ('manual' as const),
      WebkitHyphens: p.hyphens ? ('auto' as const) : ('manual' as const),
    }),
    [p.font, p.size, p.weight, p.leading, p.justify, p.hyphens],
  )
}

export function useFrame(screen: ReturnType<typeof useScreen>): Frame {
  const { size, margin, columns } = usePreferences()
  return useMemo(() => frameFor(screen, size, margin, columns), [screen, size, margin, columns])
}
