// The month plan's Chamas block: every chama's rounds this month in one place, paid from income as
// essential bills. The amounts are fixed, so the block tracks rounds paid to the treasurer (ticked on
// the chama) instead of an actual. Amounts can be shown as paid, or all in NTD or all in KES.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, ccy, fmt, money } from './api'
import type { MonthDetail } from './api'
import { Card } from './ui'

type Show = 'own' | 'NTD' | 'KES'
const SHOW_KEY = 'chama-plan-currency'
const SHOW: { key: Show; label: string }[] = [
  { key: 'own', label: 'As paid' },
  { key: 'NTD', label: 'All in NTD' },
  { key: 'KES', label: 'All in KES' },
]
const GRID = 'grid grid-cols-[minmax(140px,1fr)_90px_100px_100px_92px] items-center gap-2'

export function ChamaPlan(props: { month: MonthDetail; rate: number }) {
  const { month, rate } = props
  const chamas = useQuery({ queryKey: ['chamas', month.id], queryFn: () => api.chamas(month.id) })
  const [show, setShow] = useState<Show>(() => {
    const saved = localStorage.getItem(SHOW_KEY)
    return saved === 'NTD' || saved === 'KES' ? saved : 'own'
  })
  const lines = month.lines.filter((l) => l.chama_id !== null).sort((a, b) => a.sort_order - b.sort_order)
  if (lines.length === 0)
    return (
      <Card className="p-5 text-sm text-slate-600">
        No chama rounds fall in this month. Add or change chamas under Projects → Chamas.
      </Card>
    )

  /** An amount in the chosen currency, at this month's rate. */
  const conv = (amount: number, from: string): number => {
    const to = show === 'own' ? from : show
    if (from === to) return amount
    return from === 'NTD' ? amount * rate : amount / rate
  }
  const cur = (from: string) => (show === 'own' ? from : show)

  // Rounds paid to the treasurer this month, from the chama itself
  const paidRounds = (chamaId: number) => {
    const c = chamas.data?.chamas.find((x) => x.id === chamaId)
    if (!c) return null
    const here = c.rounds.filter((r) => {
      const [y, m] = r.date.split('-').map(Number)
      return y === month.year && m === month.month
    })
    return { paid: here.filter((r) => r.paid).length, due: here.length }
  }

  /** Paid to the treasurer this month, in the line's own currency: its share of the budget per round paid. */
  const paidAmount = (l: (typeof lines)[number]) => {
    const r = paidRounds(l.chama_id as number)
    return r && r.due > 0 ? (Number(l.planned) * r.paid) / r.due : 0
  }

  const totals = new Map<string, { budget: number; paid: number }>()
  for (const l of lines) {
    const code = cur(l.currency_code)
    const t = totals.get(code) ?? { budget: 0, paid: 0 }
    t.budget += conv(Number(l.planned), l.currency_code)
    t.paid += conv(paidAmount(l), l.currency_code)
    totals.set(code, t)
  }

  return (
    <section>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 border-b-2 border-brand-700 pb-1">
        <h2 className="text-lg font-bold text-brand-900">Chamas</h2>
        <p className="num text-sm font-semibold text-brand-800">
          {[...totals].map(([code, t], i) => (
            <span key={code}>
              {i > 0 && <span className="font-normal text-slate-400"> · </span>}
              {fmt(t.paid)} <span className="font-normal text-slate-500">paid of</span> {money(t.budget, code)}
            </span>
          ))}
        </p>
      </div>
      <Card className="overflow-x-auto">
        <div className="min-w-[560px]">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-t-xl bg-brand-50 px-4 py-2">
            <p className="text-xs text-slate-600">Paid from your income as essential bills, before savings.</p>
            <div role="radiogroup" aria-label="Show amounts" className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
              {SHOW.map((s) => (
                <button
                  key={s.key}
                  type="button"
                  role="radio"
                  aria-checked={show === s.key}
                  onClick={() => {
                    setShow(s.key)
                    localStorage.setItem(SHOW_KEY, s.key)
                  }}
                  className={
                    'rounded-md px-2.5 py-1 text-xs font-semibold transition ' +
                    (show === s.key ? 'bg-brand-700 text-white' : 'text-brand-800 hover:bg-brand-50')
                  }
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>
          <div className={GRID + ' border-b border-slate-200 px-4 py-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500'}>
            <span>Chama</span>
            <span className="text-right">Rounds paid</span>
            <span className="text-right">Budget</span>
            <span className="text-right">Paid</span>
            <span className="text-right">Still to pay</span>
          </div>
          {lines.map((l) => {
            const code = cur(l.currency_code)
            const budget = conv(Number(l.planned), l.currency_code)
            const paid = conv(paidAmount(l), l.currency_code)
            const converted = code !== l.currency_code
            const rounds = paidRounds(l.chama_id as number)
            return (
              <div key={l.id} className={GRID + ' border-b border-slate-100 px-4 py-2 text-sm last:border-b-0'}>
                <div className="min-w-0">
                  <p className="font-medium text-brand-900">
                    {l.name} <span className="text-xs font-normal text-slate-500">{ccy(l.currency_code)}</span>
                  </p>
                  <p className="truncate text-xs text-slate-500" title={l.note ?? ''}>
                    {l.note}
                  </p>
                </div>
                <span
                  className={
                    'num text-right text-xs ' +
                    (rounds && rounds.paid === rounds.due ? 'font-semibold text-leaf-dark' : 'text-slate-600')
                  }
                >
                  {rounds ? `${rounds.paid} of ${rounds.due}` : ''}
                </span>
                <span className="num text-right">
                  {converted && <span className="text-slate-400">≈ </span>}
                  {money(budget, code)}
                </span>
                <span className="num text-right">{fmt(paid)}</span>
                <span className={'num text-right ' + (budget - paid > 0 ? 'font-semibold text-brand-900' : 'text-leaf-dark')}>
                  {budget - paid > 0 ? fmt(budget - paid) : 'Done'}
                </span>
              </div>
            )
          })}
          <p className="rounded-b-xl px-4 py-2 text-xs text-slate-500">
            Tick a round as paid under Projects → Chamas once you have paid the treasurer. Each chama counts with the
            location that uses its currency, and its rounds here follow any change to the chama.
            {show !== 'own' && ` Converted at this month's rate, 1 ${ccy('NTD')} = ${rate} ${ccy('KES')}.`}
          </p>
        </div>
      </Card>
    </section>
  )
}
