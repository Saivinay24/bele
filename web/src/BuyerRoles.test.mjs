// From web/ run node src/BuyerRoles.test.mjs. No DOM or running server needed.
import assert from 'node:assert/strict'
import { build } from 'esbuild'
import { createRequire } from 'node:module'
import { createElement as h } from 'react'
import { renderToStaticMarkup as render } from 'react-dom/server'

const { outputFiles } = await build({
  stdin: { resolveDir: process.cwd(), contents: `
    export { DealLot, PaySheet } from './src/BuyerDeal'
    export { RoleSignIn, CodeShownIn } from './src/Login'
    export { ProofPanel } from './src/TransporterFleet'
    export { decimal, validDays, paise } from './src/RoleBits'
    export { asciiDigits } from './src/i18n/words'
    export { t } from './src/i18n'
    export { tr } from './src/i18n/roles'
  ` },
  loader: { '.css': 'empty' }, bundle: true, platform: 'node', packages: 'external', format: 'cjs', jsx: 'automatic', write: false,
})
const mod = { exports: {} }
new Function('module', 'require', outputFiles[0].text)(mod, createRequire(import.meta.url))
const { DealLot, PaySheet, RoleSignIn, CodeShownIn, ProofPanel, decimal, validDays, paise, asciiDigits, t, tr } = mod.exports
for (const bad of ['', ' ', '-5', '1e5', '1e1', '0x10', '2a', '1.2.3', '9'.repeat(400)]) {
  assert(Number.isNaN(decimal(bad)))
  assert(!validDays(bad))
}
assert(validDays('0') && validDays('60') && !validDays('61') && !validDays('1.5'))
assert(Number.isNaN(decimal('70.0001', 3)) && Number.isNaN(decimal('0.001', 2)))
assert.equal(paise(2045), '₹20.45')
for (const [lang, digits] of Object.entries({ en: '15', kn: '೧೫', te: '౧౫', hi: '१५' })) {
  assert.equal(decimal(asciiDigits(digits)), 15)
  for (const role of ['buyer', 'transporter']) {
    assert(render(h(RoleSignIn, { lang, role })).includes(t(lang, 'login_phone')))
  }
  const sms = render(h(CodeShownIn, { sms: 'Bele: your code is 012345.', tl: (k, v) => t(lang, k, v), dl: lang }))
  assert(sms.includes('012345') && !sms.includes('Bele:'))
  const lot = { lot_id: 'P1', quantity_qtl: 60, state: 'open_for_bids' }
  const proposed = { price_per_qtl: 1545, quantity_qtl: 45, pickup_by_buyer: true, payment_delay_days: 0 }
  const props = { lang, lot, proposed, mandis: ['Davangere'] }
  assert(render(h(DealLot, props)).includes(tr(lang, 'dl_visit_ask')))
  const form = render(h(DealLot, { ...props, row: { visit: { status: 'done' } } }))
  for (const v of [1545, 45, 0]) assert(form.includes(`value="${v}"`))
  assert(form.includes('checked=""'))
  const p = { what: 'deposit', account: {}, amount_paise: 347625 }
  assert(render(h(PaySheet, { lang, p })).includes('₹3,476.25'))
  const j = { money: { held_payments: true, deposit: 'held', waiting_for: 'pickup_proof' } }
  assert(render(h(ProofPanel, { lang, j })).includes(tr(lang, 'tpf_slip')))
}
console.log('Role input and rendering checks passed in en, kn, te, hi')
