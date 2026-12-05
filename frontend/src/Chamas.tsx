// Chamas (merry-go-rounds): each round every member pays the treasurer and one member receives it all.
// Kept simple on purpose: tick each round as paid, and mark your payout received when your turn comes.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, ccy, fmt, money, MONTH_NAMES } from './api'
import type { Chama, ChamaFrequency, Goal, Meta, MonthSummary } from './api'
import type { Run } from './hooks'
import { Button, Card, EditBox, Select } from './ui'

const box =
  'rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-100'
const label = 'mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-500'

const FREQUENCY: { value: ChamaFrequency; label: string }[] = [
  { value: 'weekly', label: 'Every week' },
  { value: 'every_2_weeks', label: 'Every 2 weeks' },
  { value: 'monthly', label: 'Every month' },
]
const FREQ_SHORT: Record<ChamaFrequency, string> = { weekly: 'weekly', every_2_weeks: 'every 2 weeks', monthly: 'monthly' }

/** The income sources, for "Paid by". */
function useIncomeOptions() {
  const q = useQuery({ queryKey: ['sources'], queryFn: api.sources })
  return [
    { value: '', label: 'No income yet (not paid until chosen)' },
    ...(q.data ?? []).filter((x) => x.active).map((x) => ({ value: String(x.id), label: x.name })),
  ]
}

const isOpen = (g: Goal) => g.status !== 'completed' && g.status !== 'cancelled'

function day(iso: string | null): string {
  if (!iso) return ''
  const [y, m, d] = iso.split('-').map(Number)
  return `${d} ${MONTH_NAMES[m - 1].slice(0, 3)} ${y}`
}

/** Why the member count and my turn do not fit together, if they do not. */
function turnProblem(count: number, turn: number): string | null {
  if (!Number.isInteger(count) || count < 2) return 'A chama needs at least 2 members.'
  if (!Number.isInteger(turn) || turn < 1 || turn > count) return `Your turn should be a round from 1 to ${count}.`
  return null
}

export default function Chamas(props: { month: MonthSummary; meta: Meta; goals: Goal[]; run: Run }) {
  const { month, meta, goals, run } = props
  const query = useQuery({ queryKey: ['chamas', month.id], queryFn: () => api.chamas(month.id) })
  const [adding, setAdding] = useState(false)
  const [showFinished, setShowFinished] = useState(false)

  const chamas = query.data?.chamas ?? []
  const running = chamas.filter((c) => !c.finished)
  const finished = chamas.filter((c) => c.finished)

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-brand-900">Chamas</h2>
          <p className="text-sm text-slate-600">
            Merry-go-rounds: pay the treasurer each round, and receive everyone's contribution on your turn.
          </p>
        </div>
        <Button variant="ghost" onClick={() => setAdding((a) => !a)}>
          {adding ? 'Close' : '+ New chama'}
        </Button>
      </div>

      {adding && <NewChama month={month} meta={meta} goals={goals} run={run} onDone={() => setAdding(false)} />}

      {query.isLoading && <p className="text-sm text-slate-500">Loading chamas…</p>}
      {!query.isLoading && running.length === 0 && !adding && (
        <Card className="p-4 text-sm text-slate-600">No chama yet. Add one to keep track of your rounds and your turn.</Card>
      )}
      {running.map((c) => (
        <ChamaCard key={c.id} chama={c} month={month} goals={goals} meta={meta} run={run} />
      ))}

      {finished.length > 0 && (
        <div className="space-y-3">
          <button type="button" className="text-sm font-semibold text-brand-700 hover:underline" onClick={() => setShowFinished((v) => !v)}>
            {showFinished ? 'Hide' : 'Show'} {finished.length} finished cycle{finished.length === 1 ? '' : 's'}
          </button>
          {showFinished && finished.map((c) => <ChamaCard key={c.id} chama={c} month={month} goals={goals} meta={meta} run={run} />)}
        </div>
      )}
    </section>
  )
}

function ChamaCard(props: { chama: Chama; month: MonthSummary; goals: Goal[]; meta: Meta; run: Run }) {
  const { chama: c, month, goals, meta, run } = props
  const [open, setOpen] = useState(false)
  const cur = c.currency_code
  const p = c.payout
  const total = Number(c.contribution) * c.rounds.length

  return (
    <Card className={c.finished ? 'opacity-80' : ''}>
      <div className="space-y-3 px-4 py-3">
        {/* What it is, and your turn */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-[200px] flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-brand-900">{c.name}</span>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-600">Cycle {c.cycle}</span>
              {c.finished && <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[11px] font-semibold text-slate-600">Finished</span>}
            </div>
            <p className="num mt-0.5 text-xs text-slate-600">
              {money(c.contribution, cur)} {FREQ_SHORT[c.frequency]} · {c.member_count} members · {day(c.start_date)} – {day(c.end_date)}
            </p>
          </div>
          <div className="text-right">
            <p className="num text-sm font-semibold text-brand-900">{money(p.amount, cur)}</p>
            <p className="text-[11px] text-slate-500">
              your turn: round {p.round}, {day(p.date)}
            </p>
            <span
              className={
                'mt-1 inline-block rounded px-1.5 py-0.5 text-[11px] font-semibold ' +
                (p.received ? 'bg-lime-100 text-lime-800' : 'bg-amber-100 text-amber-800')
              }
            >
              {p.received ? `Received ${day(p.received_on)}` : 'Not received yet'}
            </span>
          </div>
        </div>

        {/* Rounds: tap one to mark your contribution paid to the treasurer */}
        <div className="flex flex-wrap gap-1.5">
          {c.rounds.map((r) => (
            <button
              key={r.round}
              type="button"
              title={r.paid ? `Paid ${day(r.paid_on)}. Tap to undo.` : 'Tap when you have paid the treasurer for this round'}
              onClick={() => void run(() => api.setChamaRoundPaid(month.id, c.id, r.round, !r.paid))}
              className={
                'flex items-center gap-1.5 rounded-lg border px-2 py-1 text-left text-xs transition ' +
                (r.paid ? 'border-brand-300 bg-brand-50 text-brand-800 ' : 'border-slate-200 bg-white text-slate-600 hover:border-brand-300 ') +
                (r.is_me ? 'ring-2 ring-amber-300' : '')
              }
            >
              <span
                className={
                  'flex h-4 w-4 items-center justify-center rounded border text-[10px] ' +
                  (r.paid ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300')
                }
              >
                {r.paid ? '✓' : ''}
              </span>
              <span>
                <span className="font-semibold">
                  {r.round}
                  {r.is_me && ' · You'}
                </span>
                <span className="block text-[10px] text-slate-500">{day(r.date)}</span>
              </span>
            </button>
          ))}
        </div>

        {/* How far through the cycle: paid so far, and what is left to finish every round */}
        <div>
          <div className="h-2 overflow-hidden rounded-full bg-slate-200">
            <div className="h-full bg-brand-600" style={{ width: `${total > 0 ? (Number(c.paid_in) / total) * 100 : 0}%` }} />
          </div>
          <div className="num mt-1 flex flex-wrap justify-between gap-x-4 text-xs">
            <span className="text-slate-600">
              Paid {fmt(c.paid_in)} of {money(total, cur)} · {c.paid_count} of {c.rounds.length} rounds
            </span>
            <span className={c.rounds_left === 0 ? 'font-semibold text-leaf-dark' : 'font-semibold text-brand-900'}>
              {c.rounds_left === 0
                ? 'All rounds paid'
                : `${money(c.still_to_pay, cur)} left · ${c.rounds_left} round${c.rounds_left === 1 ? '' : 's'} to go, last ${day(c.end_date)}`}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
          <span className="num">
            {[
              c.next_due && !c.finished && `Next: round ${c.next_due.round}${c.next_due.is_me ? ' (yours)' : ''}, ${day(c.next_due.date)}`,
              Number(c.this_month.rounds) > 0 && `this month ${fmt(c.this_month.amount)}`,
            ]
              .filter(Boolean)
              .join(' · ')}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {!p.received ? (
              <Button onClick={() => void run(() => api.setChamaReceived(month.id, c.id, true))}>
                Mark payout received{p.goal_name ? ` → ${p.goal_name}` : ''}
              </Button>
            ) : (
              <button type="button" className="text-brand-700 hover:underline" onClick={() => void run(() => api.setChamaReceived(month.id, c.id, false))}>
                Undo received
              </button>
            )}
            <Button variant="ghost" onClick={() => setOpen((o) => !o)}>
              {open ? 'Close' : 'Edit'}
            </Button>
          </div>
        </div>
      </div>

      {open && <ChamaDetail chama={c} month={month} goals={goals} meta={meta} run={run} />}
    </Card>
  )
}

function ChamaDetail(props: { chama: Chama; month: MonthSummary; goals: Goal[]; meta: Meta; run: Run }) {
  const { chama: c, month, goals, meta, run } = props
  const save = (body: Parameters<typeof api.updateChama>[2]) => run(() => api.updateChama(month.id, c.id, body))
  const incomes = useIncomeOptions()
  const locked = c.payout.received // the amount, members and turn stay as they were once the payout is in

  return (
    <div className="space-y-4 border-t border-slate-200 bg-slate-50/60 px-4 py-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="col-span-2">
          <span className={label}>Name</span>
          <EditBox ariaLabel="Chama name" value={c.name} onCommit={(v) => save({ name: v })} className="border-slate-300 bg-white font-medium" />
        </div>
        <div>
          <span className={label}>Each round ({ccy(c.currency_code)})</span>
          <EditBox
            ariaLabel="Contribution"
            numeric
            disabled={locked}
            value={String(Number(c.contribution))}
            onCommit={(v) => save({ contribution: v })}
            className="border-slate-300 bg-white"
          />
        </div>
        <label>
          <span className={label}>How often</span>
          <Select ariaLabel="How often" className="w-full py-1.5" value={c.frequency} options={FREQUENCY} onChange={(v) => save({ frequency: v as ChamaFrequency })} />
        </label>
        <label>
          <span className={label}>First round</span>
          <input aria-label="First round" type="date" className={box + ' w-full'} value={c.start_date} onChange={(e) => e.target.value && save({ start_date: e.target.value })} />
        </label>
        <div>
          <span className={label}>Members</span>
          <EditBox
            ariaLabel="Members"
            numeric
            disabled={locked}
            value={String(c.member_count)}
            onCommit={(v) => save({ member_count: Number(v) })}
            className="border-slate-300 bg-white"
          />
        </div>
        <div>
          <span className={label}>My turn (round)</span>
          <EditBox
            ariaLabel="My turn"
            numeric
            disabled={locked}
            value={String(c.my_turn)}
            onCommit={(v) => save({ my_turn: Number(v) })}
            className="border-slate-300 bg-white"
          />
        </div>
        <label>
          <span className={label}>Currency</span>
          <Select
            ariaLabel="Currency"
            className="w-full py-1.5"
            disabled={locked}
            value={c.currency_code}
            options={meta.currencies.map((x) => ({ value: x.code, label: ccy(x.code) }))}
            onChange={(v) => save({ currency_code: v })}
          />
        </label>
        <label className="col-span-2">
          <span className={label}>Rounds paid by</span>
          <Select
            ariaLabel="Rounds paid by"
            className="w-full py-1.5"
            value={c.paid_by_source_id === null ? '' : String(c.paid_by_source_id)}
            options={incomes}
            onChange={(v) => save({ paid_by_source_id: v === '' ? null : Number(v) })}
          />
        </label>
        <label className="col-span-2">
          <span className={label}>My payout goes to</span>
          <Select
            ariaLabel="My payout goes to"
            className="w-full py-1.5"
            value={c.payout.goal_id === null ? '' : String(c.payout.goal_id)}
            options={[{ value: '', label: 'No project (just mark it received)' }, ...goals.filter((g) => isOpen(g) || g.id === c.payout.goal_id).map((g) => ({ value: String(g.id), label: g.name }))]}
            onChange={(v) => save({ payout_goal_id: v === '' ? null : Number(v) })}
          />
        </label>
      </div>

      {locked && <p className="text-xs text-slate-500">Your payout is marked received, so the amount, members and turn are kept as they were. You can still choose or change the project it went to; the money moves with it.</p>}

      <div className="flex flex-wrap justify-between gap-2">
        {!c.finished ? (
          <Button
            variant="ghost"
            title="Finish this cycle and start the next one with the same members and amount, which you can then change"
            onClick={() => void run(() => api.nextChamaCycle(month.id, c.id))}
          >
            Start next cycle
          </Button>
        ) : (
          <Button variant="ghost" onClick={() => void save({ finished: false })}>
            Reopen this cycle
          </Button>
        )}
        <Button
          variant="danger"
          onClick={() => {
            if (window.confirm(`Delete "${c.name}" (cycle ${c.cycle})? A payout already given to a project stays there.`))
              void run(() => api.deleteChama(month.id, c.id))
          }}
        >
          Delete
        </Button>
      </div>
    </div>
  )
}

function NewChama(props: { month: MonthSummary; meta: Meta; goals: Goal[]; run: Run; onDone: () => void }) {
  const { month, meta, goals, run, onDone } = props
  const [name, setName] = useState('')
  const [currency, setCurrency] = useState(meta.currencies.find((c) => c.code === 'NTD')?.code ?? meta.currencies[0]?.code ?? 'KES')
  const [contribution, setContribution] = useState('')
  const [frequency, setFrequency] = useState<ChamaFrequency>('monthly')
  const [start, setStart] = useState('')
  const [count, setCount] = useState('')
  const [turn, setTurn] = useState('')
  const [goalId, setGoalId] = useState('')
  const [payer, setPayer] = useState('')
  const incomes = useIncomeOptions()

  const problem = count === '' || turn === '' ? null : turnProblem(Number(count), Number(turn))
  const valid = name.trim() !== '' && Number(contribution) > 0 && start !== '' && count !== '' && turn !== '' && problem === null

  return (
    <Card className="border-2 border-brand-600 p-4">
      <h2 className="mb-3 font-semibold text-brand-900">New chama</h2>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <label className="col-span-2">
          <span className={label}>Name</span>
          <input aria-label="Name" className={box + ' w-full'} placeholder="e.g. Taiwan merry-go-round" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          <span className={label}>Each round</span>
          <input
            aria-label="Contribution"
            className={box + ' num w-full text-right'}
            inputMode="decimal"
            placeholder="2500"
            value={contribution}
            onChange={(e) => setContribution(e.target.value)}
          />
        </label>
        <label>
          <span className={label}>Currency</span>
          <Select
            ariaLabel="Currency"
            className="w-full py-1.5"
            value={currency}
            options={meta.currencies.map((c) => ({ value: c.code, label: ccy(c.code) }))}
            onChange={setCurrency}
          />
        </label>
        <label>
          <span className={label}>How often</span>
          <Select ariaLabel="How often" className="w-full py-1.5" value={frequency} options={FREQUENCY} onChange={(v) => setFrequency(v as ChamaFrequency)} />
        </label>
        <label>
          <span className={label}>First round</span>
          <input aria-label="First round" type="date" className={box + ' w-full'} value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label className="col-span-2">
          <span className={label}>Rounds paid by</span>
          <Select ariaLabel="Rounds paid by" className="w-full py-1.5" value={payer} options={incomes} onChange={setPayer} />
        </label>
        <label className="col-span-2">
          <span className={label}>My payout goes to</span>
          <Select
            ariaLabel="My payout goes to"
            className="w-full py-1.5"
            value={goalId}
            options={[{ value: '', label: 'Choose later' }, ...goals.filter(isOpen).map((g) => ({ value: String(g.id), label: g.name }))]}
            onChange={setGoalId}
          />
        </label>
        <label>
          <span className={label}>Members</span>
          <input aria-label="Members" className={box + ' num w-full text-right'} inputMode="numeric" placeholder="4" value={count} onChange={(e) => setCount(e.target.value)} />
        </label>
        <label>
          <span className={label}>My turn (round)</span>
          <input aria-label="My turn" className={box + ' num w-full text-right'} inputMode="numeric" placeholder="3" value={turn} onChange={(e) => setTurn(e.target.value)} />
        </label>
        <div className="col-span-2 self-center text-sm text-slate-600">
          {problem ? (
            <p className="text-amber-800">{problem}</p>
          ) : Number(contribution) > 0 && count !== '' && turn !== '' ? (
            <p>
              Your payout: <span className="num font-semibold text-brand-900">{money(Number(contribution) * Number(count), currency)}</span> in
              round {turn} of {count}.
            </p>
          ) : null}
        </div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone}>
          Cancel
        </Button>
        <Button
          disabled={!valid}
          onClick={() =>
            void run(() =>
              api.createChama(month.id, {
                name: name.trim(),
                currency_code: currency,
                contribution,
                frequency,
                start_date: start,
                member_count: Number(count),
                my_turn: Number(turn),
                payout_goal_id: goalId === '' ? null : Number(goalId),
                paid_by_source_id: payer === '' ? null : Number(payer),
              }),
            ).then((ok) => ok && onDone())
          }
        >
          Add
        </Button>
      </div>
    </Card>
  )
}
