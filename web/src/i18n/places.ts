// Place names on a Kannada, Telugu or Hindi screen. The server keeps every yard and village under its Agmarknet (Latin) name, which
// is also the value sent back in a form; only what is shown changes. The table holds the fixed set the prototype
// knows: the 7 sign-up mandis, the other yards on the price screens, and the seeded sample farmers' villages. A
// village a person types himself is shown as he typed it. The Telugu and Hindi tables are in placesTeHi.ts. The
// spellings are model-written and not checked by a native reader, like the other strings.
import { PLACES_HI, PLACES_TE } from './placesTeHi'

const KN: Record<string, string> = {
  // sign-up mandis (bele.geo.MANDIS)
  Davangere: 'ದಾವಣಗೆರೆ', Harihara: 'ಹರಿಹರ', Honnali: 'ಹೊನ್ನಾಳಿ', Shimoga: 'ಶಿವಮೊಗ್ಗ', Shikaripura: 'ಶಿಕಾರಿಪುರ',
  'H.B. Halli': 'ಹಗರಿಬೊಮ್ಮನಹಳ್ಳಿ', 'Harappana Halli': 'ಹರಪನಹಳ್ಳಿ',
  // the other yards on the price screens (bele.market)
  Bangalore: 'ಬೆಂಗಳೂರು', 'Hubli (Amaragol)': 'ಹುಬ್ಬಳ್ಳಿ (ಅಮರಗೋಳ)', Gadag: 'ಗದಗ', Haveri: 'ಹಾವೇರಿ', Ranebennur: 'ರಾಣೆಬೆನ್ನೂರು',
  Chitradurga: 'ಚಿತ್ರದುರ್ಗ', Bellary: 'ಬಳ್ಳಾರಿ', 'Mysore (Bandipalya)': 'ಮೈಸೂರು (ಬಂಡಿಪಾಳ್ಯ)', Kottur: 'ಕೊಟ್ಟೂರು',
  Hirekerur: 'ಹಿರೇಕೆರೂರು', Hanagal: 'ಹಾನಗಲ್',
  // the sample farmers' villages (bele/seed.py)
  Mayakonda: 'ಮಾಯಕೊಂಡ', Kondajji: 'ಕೊಂಡಜ್ಜಿ', Kunkuva: 'ಕುಂಕುವ', Hadadi: 'ಹದಡಿ', Arasikere: 'ಅರಸೀಕೆರೆ', Anagodu: 'ಆನಗೋಡು',
  Holalur: 'ಹೊಳಲೂರು', Nyamathi: 'ನ್ಯಾಮತಿ', Kakkaragolla: 'ಕಕ್ಕರಗೊಳ್ಳ', Malebennur: 'ಮಲೇಬೆನ್ನೂರು', Bhanuvalli: 'ಭಾನುವಳ್ಳಿ',
  Shyagale: 'ಶ್ಯಾಗಲೆ', Kurki: 'ಕುರ್ಕಿ', Belludi: 'ಬೆಳ್ಳೂಡಿ', Sasvehalli: 'ಸಾಸ್ವೆಹಳ್ಳಿ', Ayanur: 'ಆಯನೂರು',
  Shiralakoppa: 'ಶಿರಾಳಕೊಪ್ಪ', Hampasagara: 'ಹಂಪಸಾಗರ', Telagi: 'ತೆಲಗಿ',
}

const T: Record<string, Record<string, string>> = { kn: KN, te: PLACES_TE, hi: PLACES_HI }

/** A yard or village as shown on a screen in `lang`: its name in that script when the table has it,
 * otherwise the name as the server sent it. Never use the result as a value to send back. */
export const place = (lang: string, name: string | null | undefined): string => {
  const s = String(name ?? '')
  return T[lang]?.[s] ?? s
}

/** the {placeholders} that carry a place name on the role screens: {mandi}, {near}, {village}, {of} */
const PLACE_VARS = ['mandi', 'near', 'village', 'of'] as const
/** the same values with their place names in `lang` (a figure or an unknown name passes through untouched) */
export function placesIn<V extends Record<string, string | number>>(lang: string, v: V | undefined): V | undefined {
  const table = T[lang]
  if (!v || !table) return v
  let out: Record<string, string | number> | null = null
  for (const k of PLACE_VARS) {
    const x = v[k]
    if (typeof x === 'string' && x in table) (out ??= { ...v })[k] = table[x]
  }
  return (out as V | null) ?? v
}
