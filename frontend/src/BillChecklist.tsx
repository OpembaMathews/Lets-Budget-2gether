// The bills one payment pays. Only ticked bills are paid; a new payment starts with its own income's
// bills ticked. Bills no income pays can be ticked here too, and so can another income's.
import { useState } from 'react'
import { api, fmt, money } from './api'
import type { Arrival, Bill, IncomeView } from './api'
import type { Run } from './hooks'

export function BillChecklist(props: { arrival: Arrival; view: IncomeView; run: Run; locked: boolean }) {
  const { arrival, view, run, locked } = props
  const [showOthers, setShowOthers] = useState(false)
  const ticked = new Set(arrival.paid_line_ids)
  const fromThis = new Map<number, number>()
  for (const a of arrival.allocations)
    if (a.budget_line_id !== null && a.line_amount !== null)
      fromThis.set(a.budget_line_id, (fromThis.get(a.budget_line_id) ?? 0) + Number(a.line_amount))

  const wanted = (b: Bill) => Number(b.planned) > 0 || ticked.has(b.id)
  const mine = view.bills.filter((b) => b.paid_by_source_id === arrival.source_id && wanted(b))
  const nobody = view.bills.filter((b) => b.paid_by_source_id === null && wanted(b))
  const others = view.bills.filter((b) => b.paid_by_source_id !== null && b.paid_by_source_id !== arrival.source_id && wanted(b))
  const sourceName = (id: number | null) => view.sources.find((s) => s.id === id)?.name ?? ''

  function toggle(id: number) {
    const next = new Set(ticked)
    if (!next.delete(id)) next.add(id)
    void run(() => api.setPaidLines(arrival.id, [...next]))
  }

  const row = (b: Bill, other = false) => {
    const here = fromThis.get(b.id) ?? 0
    const byOthers = Number(b.covered) - here
    const needs = Math.max(0, Number(b.planned) - byOthers)
    return (
      <label
        key={b.id}
        className={'flex items-center gap-2 rounded-md px-2 py-1 text-sm ' + (locked ? '' : 'cursor-pointer hover:bg-slate-50')}
      >
        <input
          type="checkbox"
          className="accent-brand-700"
          checked={ticked.has(b.id)}
          disabled={locked}
          onChange={() => toggle(b.id)}
        />
        <span className="min-w-0 flex-1">
          <span className="font-medium text-brand-900">{b.name}</span>{' '}
          <span className="text-xs text-slate-500">
            {b.location_name} / {b.group_name}
            {other && ` · ${sourceName(b.paid_by_source_id)}'s`}
          </span>
        </span>
        <span className="num text-right text-xs">
          {here > 0 ? (
            <strong className="text-leaf-dark">{money(here, b.currency_code)} from this payment</strong>
          ) : needs > 0 ? (
            <span className="text-slate-600">needs {money(needs, b.currency_code)}</span>
          ) : (
            <span className="text-slate-400">already paid</span>
          )}
        </span>
      </label>
    )
  }

  const othersTicked = others.filter((b) => ticked.has(b.id))
  return (
    <div className="border-b border-slate-200 px-4 py-3">
      <p className="font-semibold text-brand-900">Bills this payment pays</p>
      <p className="mb-2 text-xs text-slate-500">
        Its savings come first. Then only the ticked bills are paid; whatever is left over is yours to save or give to a
        project on the Savings page.
      </p>
      <p className="mt-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{arrival.source_name}'s bills</p>
      {mine.length > 0 ? mine.map((b) => row(b)) : <p className="px-2 py-1 text-sm text-slate-500">None given to it yet.</p>}

      {nobody.length > 0 && (
        <>
          <p className="mt-2 text-xs font-semibold uppercase tracking-wide text-amber-800">No income pays these yet</p>
          {nobody.map((b) => row(b))}
        </>
      )}

      {others.length > 0 && (
        <>
          {(showOthers ? others : othersTicked).map((b) => row(b, true))}
          <button
            type="button"
            className="mt-1 px-2 text-xs font-semibold text-brand-700 hover:underline"
            onClick={() => setShowOthers((v) => !v)}
          >
            {showOthers ? 'Hide other incomes’ bills' : `Show other incomes’ bills (${others.length})`}
          </button>
        </>
      )}
      <p className="num mt-2 text-xs text-slate-600">
        From this payment: bills {fmt(
          arrival.allocations
            .filter((a) => a.kind === 'essential' || a.kind === 'flexible' || a.kind === 'project')
            .reduce((t, a) => t + Number(a.amount), 0),
        )}{' '}
        · saved {fmt(arrival.allocations.filter((a) => a.kind === 'savings').reduce((t, a) => t + Number(a.amount), 0))} · left over{' '}
        {fmt(arrival.allocations.filter((a) => a.kind === 'free' || a.kind === 'leftover').reduce((t, a) => t + Number(a.amount), 0))} (
        {arrival.currency_code})
      </p>
    </div>
  )
}
