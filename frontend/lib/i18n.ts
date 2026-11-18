import { en, type MessageKey } from "./messages/en";

// All screen text goes through `t` (T3.9, A7). English only today: adding Spanish later is a second file with the same keys (`messages/es.ts`) and a locale choice here;
// no screen changes. `{name}` in a message is replaced by the value of that name; `{n}` with plural forms is written as two keys (`x.one`, `x.many`) and picked by `tn`.
// `npm run check:text` fails when a screen listed in `scripts/text-scope.json` has text written straight into it.

export type Locale = "en";
let locale: Locale = "en";
const catalogues: Record<Locale, Record<string, string>> = { en };

export const setLocale = (next: Locale) => { locale = next; };

export function t(key: MessageKey, vars?: Record<string, string | number>): string {
  const message = catalogues[locale][key] ?? en[key];
  if (message === undefined) return key;          // a missing key shows itself instead of breaking the screen
  return vars ? message.replace(/\{(\w+)\}/g, (whole, name) => (name in vars ? String(vars[name]) : whole)) : message;
}

/** A count with its noun: `tn("applications.items", 1)` uses `applications.items.one`, any other number `applications.items.many`. */
export function tn(base: "applications.items", n: number, vars?: Record<string, string | number>): string {
  return t(`${base}.${n === 1 ? "one" : "many"}` as MessageKey, { n, ...vars });
}
