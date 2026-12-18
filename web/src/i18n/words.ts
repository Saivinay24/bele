// Words and digits of the farmer languages that code has to recognise in what a person types (not shown to anyone):
// kept here because no Indian script lives outside src/i18n/.
/** Kannada, Telugu and Devanagari digits as 0 to 9 */
export const asciiDigits = (s: string) => s.replace(/[೦-೯]/g, (d) => String(d.charCodeAt(0) - 0x0ce6)).replace(/[౦-౯]/g, (d) => String(d.charCodeAt(0) - 0x0c66)).replace(/[०-९]/g, (d) => String(d.charCodeAt(0) - 0x0966))
export const TONNE = /\b(tonnes?|tons?|mt)\b|ಟನ್|టన్|टन/i
// a quintal is 100 kg; bags are 50 to 100 kg by crop and gunny, so a count of bags is never turned into quintals
// the figure a quantity word follows; it wins over a first figure that is a rupee amount ("loan 20000, 50 quintal")
export const QTY_AT = /(-\s*)?(\d[\d,]*(?:\.\d+)?)\s*(quintals?|qtls?|q\b|tonnes?|tons?|mt\b|kgs?|kilos?|kilograms?|bags?|sacks?|ಕ್ವಿಂಟಾಲ್|ಟನ್|ಕೆಜಿ|ಕಿಲೋ|ಚೀಲ|ಮೂಟೆ|క్వింటా|టన్|కేజీ|కిలో|బస్తా|మూట|क्विंटल|टन|किलो|केजी|बोरी|बोरा)/i
export const KG = /\b(kgs?|kilos?|kilograms?)\b|ಕೆಜಿ|ಕಿಲೋ|కేజీ|కిలో|किलो|केजी/i
export const BAG = /\b(bags?|sacks?|chee?la)\b|ಚೀಲ|ಮೂಟೆ|బస్తా|మూట|बोरी|बोरा/i
export const OWES = /\b(owe|owes|debt|loan|dues?|borrow\w*)\b|ಬಾಕಿ|ಸಾಲ|బాకీ|అప్పు|बकाया|उधार|कर्ज/i
