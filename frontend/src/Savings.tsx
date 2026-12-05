// The savings wallet. One savings plan: the percentage set on each income source is taken from every
// payment before the bills. What a payment has left over can be saved too, or given to a project.
// Projects on the savings plan take their share of the wallet; the rest stays in it.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, fmt, money, MONTH_NAMES } from './api'
import type { MonthSummary, SavingsView } from './api'
import { useRun } from './hooks'
import type { Run } from './hooks'
import { Button, Card, Select } from './ui'

function day(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return `${d} ${MONTH_NAMES[m - 1].slice(0, 3)} ${y}`
}

/** Amounts in several currencies, one after the other. */
function Amounts(props: { values: Record<string, string>; empty?: string; className?: string }) {
  const entries = Object.entries(props.values).filter(([, v]) => Number(v) !== 0)
  if (entries.length === 0) return <span className={props.className}>{props.empty ?? '–'}</span>
  return (
    <span className={props.className}>
      {entries.map(([code, v], i) => (
        <span key={code}>
          {i > 0 && ' · '}
          {money(v, code)}
        </span>
      ))}
    </span>
  )
}

export default function Savings(props: { month: MonthSummary; onError: (m: string | null) => void }) {
  const { month, onError } = props
  const run = useRun(onError)
  const query = useQuery({ queryKey: ['savings', month.id], queryFn: () => api.savings(month.id) })
  if (query.isLoading) return <p className="text-slate-500">Loading your savings…</p>
  if (!query.data) return <p className="text-red-700">Could not load your savings.</p>
  const v = query.data
  const t = v.this_month
  // Still yours: savings not labelled for anything, plus what saving goals hold
  const yours: Record<string, string> = { ...v.wallet.kept }
  for (const [code, amount] of Object.entries(v.wallet.in_goals))
    yours[code] = String(Number(yours[code] ?? 0) + Number(amount))
  const savedThisMonth: Record<string, string> = { ...t.saved }
  for (const [code, amount] of Object.entries(t.leftover_saved))
    savedThisMonth[code] = String(Number(savedThisMonth[code] ?? 0) + Number(amount))

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-brand-900">Savings</h1>
        <p className="mt-1 text-sm text-slate-600">
          One savings plan: the percentage set on each income source is taken from every payment, before the bills.
          Chamas are not savings, they are paid as bills.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-xl bg-brand-800 p-4 text-white shadow-sm">
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-300">In your savings wallet</p>
          <p className="num mt-1 text-2xl font-bold">
            <Amounts values={yours} empty="Nothing yet" />
          </p>
          <p className="num text-sm text-brand-100">
            In saving goals <Amounts values={v.wallet.in_goals} empty="0" />
          </p>
          <p className="num text-sm text-brand-100">
            Not labelled <Amounts values={v.wallet.kept} empty="0" />
          </p>
          <p className="num text-sm text-brand-100">
            Spent on projects <Amounts values={v.wallet.to_projects} empty="0" />
          </p>
        </div>
        <Card className="p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Saved in {v.month?.label}</p>
          <p className="num mt-1 text-2xl font-bold text-brand-900">
            <Amounts values={savedThisMonth} empty="Nothing yet" />
          </p>
          {Object.keys(t.leftover_saved).length > 0 && (
            <p className="num text-sm text-slate-500">
              incl. leftovers <Amounts values={t.leftover_saved} />
            </p>
          )}
          {Object.keys(t.leftover_given).length > 0 && (
            <p className="num text-sm text-leaf-dark">
              + leftovers given to projects <Amounts values={t.leftover_given} />
            </p>
          )}
        </Card>
        <Card className="p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Left over, not decided</p>
          <p className="num mt-1 text-2xl font-bold text-brand-900">
            <Amounts values={t.free} empty="Nothing" />
          </p>
          <p className="text-sm text-slate-500">
            {Object.values(t.free).some((x) => Number(x) > 0)
              ? 'Save it or give it to a project below.'
              : 'Every payment so far is fully used.'}
          </p>
        </Card>
      </div>

      <section className="space-y-2">
        <h2 className="text-lg font-bold text-brand-900">From each payment</h2>
        {v.payments.length === 0 ? (
          <Card className="p-4 text-sm text-slate-600">No payments this month yet. Add one on the Income page.</Card>
        ) : (
          v.payments.map((p) => <PaymentRow key={p.arrival_id} p={p} suggestions={v.suggestions} run={run} />)
        )}
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-bold text-brand-900">Saving goals</h2>
        {v.envelopes.length === 0 ? (
          <Card className="p-4 text-sm text-slate-600">
            No saving goals yet. On Projects & goals, add one with the kind "Savings goal": an emergency fund, a school
            fees reserve. Its money stays yours, and you can take some out when you need it.
          </Card>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {v.envelopes.map((e) => {
              const pct = Number(e.target) > 0 ? Math.min(100, (Number(e.balance) / Number(e.target)) * 100) : 0
              return (
                <Card key={e.id} className="p-4">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="font-semibold text-brand-900">{e.name}</p>
                    {e.full ? (
                      <span className="rounded bg-lime-200 px-1.5 py-0.5 text-[11px] font-semibold text-lime-900">Full</span>
                    ) : (
                      e.monthly_amount && <span className="num text-xs text-slate-500">up to {money(e.monthly_amount, e.currency_code)} a month</span>
                    )}
                  </div>
                  <p className="num mt-1 text-xl font-bold text-brand-900">{money(e.balance, e.currency_code)}</p>
                  <div className="mt-1 h-2 overflow-hidden rounded-full bg-slate-200">
                    <div className={'h-full ' + (e.full ? 'bg-leaf' : 'bg-brand-600')} style={{ width: `${pct}%` }} />
                  </div>
                  <p className="num mt-1 text-xs text-slate-600">
                    of {money(e.target, e.currency_code)}
                    {e.target_months !== null && ` (${e.target_months} months of essentials)`}
                    {Number(e.withdrawn) > 0 && ` · ${fmt(e.withdrawn)} taken out so far`}
                  </p>
                  <p className="text-xs text-slate-500">{e.account_name ? `Kept in ${e.account_name}` : 'Where it is kept: not said'}</p>
                </Card>
              )
            })}
          </div>
        )}
        <p className="text-xs text-slate-500">
          A saving goal's money stays in your wallet. Take some out on Projects & goals when you need it; it then fills
          again in its priority place. A full goal takes nothing, so your savings go to the next one.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-bold text-brand-900">Projects on the savings plan</h2>
        {v.savings_plan_projects.length === 0 ? (
          <Card className="p-4 text-sm text-slate-600">
            No project takes from the savings wallet yet. On Projects & goals, set a project's "Funded by" to Savings plan
            and give it a monthly amount.
          </Card>
        ) : (
          <Card className="divide-y divide-slate-100">
            {v.savings_plan_projects.map((g) => {
              const got = v.shared.find((x) => x.id === g.id)
              return (
                <div key={g.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                  <span className="font-medium text-brand-900">{g.name}</span>
                  <span className="num text-slate-600">
                    {got ? <strong className="text-leaf-dark">{money(got.amount, g.currency_code)} this month</strong> : 'nothing this month'}
                    {' · '}
                    {g.monthly_amount ? `up to ${money(g.monthly_amount, g.currency_code)} a month` : 'no monthly amount set'}
                    {' · '}
                    {fmt(g.needed)} still needed
                  </span>
                </div>
              )
            })}
          </Card>
        )}
        <p className="text-xs text-slate-500">
          They take from the wallet in priority order, each up to its monthly amount. What they do not take stays in the
          wallet.
        </p>
      </section>
    </div>
  )
}

function PaymentRow(props: { p: SavingsView['payments'][number]; suggestions: SavingsView['suggestions']; run: Run }) {
  const { p, suggestions, run } = props
  const [goalId, setGoalId] = useState(suggestions[0] ? String(suggestions[0].id) : '')
  const cur = p.currency_code
  const left = Number(p.left_over)

  return (
    <Card className="px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-semibold text-brand-900">
          {p.source} <span className="text-sm font-normal text-slate-500">· {day(p.date)}</span>
        </p>
        <p className="num text-sm font-semibold text-brand-900">{money(p.amount, cur)}</p>
      </div>
      <div className="num mt-1 grid grid-cols-2 gap-x-4 gap-y-0.5 text-sm sm:grid-cols-4">
        <span>
          <span className="text-slate-500">Saved{p.save_percent ? ` (${Number(p.save_percent)}%)` : ''}: </span>
          <strong className="text-leaf-dark">{fmt(p.saved)}</strong>
        </span>
        <span>
          <span className="text-slate-500">Bills: </span>
          {fmt(p.bills)}
        </span>
        <span>
          <span className="text-slate-500">Wallet projects: </span>
          {fmt(p.projects)}
        </span>
        <span>
          <span className="text-slate-500">Left over: </span>
          <strong className={left > 0 && !p.leftover_to ? 'text-amber-800' : 'text-brand-900'}>{fmt(p.left_over)}</strong>
        </span>
      </div>

      {left > 0 && !p.leftover_to && (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm">
          <span className="text-amber-900" title="To pay a bill with it instead, tick the bill on this payment on the Income page">
            {money(left, cur)} is not used yet:
          </span>
          <Button onClick={() => void run(() => api.setLeftover(p.arrival_id, { to: 'savings' }))}>Add to savings</Button>
          {suggestions.length > 0 && (
            <>
              <span className="text-slate-500">or give it to</span>
              <Select
                ariaLabel="Project to give it to"
                className="py-1.5"
                value={goalId}
                options={suggestions.map((s, i) => ({
                  value: String(s.id),
                  label: `${s.name} (${i === 0 ? 'suggested: ' : ''}${s.reason})`,
                }))}
                onChange={setGoalId}
              />
              <Button
                variant="ghost"
                disabled={goalId === ''}
                onClick={() => void run(() => api.setLeftover(p.arrival_id, { to: 'project', goal_id: Number(goalId) }))}
              >
                Give
              </Button>
            </>
          )}
        </div>
      )}
      {p.leftover_to && (
        <p className="mt-2 text-sm text-slate-600">
          Left over {money(left, cur)}:{' '}
          <strong className="text-leaf-dark">
            {p.leftover_to === 'savings' ? 'added to savings' : `given to ${p.leftover_goal_name ?? 'a project'}`}
          </strong>{' '}
          ·{' '}
          <button
            type="button"
            className="text-brand-700 hover:underline"
            onClick={() => void run(() => api.setLeftover(p.arrival_id, { to: null }))}
          >
            Undo
          </button>
        </p>
      )}
    </Card>
  )
}
