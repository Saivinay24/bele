// Place names for the Telugu and Hindi role screens: the same fixed set places.ts holds for Kannada (the 7 sign-up
// mandis, the other yards on the price screens, the seeded sample farmers' villages), keyed by the Agmarknet (Latin)
// name the server keeps. Shown only, never sent back. Model-written transliterations from the Kannada names, not
// checked by a native reader. Not wired yet: places.ts (the lookup, with the Kannada table) was being written by
// another hand when this was added. To use them there: `const T = { kn: KN, te: PLACES_TE, hi: PLACES_HI }`, then
// `T[lang]?.[name] ?? name` in place() and placesIn(). Until then a Telugu or Hindi screen shows the Latin name.
export const PLACES_TE: Record<string, string> = {
  // sign-up mandis
  Davangere: 'దావణగెరె', Harihara: 'హరిహర', Honnali: 'హొన్నాళి', Shimoga: 'శివమొగ్గ', Shikaripura: 'శికారిపుర',
  'H.B. Halli': 'హగరిబొమ్మనహళ్లి', 'Harappana Halli': 'హరపనహళ్లి',
  // the other yards on the price screens
  Bangalore: 'బెంగళూరు', 'Hubli (Amaragol)': 'హుబ్బళ్లి (అమరగోళ)', Gadag: 'గదగ్', Haveri: 'హావేరి', Ranebennur: 'రాణెబెన్నూరు',
  Chitradurga: 'చిత్రదుర్గ', Bellary: 'బళ్లారి', 'Mysore (Bandipalya)': 'మైసూరు (బండిపాళ్య)', Kottur: 'కొట్టూరు',
  Hirekerur: 'హిరేకెరూరు', Hanagal: 'హానగల్',
  // the sample farmers' villages
  Mayakonda: 'మాయకొండ', Kondajji: 'కొండజ్జి', Kunkuva: 'కుంకువ', Hadadi: 'హదడి', Arasikere: 'అరసీకెరె', Anagodu: 'ఆనగోడు',
  Holalur: 'హొళలూరు', Nyamathi: 'న్యామతి', Kakkaragolla: 'కక్కరగొళ్ల', Malebennur: 'మలేబెన్నూరు', Bhanuvalli: 'భానువళ్లి',
  Shyagale: 'శ్యాగలె', Kurki: 'కుర్కి', Belludi: 'బెళ్లూడి', Sasvehalli: 'సాస్వెహళ్లి', Ayanur: 'ఆయనూరు',
  Shiralakoppa: 'శిరాళకొప్ప', Hampasagara: 'హంపసాగర', Telagi: 'తెలగి',
}

export const PLACES_HI: Record<string, string> = {
  // sign-up mandis
  Davangere: 'दावणगेरे', Harihara: 'हरिहर', Honnali: 'होन्नाली', Shimoga: 'शिवमोग्गा', Shikaripura: 'शिकारीपुर',
  'H.B. Halli': 'हगरीबोम्मनहल्ली', 'Harappana Halli': 'हरपनहल्ली',
  // the other yards on the price screens
  Bangalore: 'बेंगलुरु', 'Hubli (Amaragol)': 'हुबली (अमरगोल)', Gadag: 'गदग', Haveri: 'हावेरी', Ranebennur: 'राणेबेन्नूर',
  Chitradurga: 'चित्रदुर्ग', Bellary: 'बल्लारी', 'Mysore (Bandipalya)': 'मैसूरु (बंडीपाल्या)', Kottur: 'कोट्टूर',
  Hirekerur: 'हिरेकेरूर', Hanagal: 'हानगल',
  // the sample farmers' villages
  Mayakonda: 'मायकोंडा', Kondajji: 'कोंडज्जी', Kunkuva: 'कुंकुवा', Hadadi: 'हदडी', Arasikere: 'अरसीकेरे', Anagodu: 'आनगोडु',
  Holalur: 'होललूर', Nyamathi: 'न्यामति', Kakkaragolla: 'कक्करगोल्ला', Malebennur: 'मलेबेन्नूर', Bhanuvalli: 'भानुवल्ली',
  Shyagale: 'श्यागले', Kurki: 'कुर्की', Belludi: 'बेल्लूडी', Sasvehalli: 'सास्वेहल्ली', Ayanur: 'आयनूर',
  Shiralakoppa: 'शिरालकोप्पा', Hampasagara: 'हंपसागर', Telagi: 'तेलगी',
}
