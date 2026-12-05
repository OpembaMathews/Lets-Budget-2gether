// One colour per income source, the same everywhere it is shown (Paid by chips, the By income board).

export interface IncomeColor {
  box: string
  head: string
  chip: string
  dot: string
}

const PALETTE: IncomeColor[] = [
  { box: 'border-sky-200 bg-sky-50', head: 'text-sky-800', chip: 'bg-sky-100 text-sky-800 ring-sky-300', dot: 'bg-sky-500' },
  { box: 'border-violet-200 bg-violet-50', head: 'text-violet-800', chip: 'bg-violet-100 text-violet-800 ring-violet-300', dot: 'bg-violet-500' },
  { box: 'border-emerald-200 bg-emerald-50', head: 'text-emerald-800', chip: 'bg-emerald-100 text-emerald-800 ring-emerald-300', dot: 'bg-emerald-500' },
  { box: 'border-orange-200 bg-orange-50', head: 'text-orange-800', chip: 'bg-orange-100 text-orange-800 ring-orange-300', dot: 'bg-orange-500' },
  { box: 'border-rose-200 bg-rose-50', head: 'text-rose-800', chip: 'bg-rose-100 text-rose-800 ring-rose-300', dot: 'bg-rose-500' },
  { box: 'border-teal-200 bg-teal-50', head: 'text-teal-800', chip: 'bg-teal-100 text-teal-800 ring-teal-300', dot: 'bg-teal-500' },
]

/** Bills no income pays yet. */
export const NO_INCOME: IncomeColor = {
  box: 'border-amber-300 border-dashed bg-amber-50/60',
  head: 'text-amber-900',
  chip: 'bg-amber-100 text-amber-900 ring-amber-300',
  dot: 'bg-amber-500',
}

/** The colour of an income, by its place in the list of sources. */
export function incomeColor(id: number | null, sources: { id: number }[]): IncomeColor {
  if (id === null) return NO_INCOME
  const i = sources.findIndex((s) => s.id === id)
  return i === -1 ? NO_INCOME : PALETTE[i % PALETTE.length]
}
