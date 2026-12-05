// The month plan's Projects block: projects paid from the main wallet, one line each for its monthly
// amount, paid from income after the bills in project priority order. (Projects on the savings plan
// have no line here: they take a share of the savings from each payment.)
import { fmt, money, ccy } from './api'
import type { Meta, MonthDetail } from './api'
import { ShowSwitch, useShowCurrency } from './ShowCurrency'
import { Card } from './ui'

const GRID = 'grid grid-cols-[minmax(140px,1fr)_100px_100px_92px] items-center gap-2'

export function ProjectPlan(props: { month: MonthDetail; meta: Meta; rate: number }) {
  const { month, meta, rate } = props
  const { show, setShow, cur, conv } = useShowCurrency('project-plan-currency', rate)
  const sections = new Set(meta.locations.flatMap((l) => l.groups.filter((g) => g.is_project).map((g) => g.id)))
  const lines = month.lines.filter((l) => sections.has(l.group_id)).sort((a, b) => a.sort_order - b.sort_order)
  if (lines.length === 0)
    return (
      <Card className="p-5 text-sm text-slate-600">
        No project is paid from your main wallet this month. Under Projects, set a project's "Funded by" to Main wallet,
        give it a monthly amount and make it Active. Projects on the savings plan get their share of the savings instead.
      </Card>
    )

  const funded = (id: number) => Number(month.actuals[id]?.actual ?? 0)
  const waiting = (id: number) => Number(month.actuals[id]?.set_aside_to_send ?? 0)

  const totals = new Map<string, { budget: number; funded: number }>()
  for (const l of lines) {
    const code = cur(l.currency_code)
    const t = totals.get(code) ?? { budget: 0, funded: 0 }
    t.budget += conv(Number(l.planned), l.currency_code)
    t.funded += conv(funded(l.id), l.currency_code)
    totals.set(code, t)
  }

  return (
    <section>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 border-b-2 border-brand-700 pb-1">
        <h2 className="text-lg font-bold text-brand-900">Projects from the main wallet</h2>
        <p className="num text-sm font-semibold text-brand-800">
          {[...totals].map(([code, t], i) => (
            <span key={code}>
              {i > 0 && <span className="font-normal text-slate-400"> · </span>}
              {fmt(t.funded)} <span className="font-normal text-slate-500">funded of</span> {money(t.budget, code)}
            </span>
          ))}
        </p>
      </div>
      <Card className="overflow-x-auto">
        <div className="min-w-[520px]">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-t-xl bg-brand-50 px-4 py-2">
            <p className="text-xs text-slate-600">Paid from your income after the bills, in project priority order.</p>
            <ShowSwitch show={show} onChange={setShow} />
          </div>
          <div className={GRID + ' border-b border-slate-200 px-4 py-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500'}>
            <span>Project</span>
            <span className="text-right">This month</span>
            <span className="text-right">Funded</span>
            <span className="text-right">Still to fund</span>
          </div>
          {lines.map((l) => {
            const code = cur(l.currency_code)
            const budget = conv(Number(l.planned), l.currency_code)
            const got = conv(funded(l.id), l.currency_code)
            const aside = conv(waiting(l.id), l.currency_code)
            return (
              <div key={l.id} className={GRID + ' border-b border-slate-100 px-4 py-2 text-sm last:border-b-0'}>
                <div className="min-w-0">
                  <p className="font-medium text-brand-900">
                    {l.name} <span className="text-xs font-normal text-slate-500">{ccy(l.currency_code)}</span>
                  </p>
                  <p className="truncate text-xs text-slate-500">{l.note}</p>
                </div>
                <span className="num text-right">
                  {code !== l.currency_code && <span className="text-slate-400">≈ </span>}
                  {money(budget, code)}
                </span>
                <span className="num text-right">
                  {fmt(got)}
                  {aside > 0 && <span className="block text-[11px] text-slate-500">+ {fmt(aside)} set aside to send</span>}
                </span>
                <span className={'num text-right ' + (budget - got > 0 ? 'font-semibold text-brand-900' : 'text-leaf-dark')}>
                  {budget - got > 0 ? fmt(budget - got) : 'Done'}
                </span>
              </div>
            )
          })}
          <p className="rounded-b-xl px-4 py-2 text-xs text-slate-500">
            Change a project's monthly amount, dates or funding under Projects; its line here follows. Each line counts
            with the location that uses its currency.
            {show !== 'own' && ` Converted at this month's rate, 1 ${ccy('NTD')} = ${rate} ${ccy('KES')}.`}
          </p>
        </div>
      </Card>
    </section>
  )
}
