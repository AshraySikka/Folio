/** Taps and swipes. Plain touch events, because iPadOS cancels pointer events too eagerly. */
import { useEffect, useRef } from 'react'

export type Zone = 'left' | 'middle' | 'right'
export interface GestureHandlers {
  tap: (zone: Zone, target: HTMLElement) => boolean
  swipe: (direction: 'left' | 'right') => void
}

const EDGE = 24
const SWIPE = 45
const TAP_TIME = 350

export function zoneAt(x: number, width: number): Zone {
  if (x < width * 0.3) return 'left'
  return x > width * 0.7 ? 'right' : 'middle'
}

export function isSwipe(dx: number, dy: number, startX: number, width: number): boolean {
  // The outer edge belongs to the system back gesture.
  if (startX < EDGE || startX > width - EDGE) return false
  return Math.abs(dx) > SWIPE && Math.abs(dx) > 1.5 * Math.abs(dy)
}

const hasSelection = () => !(window.getSelection()?.isCollapsed ?? true)

export function useGestures(surface: HTMLElement | null, handlers: GestureHandlers, swipes: boolean): void {
  const latest = useRef(handlers)
  latest.current = handlers
  useEffect(() => {
    if (!surface) return
    let start: { x: number; y: number; at: number; selected: boolean } | null = null

    const onStart = (event: TouchEvent) => {
      const touch = event.touches[0]
      start = event.touches.length === 1 ? { x: touch.clientX, y: touch.clientY, at: event.timeStamp, selected: hasSelection() } : null
    }
    const onEnd = (event: TouchEvent) => {
      if (!start || event.touches.length) return
      const { x, y, at, selected } = start
      start = null
      const touch = event.changedTouches[0]
      const [dx, dy] = [touch.clientX - x, touch.clientY - y]
      if (hasSelection()) return
      const width = window.innerWidth
      if (swipes && isSwipe(dx, dy, x, width)) {
        event.preventDefault()
        latest.current.swipe(dx < 0 ? 'left' : 'right')
      } else if (Math.hypot(dx, dy) < 10 && event.timeStamp - at < TAP_TIME) {
        // The tap that clears a selection should do only that.
        if (selected) return
        if (latest.current.tap(zoneAt(x, width), event.target as HTMLElement)) event.preventDefault()
      }
    }
    const onCancel = () => {
      start = null
    }
    let pressed: { x: number; y: number; selected: boolean } | null = null
    const onMouseDown = (event: MouseEvent) => {
      pressed = { x: event.clientX, y: event.clientY, selected: hasSelection() }
    }
    const onClick = (event: MouseEvent) => {
      const from = pressed
      pressed = null
      if (from && (from.selected || Math.hypot(event.clientX - from.x, event.clientY - from.y) > 6)) return
      if (hasSelection()) return
      if (latest.current.tap(zoneAt(event.clientX, window.innerWidth), event.target as HTMLElement)) event.preventDefault()
    }
    surface.addEventListener('touchstart', onStart, { passive: true })
    surface.addEventListener('touchend', onEnd, { passive: false })
    surface.addEventListener('touchcancel', onCancel)
    surface.addEventListener('mousedown', onMouseDown)
    surface.addEventListener('click', onClick)
    return () => {
      surface.removeEventListener('touchstart', onStart)
      surface.removeEventListener('touchend', onEnd)
      surface.removeEventListener('touchcancel', onCancel)
      surface.removeEventListener('mousedown', onMouseDown)
      surface.removeEventListener('click', onClick)
    }
  }, [surface, swipes])
}
