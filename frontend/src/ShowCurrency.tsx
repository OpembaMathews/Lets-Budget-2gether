// Show a block's amounts as entered, or all in NTD or all in KES at the month's rate, to compare them.
import { useState } from 'react'

export type Show = 'own' | 'NTD' | 'KES'
const SHOW: { key: Show; label: string }[] = [
  { key: 'own', label: 'As paid' },
  { key: 'NTD', label: 'All in NTD' },
  { key: 'KES', label: 'All in KES' },
]

/** The chosen way of showing amounts, remembered under `storageKey`, and helpers to convert. */
export function useShowCurrency(storageKey: string, rate: number) {
  const [show, setShowState] = useState<Show>(() => {
    const saved = localStorage.getItem(storageKey)
    return saved === 'NTD' || saved === 'KES' ? saved : 'own'
  })
  const setShow = (next: Show) => {
    setShowState(next)
    localStorage.setItem(storageKey, next)
  }
  /** The currency an amount entered in `from` is shown in. */
  const cur = (from: string) => (show === 'own' ? from : show)
  /** An amount entered in `from`, in the chosen currency. */
  const conv = (amount: number, from: string): number => {
    const to = cur(from)
    if (from === to) return amount
    return from === 'NTD' ? amount * rate : amount / rate
  }
  return { show, setShow, cur, conv }
}

export function ShowSwitch(props: { show: Show; onChange: (show: Show) => void }) {
  return (
    <div role="radiogroup" aria-label="Show amounts" className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
      {SHOW.map((s) => (
        <button
          key={s.key}
          type="button"
          role="radio"
          aria-checked={props.show === s.key}
          onClick={() => props.onChange(s.key)}
          className={
            'rounded-md px-2.5 py-1 text-xs font-semibold transition ' +
            (props.show === s.key ? 'bg-brand-700 text-white' : 'text-brand-800 hover:bg-brand-50')
          }
        >
          {s.label}
        </button>
      ))}
    </div>
  )
}
