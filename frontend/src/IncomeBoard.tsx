// The plan by income: one coloured box per income, with the sections (and single lines) it pays.
// Drag a section, or a line, into another income's box to change who pays it.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, ccy, fmt, money } from './api'
import type { Group, Line, Meta, MonthDetail } from './api'
import { incomeColor } from './incomeColors'

type Run = (action: () => Promise<unknown>) => Promise<void>

export function IncomeBoard(props: {
  month: MonthDetail
  meta: Meta
  sources: { id: number; name: string }[]
  locked: boolean
  run: Run
}) {
  const { month, meta, sources, locked, run } = props
  const income = useQuery({ queryKey: ['income', month.id], queryFn: () => api.income(month.id) })
  const [dragging, setDragging] = useState<string | null>(null)
  const [over, setOver] = useState<number | 'none' | null>(null)
  const [openGroups, setOpenGroups] = useState<Set<number>>(new Set())

  const sections: (Group & { location: string; currency: string })[] = meta.locations.flatMap((l) =>
    l.groups.filter((g) => !g.is_chama && !g.is_project).map((g) => ({ ...g, location: l.name, currency: l.default_currency })),
  )
  const kept = new Set(meta.locations.flatMap((l) => l.groups.filter((g) => g.is_chama || g.is_project).map((g) => g.id)))
  const byId = new Map(sections.map((g) => [g.id, g]))
  const linesOf = (groupId: number) => month.lines.filter((l) => l.group_id === groupId)
  const carry = new Map((income.data?.carry ?? []).map((c) => [c.source_id, c]))
  const covered = new Map((income.data?.bills ?? []).map((b) => [b.id, Number(b.covered)]))
  const toggleGroup = (id: number) =>
    setOpenGroups((s) => {
      const n = new Set(s)
      if (!n.delete(id)) n.add(id)
      return n
    })

  /** Who pays a line: its own choice, else its section's. */
  const payerOf = (l: Line) => l.paid_by_source_id ?? byId.get(l.group_id)?.paid_by_source_id ?? null

  function drop(target: number | null) {
    const key = dragging
    setDragging(null)
    setOver(null)
    if (!key || locked) return
    const [kind, raw] = key.split(':')
    const id = Number(raw)
    if (kind === 'g') {
      if (byId.get(id)?.paid_by_source_id === target) return
      void run(() => api.updateGroup(id, { paid_by_source_id: target }))
    } else {
      const line = month.lines.find((l) => l.id === id)
      if (!line || payerOf(line) === target) return
      // dropped where its section is paid: it follows the section again
      const follows = byId.get(line.group_id)?.paid_by_source_id === target
      void run(() => api.updateLine(id, { paid_by_source_id: follows ? null : target }))
    }
  }

  const dragProps = (key: string) =>
    locked
      ? {}
      : {
          draggable: true,
          onDragStart: (e: React.DragEvent) => {
            e.stopPropagation()
            setDragging(key)
            e.dataTransfer.effectAllowed = 'move'
            e.dataTransfer.setData('text/plain', key)
          },
          onDragEnd: () => {
            setDragging(null)
            setOver(null)
          },
        }

  const total = (lines: Line[], currency: string) =>
    lines.reduce((t, l) => {
      const p = Number(l.planned)
      const rate = Number(month.fx_rate_ntd_kes)
      return t + (l.currency_code === currency ? p : l.currency_code === 'NTD' ? p * rate : p / rate)
    }, 0)

  const boxes: { id: number | null; name: string }[] = [...sources, { id: null, name: 'No income yet' }]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-600">
          {locked
            ? 'Who pays each section this month. Click a section to see its lines.'
            : 'Click a section to see its lines. Drag a section, or one of its lines, into another income to change who pays it.'}
        </p>
        <span className="flex gap-2 text-sm font-semibold text-brand-700">
          <button type="button" className="hover:underline" onClick={() => setOpenGroups(new Set(sections.map((g) => g.id)))}>
            Open all
          </button>
          <button type="button" className="hover:underline" onClick={() => setOpenGroups(new Set())}>
            Close all
          </button>
        </span>
      </div>
      {boxes.map((box) => {
        const color = incomeColor(box.id, sources)
        const mine = sections.filter((g) => g.paid_by_source_id === box.id)
        // lines paid by this income although their section is paid by another (or by none)
        const strays = month.lines.filter(
          (l) => !kept.has(l.group_id) && l.paid_by_source_id !== null && l.paid_by_source_id === box.id &&
            byId.get(l.group_id)?.paid_by_source_id !== box.id,
        )
        const keptHere = month.lines.filter((l) => kept.has(l.group_id) && (l.paid_by_source_id ?? null) === box.id)
        const c = box.id !== null ? carry.get(box.id) : undefined
        const empty = mine.length === 0 && strays.length === 0 && keptHere.length === 0
        if (box.id === null && empty && dragging === null) return null
        const target = over === (box.id ?? 'none') && dragging !== null
        return (
          <section
            key={box.id ?? 'none'}
            onDragOver={(e) => {
              if (!dragging) return
              e.preventDefault()
              if (over !== (box.id ?? 'none')) setOver(box.id ?? 'none')
            }}
            onDrop={(e) => {
              e.preventDefault()
              drop(box.id)
            }}
            className={'rounded-2xl border p-3 transition ' + color.box + (target ? ' ring-2 ring-brand-500 ring-offset-2' : '')}
          >
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-1 pb-2">
              <span className={'h-3 w-3 self-center rounded-full ' + color.dot} />
              <h3 className={'text-base font-bold ' + color.head}>{box.name}</h3>
              {c && (
                <span className="num text-sm text-slate-600">
                  expects {money(c.expected, c.currency_code)} · saves {fmt(c.saving)} · bills {fmt(c.bills)} ·{' '}
                  <strong className={Number(c.spare) < 0 ? 'text-red-700' : 'text-brand-900'}>
                    {Number(c.spare) < 0 ? `short ${fmt(-Number(c.spare))}` : `${fmt(c.spare)} spare`}
                  </strong>
                </span>
              )}
              {box.id === null && <span className="text-sm text-amber-900">No payment pays these until you move them to an income.</span>}
            </div>

            <div className="grid gap-2 sm:grid-cols-2">
              {mine.map((g) => {
                const lines = linesOf(g.id)
                const elsewhere = lines.filter((l) => l.paid_by_source_id !== null && l.paid_by_source_id !== box.id)
                const here = lines.filter((l) => !elsewhere.includes(l))
                const isOpen = openGroups.has(g.id)
                const paid = here.reduce((t, l) => {
                  const got = Math.min(covered.get(l.id) ?? 0, Number(l.planned))
                  const rate = Number(month.fx_rate_ntd_kes)
                  return t + (l.currency_code === g.currency ? got : l.currency_code === 'NTD' ? got * rate : got / rate)
                }, 0)
                return (
                  <div
                    key={g.id}
                    {...dragProps(`g:${g.id}`)}
                    role="button"
                    tabIndex={0}
                    aria-expanded={isOpen}
                    onClick={() => toggleGroup(g.id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        toggleGroup(g.id)
                      }
                    }}
                    className={
                      'rounded-xl border border-slate-200 bg-white px-3 py-2 shadow-sm outline-none transition hover:border-brand-300 focus-visible:ring-2 focus-visible:ring-brand-300 ' +
                      (isOpen ? 'sm:col-span-2 ' : '') +
                      (locked ? 'cursor-pointer ' : 'cursor-grab active:cursor-grabbing ') +
                      (dragging === `g:${g.id}` ? 'opacity-40' : '')
                    }
                  >
                    <div className="flex items-center gap-2">
                      <span className={'text-xs text-brand-700 transition-transform ' + (isOpen ? 'rotate-90' : '')} aria-hidden>
                        ▶
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="font-semibold text-brand-900">{g.name}</span>{' '}
                        <span className="text-xs text-slate-500">
                          {g.location} · {here.length} line{here.length === 1 ? '' : 's'}
                          {elsewhere.length > 0 && ` · ${elsewhere.length} paid by another`}
                        </span>
                      </span>
                      <span className="num text-sm font-semibold text-brand-900">{money(total(here, g.currency), g.currency)}</span>
                      {!locked && <span className="select-none text-lg leading-none text-slate-400" title="Drag to another income">⠿</span>}
                    </div>
                    {isOpen && (
                      <div className="mt-2 border-t border-slate-100 pt-1" onClick={(e) => e.stopPropagation()}>
                        <div className="grid grid-cols-[minmax(0,1fr)_auto_auto] gap-x-4 px-1 py-1 text-xs font-semibold uppercase tracking-wide text-slate-400">
                          <span>Line</span>
                          <span className="text-right">Budget</span>
                          <span className="text-right">Paid so far</span>
                        </div>
                        {lines.map((l) => {
                          const got = Math.min(covered.get(l.id) ?? 0, Number(l.planned))
                          const other = elsewhere.includes(l)
                          return (
                            <div
                              key={l.id}
                              {...dragProps(`l:${l.id}`)}
                              className={
                                'grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-4 rounded px-1 py-1 text-sm ' +
                                (locked ? '' : 'cursor-grab hover:bg-slate-50 ') +
                                (other ? 'text-slate-400 ' : '') +
                                (dragging === `l:${l.id}` ? 'opacity-40' : '')
                              }
                            >
                              <span className="flex min-w-0 items-center gap-2">
                                {!locked && <span className="select-none text-slate-300">⠿</span>}
                                <span className="truncate">{l.name}</span>
                                {other && (
                                  <span className={'shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ' + incomeColor(l.paid_by_source_id, sources).chip}>
                                    {sources.find((x) => x.id === l.paid_by_source_id)?.name}
                                  </span>
                                )}
                              </span>
                              <span className="num text-right">{money(l.planned, l.currency_code)}</span>
                              <span className={'num text-right ' + (got >= Number(l.planned) && got > 0 ? 'text-leaf-dark' : 'text-slate-600')}>
                                {fmt(got)}
                              </span>
                            </div>
                          )
                        })}
                        <div className="num mt-1 grid grid-cols-[minmax(0,1fr)_auto_auto] gap-x-4 border-t border-slate-100 px-1 pt-1 text-sm font-semibold text-brand-900">
                          <span>Total paid by {box.name === 'No income yet' ? 'no income' : box.name}</span>
                          <span className="text-right">{money(total(here, g.currency), g.currency)}</span>
                          <span className="text-right">{money(paid, g.currency)}</span>
                        </div>
                      </div>
                    )}
                  </div>
                )
              })}

              {strays.map((l) => (
                <div
                  key={l.id}
                  {...dragProps(`l:${l.id}`)}
                  className={
                    'flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm shadow-sm ' +
                    (locked ? '' : 'cursor-grab active:cursor-grabbing ') +
                    (dragging === `l:${l.id}` ? 'opacity-40' : '')
                  }
                >
                  {!locked && <span className="select-none text-lg leading-none text-slate-400">⠿</span>}
                  <span className="min-w-0 flex-1">
                    <span className="font-medium text-brand-900">{l.name}</span>{' '}
                    <span className="text-xs text-slate-500">line from {byId.get(l.group_id)?.name}</span>
                  </span>
                  <span className="num text-sm font-semibold text-brand-900">{money(l.planned, l.currency_code)}</span>
                </div>
              ))}

              {keptHere.map((l) => (
                <div key={l.id} className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white/70 px-3 py-2 text-sm">
                  <span className="min-w-0 flex-1">
                    <span className="font-medium text-brand-900">{l.name}</span>{' '}
                    <span className="text-xs text-slate-500">
                      {l.chama_id ? 'chama' : 'wallet project'} · change under Projects
                    </span>
                  </span>
                  <span className="num text-sm text-slate-600">{money(l.planned, l.currency_code)}</span>
                </div>
              ))}

              {empty && (
                <p className="rounded-xl border border-dashed border-slate-300 px-3 py-3 text-center text-sm text-slate-500 sm:col-span-2">
                  {dragging ? `Drop here: ${box.name} pays it` : 'Nothing given to this income yet.'}
                </p>
              )}
            </div>
          </section>
        )
      })}
      <p className="text-xs text-slate-500">
        Amounts are this month's budget, in {ccy('NTD')} or {ccy('KES')} as planned. Chamas and wallet projects are given
        to an income in their own settings.
      </p>
    </div>
  )
}
