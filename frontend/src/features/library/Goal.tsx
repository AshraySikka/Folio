import { useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api'
import { usePreferences } from '../../lib/preferences'

interface Stats {
  days: { date: string; seconds: number }[]
}

/** Off unless the reader asks for it in Settings. */
export function Goal() {
  const { goalOn, goalMinutes } = usePreferences()
  const { data } = useQuery({ queryKey: ['stats'], queryFn: () => api<Stats>('/api/stats'), enabled: goalOn, staleTime: 60_000 })
  if (!goalOn || !data) return null
  const today = new Date().toISOString().slice(0, 10)
  const minutes = Math.round((data.days.find((d) => d.date === today)?.seconds ?? 0) / 60)
  return (
    <p className="mt-6 text-soft">
      {minutes >= goalMinutes ? `You have read ${minutes} minutes today. Your goal was ${goalMinutes}.` : `${minutes} of ${goalMinutes} minutes read today.`}
    </p>
  )
}
