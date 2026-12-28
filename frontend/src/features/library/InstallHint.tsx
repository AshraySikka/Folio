import { useState } from 'react'
import { Button } from '../../components/ui'

const KEY = 'folio-install-hint'

/** Only on an iPhone or iPad in Safari, where the browser bars can be removed this way. */
export function InstallHint() {
  const [hidden, setHidden] = useState(() => localStorage.getItem(KEY) === 'done')
  const apple = /iPad|iPhone/.test(navigator.userAgent) || (navigator.userAgent.includes('Mac') && navigator.maxTouchPoints > 1)
  const installed = matchMedia('(display-mode: standalone)').matches || ('standalone' in navigator && navigator.standalone === true)
  if (hidden || !apple || installed) return null
  return (
    <div className="mt-4 flex items-center gap-4 border-y border-line py-3">
      <p className="flex-1 leading-snug">For a full screen without browser bars, tap Share in Safari, then Add to Home Screen.</p>
      <Button onClick={() => { localStorage.setItem(KEY, 'done'); setHidden(true) }}>Done</Button>
    </div>
  )
}
