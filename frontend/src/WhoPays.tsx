// Who pays what: each income's savings and the bills it is given, against what it is expected to bring.
// Bills no income pays are listed, because no payment pays them until one is chosen.
import { useQuery } from '@tanstack/react-query'
import { api, fmt, money } from './api'
import { incomeColor } from './incomeColors'
import { Card } from './ui'

export function WhoPays(props: { monthId: number }) {
  const query = useQuery({ queryKey: ['income', props.monthId], queryFn: () => api.income(props.monthId) })
  if (!query.data) return null
  const { carry, bills } = query.data
  const unassigned = bills.filter((b) => b.paid_by_source_id === null && Number(b.planned) > 0)
  if (carry.length === 0) return null

  return (
    <Card className="p-4">
      <h2 className="font-semibold text-brand-900">Who pays what</h2>
      <p className="mb-2 text-xs text-slate-500">
        What each income is expected to bring, its savings, and the bills you gave it. Choose a section's income with
        "Paid by" below.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] text-sm">
          <thead>
            <tr className="text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <th className="py-1 font-semibold">Income</th>
              <th className="py-1 text-right font-semibold">Expected</th>
              <th className="py-1 text-right font-semibold">Savings</th>
              <th className="py-1 text-right font-semibold">Bills given</th>
              <th className="py-1 text-right font-semibold">Spare</th>
            </tr>
          </thead>
          <tbody className="num">
            {carry.map((c) => {
              const spare = Number(c.spare)
              return (
                <tr key={c.source_id} className="border-t border-slate-100">
                  <td className="py-1.5 font-medium text-brand-900">
                    <span
                      className={'mr-2 inline-block h-2.5 w-2.5 rounded-full ' + incomeColor(c.source_id, carry.map((x) => ({ id: x.source_id }))).dot}
                    />
                    {c.name}
                  </td>
                  <td className="py-1.5 text-right">{money(c.expected, c.currency_code)}</td>
                  <td className="py-1.5 text-right text-leaf-dark">{fmt(c.saving)}</td>
                  <td className="py-1.5 text-right">{fmt(c.bills)}</td>
                  <td className={'py-1.5 text-right font-semibold ' + (spare < 0 ? 'text-red-700' : 'text-brand-900')}>
                    {spare < 0 ? `short ${fmt(-spare)}` : fmt(spare)}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {unassigned.length > 0 && (
        <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          <strong>{unassigned.length}</strong> bill{unassigned.length === 1 ? ' has' : 's have'} no income to pay
          {unassigned.length === 1 ? ' it' : ' them'}: {unassigned.slice(0, 5).map((b) => b.name).join(', ')}
          {unassigned.length > 5 ? '…' : ''}. No payment pays them until you choose one, or tick them on a payment.
        </p>
      )}
    </Card>
  )
}
