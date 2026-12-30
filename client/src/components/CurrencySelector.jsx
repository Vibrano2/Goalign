import { CURRENCY_NAMES, DISPLAY_CURRENCIES } from '../utils/fiat';

// Display-only fiat currency picker. The choice is owned by
// useDisplayCurrency (utils/fiat.js) and persisted there; this
// component only renders the select. `tone="dark"` is for the
// navy Home header, the default light tone for white cards.
export default function CurrencySelector({
  currency,
  onChange,
  tone = 'light',
  className = '',
}) {
  const dark = tone === 'dark';
  return (
    <label
      className={`inline-flex items-center gap-1.5 text-xs font-semibold ${
        dark ? 'text-palette-300' : 'text-secondary'
      } ${className}`}
    >
      <span className="sr-only">Display currency</span>
      <select
        aria-label="Display currency"
        value={currency}
        onChange={(e) => onChange(e.target.value)}
        className={`w-36 max-w-full truncate rounded-full px-2.5 py-1.5 text-xs font-bold focus:outline-none focus:ring-2 focus:ring-accent sm:w-auto ${
          dark
            ? 'bg-white/10 border border-white/20 text-white'
            : 'bg-white border border-palette-300 text-primary'
        }`}
      >
        {DISPLAY_CURRENCIES.map((code) => (
          <option key={code} value={code} className="text-primary">
            {code} · {CURRENCY_NAMES[code]}
          </option>
        ))}
      </select>
    </label>
  );
}
