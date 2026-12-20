# Business model

**Finale update, 16 Dec 2026.** The finale's model, with measured costs per sale and every rate sourced and dated, is
the project's `docs/BUSINESS_MODEL.md` (outside this repo). Two changes from this file: the buyer fee is now ₹10 a
quintal (20 Dec 2026; a farmer success fee tried on 16 Dec was dropped, so the farmer pays nothing, ever); and the per-sale costs are now counted from the app's meter (`eval/cost_per_sale.py`,
`evidence/C-cost_20261216-165247.json`): the language model is about Rs 1 a sale, Kannada speech about Rs 4, and the
phone network (outreach SMS and the call line) is the cost that decides break-even. This file stays the record for the
prototype round.

Inputs are marked **[S]** sourced (link), **[M]** measured by us (evidence file), or **[A]** our assumption, to be tested with buyers and lenders. No [A] number goes in the deck as a fact.

## Who pays

| Party | Why they pay | Fee |
|---|---|---|
| Farmer | Never pays. The whole point is that more reaches him | ₹0 |
| Winning buyer | Gets weighed, consented supply from many farmers, a supply calendar and fixed rules. Commission on grain is commonly 2 to 3% of the sale **[S]** ([Scroll](https://scroll.in/article/828159/scroll_in)) | ₹10 per quintal won **[A]**, about 0.3% of a ₹3,150/qtl sale (0.6% at the ₹1,600 prices of the prototype round) |
| Processor or retailer (feed mill, starch works, store) | Same reasons as any buyer. Processors already bid in the same sealed round and send their own truck; retailers (stores) are a buyer kind added for the finale. Either can post what it needs this week (crop, quantity, week, never a price), and the farmer hears how many buyers need his crop before he lists | Same planned fee: ₹10 per quintal won **[A]**. No separate price list, no listing fee |
| Warehouse lender / bank | A pre-checked borrower with an electronic receipt and a co-signing local operator. eNWR pledge finance was ₹4,271.61 cr in FY25 **[S]** ([WDRA Annual Report 2024-25](https://wdra.gov.in/documents/d/wdra/wdra_englsih-an_24-25-final-to-print-compressed)) | 0.5% of the loan sourced **[A]** (no public source for sourcing fees; to confirm with a lender) |

## One lot, worked through (20 quintal maize)

| Line | Amount | Basis |
|---|---|---|
| Extra the farmer keeps vs selling at the home mandi, from choosing where to sell | **₹1,995** in a week when a better buyer exists within 60 km (6 weeks in 10); ₹1,212 averaged over every week | **[M]** `R-where-when_maize_20261210-0923.json`, `where_variants.within_60km` (₹99.8 and ₹60.6 per qtl × 20) |
| Extra from selling free of the debt | ₹2,800 in the demo lot (lender quoted ₹1,480, open bid ₹1,620) | Illustration on a simulated lot. Each real lot logs the lender's quote beside the best bid, so this is measured from day one of a pilot |
| Buyer fee | ₹200 | [A] ₹10 × 20 qtl |
| Loan sourcing fee, only on lots that are stored | ₹110 on a ₹22,000 loan | [A] 0.5%; loan = 70% of lot value (20 × ₹1,560 × 0.7) |
| Cafe operator's share | ₹80 per lot | [A] 40% of the buyer fee |
| Bele keeps | ₹120 per lot, about ₹152 with the transporter fee | buyer fee minus operator share, plus the transporter fee when Bele books the lorry; the finale model is in the project's `docs/BUSINESS_MODEL.md` |

Choosing the place is worth ₹1,212 a lot on average and ₹1,995 in the weeks a better buyer exists, 6 to 10 times the buyer fee, and it is the smaller half of the story. The larger half is the debt: what a farmer gives up by selling where he owes. No public dataset has that number, so Bele logs the lender's quote beside the best bid on every lot and measures it from the first real sale.

## Why each side finishes the sale on Bele

A farmer could hear Bele's prices and then sell outside it. A buyer could phone the farmer directly. What each of them gets only by finishing the sale here:

| Party | Only on Bele | Where it is |
|---|---|---|
| Farmer | A passbook: every sale dated, weighed at his gate, with the debt cleared and the lender's receipt. With his own yes he hands a bank or society a read-only key to it when he asks for a crop loan. It is the credit history his lender's notebook never gave him | `domain/records.py` `passbook`; `/api/passbook`, `/api/passbook/share` |
| Farmer | The buyer's money in settlement before any truck moves, weighing at his own gate, a shared truck with his neighbours, and a lender who has to beat the best bid, not match it, to keep his crop | `agent/orchestrator.py` |
| Buyer | A supply calendar: what is coming up within 60 km week by week, beside what his yard usually receives, so trucks and money can be planned | `/api/buyer/supply` |
| Buyer | The seller's record on every lot (how his past lots weighed and tested against what he said) and a standing of his own that farmers hear beside his offer | `records.seller_record`, `records.buyer_standing` |
| Buyer | Fixed rules: a moisture table, a tolerance at his gate and a sealed sample as referee. And rivals who win and never pay are not invited for 30 days | `constants.py` |
| Lender | His advance written down the day he gives it, read back to the farmer at harvest and repaid first, in full, the same day, with a receipt. Better recovery than a notebook, and one chance to keep the crop by paying more than the market | `/api/operator/advances` |
| Bank or society | A borrower with a dated record of sales and repayments, shown with his consent | `/api/passbook/shared` |

Every one of these is built and tested in the prototype. Whether they are enough to keep real farmers, buyers and lenders on it is what the 30-lot pilot measures.

## Cost to serve one lot

| Item | Estimate | Basis |
|---|---|---|
| Voice (one listing + 3 to 4 replies + spoken messages) | a few rupees | [A] Gemini Flash audio pricing at prototype volume; to measure in a pilot |
| Forecast | ~0 | [M] 35 ms per mandi on a laptop, cached per mandi per week |
| Servers | ~0 per lot | [M] API steps under 27 ms |
| A call (the "Call Bele" channel, telephone line simulated) | **not measured** | Per-minute cost to be measured in the pilot, with the time a call takes on the sample lot. A missed call and a call back, so the farmer pays nothing for the call, is a plan, not built |

## Break-even (a plan, not a result)

For one taluk:

```
lots a month to break even = monthly running cost of one taluk / what Bele keeps per lot
```

Neither input is measured yet. What Bele keeps per lot is ₹120 to about ₹152 on the planned fees above **[A]**. The monthly running cost (speech, call minutes, servers, the operator's support) is measured in the 30-lot pilot. No break-even number is claimed before then.

## Benefit to everyone in the sale

Status words are what is true today: built and simulated in the prototype, measured on real maize prices, or a planned figure that is an assumption.

| Who | What he gets | Status |
|---|---|---|
| The trader or commission agent who lent to the farmer | Paid first, in full, the same day, with a receipt. His next advance is written down and repaid first at harvest. He can keep the crop by paying ₹10 a quintal more than the best bid | Built and simulated |
| A trader or commission agent as a buyer | Lots from villages beyond his own, weighed at the farm gate, with each seller's record. The yard's quote is one more bid in the round | Built and simulated |
| The processor (feed mill, starch works) | Supply he can plan: what is coming within 60 km each week, at a moisture table fixed before bidding | Built and simulated |
| The retailer (stores) | Posts what he needs this week and bids in the same sealed round, on the same planned fee | Built and simulated (finale addition) |
| The farmer | About ₹100 a quintal more when a better buyer is within 60 km, which was 6 weeks in 10 on real maize prices. A passbook a bank can read. He pays nothing | Measured on 2015 to 2017 maize prices |
| The transporter | A full truck from one village, and no trip before the buyer has paid | Built as a cost model, not a field result |
| The JanAI Cafe operator | A per lot income in his own village, about ₹400 a day in harvest weeks | Planned figure, an assumption |
| The bank or society | A borrower with a dated record of sales and repayments, shown with his yes | Built, bank simulated |
| Bele | ₹10 a quintal from the winning buyer. Nothing from the farmer, ever | Planned fee, an assumption; not charged in the prototype settlement |

Nobody is removed. The lender is paid first, the yard is a bidder, the processor can plan, and the farmer keeps the difference. Measured results are on maize only; there is no money figure for tomato, onion or any perishable crop.

## How big

- Karnataka has about 86.8 lakh operational holdings, around 80% under 2 hectares **[S, secondary]** (Agriculture Census 2015-16 as cited from the Karnataka Economic Survey; to replace with the census table).
- e-NAM traded ₹80,262 cr in FY25, but only about 2.2% crossed mandis **[S]** ([Financial Express via Magzter](https://www.magzter.com/ja/stories/newspaper/Financial-Express-Hyderabad/ENAM-REMAINS-LOCAL-INTERSTATE-TRADE-MINIMAL)). That figure does not show the debt is the blocker. Trade stays local mainly because a far buyer cannot trust the quality, has to arrange transport, and worries about being paid or paying for something he has not seen. Bele addresses three of those inside one lot: a moisture reading and weight taken at the farm gate under a table fixed before bidding, a booked truck, and money in settlement before pickup. It has no assaying beyond a moisture meter.
- Karnataka already has sealed electronic tendering in its yards: the Unified Market Platform run by Rashtriya e Market Services (ReMS), a joint venture of the state and NCDEX's spot arm, launched in February 2014 **[S]** ([Business Standard](https://www.business-standard.com/article/markets/karnataka-gets-unified-platform-for-commodity-trade-114022200893_1.html), [Wikipedia](https://en.wikipedia.org/wiki/Rashtriya_e_Market_Service)). So sealed bidding is not new in Davangere. What ReMS does not do, and Bele does: take bids at the farm gate before the crop moves, clear the lender from the sale, and rank offers by what reaches the farmer's hand. A lot that would get a better price through the yard tender should go there, and Bele's adapters can carry a yard quote as one more bid.
- Illustration only: if 1% of e-NAM's FY25 value moved through Bele at a 0.3% buyer fee, that is ₹2.4 cr a year **[A]**.

## Jobs

Each JanAI Cafe operator earns per lot handled. At 10 lots a day in harvest weeks, that is ₹400 a day **[A]**, in the village, for helping neighbours sell. Paying him per lot gives him a reason to push sales, so his view of a lot has no debts and no bids, he cannot answer for a farmer, and on a loan he is a witness, not a guarantor.

## Go to market

1. Storable crops first (maize, then onion, potato), one taluk around Davangere, with one Cafe operator and the lenders who already advance inputs there. They are asked to confirm what they are owed, are paid first, and get a last look if the farmer allows it. Whether that is enough for them is the first thing to ask real lenders.
   Plan B, if lenders will not take part: the farmer says no to telling him, or takes the store-and-loan path, where a bank loan clears the lender with no consent from him, and the crop can then be sold anywhere, including through the yard tender.
2. Add perishables (tomato): routing and fast sealed bids, no storage.
3. Plug into e-NAM buyers and FPOs on ONDC as bidders; plug into Bharat-VISTAAR as the action layer behind its advice.

## What would prove or kill this

| Test | Pass | Kill |
|---|---|---|
| 30-lot pilot with one Cafe | Farmers' take-home beats their own lender's quote on the same day, net of everything; lenders record their next advance on Bele | Lenders refuse to confirm dues, or stop advancing inputs to farmers who used Bele |
| Firm bids on small lots | Buyers bid on a 20 quintal lot or a 60 quintal village load from a farm-gate reading and pay in before lifting | Buyers only bid on truckloads they have seen |
| Buyer fee | ≥ 3 buyers accept ₹10/qtl after 5 lots | Buyers only bid when the fee is zero |
| Lender | One eNWR lender accepts co-signed small lots | Minimum lot size above what a farmer stores |

## Who carries which risk

| Risk | Who carried it before | In Bele |
|---|---|---|
| Buyer does not pay | The commission agent, who pays the farmer and waits for the buyer | Nobody: the buyer pays into settlement before any truck is booked. The cost is time, and it is priced into the ranking |
| Farmer needs cash today | The lender | Same-day payers rank higher and the farmer hears the days on every offer. Cash the same evening, against money already in settlement, is the first thing to add with a bank partner; it is not built, because paying anyone before the crop is weighed would break the rule that the lender is paid first on the weighed sale |
| Quality dispute at the buyer's gate | The farmer, with his crop 60 km from home | The reading at the farm gate and a table fixed before bidding decide the slip. Inside a stated tolerance the buyer's own gate reading is accepted as the same; beyond it a sample sealed at loading goes to the yard laboratory. To agree with real buyers in the pilot |
| Lender not repaid | The lender, who therefore ties the crop | He is paid first from the sale, on a figure he confirmed |
| Next season's input credit | The lender provides it | Three answers, all built: the lender can keep the crop by beating the best bid, so the farmer need not leave him; his next advance can be written down on Bele and is repaid first at harvest; and the passbook gives the farmer a repayment record to take to a society or a bank. Whether a lender still lends after a release is the pilot's first question |

## Law and licences (open, no opinion taken)

We are students, not lawyers. These are the questions a banker or an official on the jury will ask, and what we know.

| Question | What we know | What we do about it |
|---|---|---|
| Can a feed mill buy notified produce at the farm gate, outside the yard, and who pays the market fee? | Karnataka lifted restrictions on trade outside the yards in 2020; the government tabled a bill to reverse that in July 2023 ([The News Minute](https://thenewsminute.com/article/karnataka-government-tables-bill-withdraw-amendment-apmc-act-179410)). We have not confirmed the law as it stands today | Onboard licensed buyers only; treat the Cafe as the place a licence is checked; ask counsel before a pilot |
| Can Bele collect a buyer's money and split it to a lender, a transporter and a farmer? | That is escrow or payment aggregation and needs a bank or a licensed partner | Bele never holds money. Settlement is simulated here and would be a partner's account |
| Can a platform pay an informal lender his interest? | Karnataka has a Money Lenders Act and a law against exorbitant interest, and since February 2025 an Act that bars unregistered lenders from recovering loans by coercion ([Act 15 of 2025, PRS](https://prsindia.org/files/bills_acts/acts_states/karnataka/2025/Act15of2025KA.pdf)). We have not confirmed the interest ceilings | Bele pays only the figure the farmer himself states and confirms, never more on a lender's word, and never recovers anything by itself. Whether even that is acceptable needs counsel. It is the biggest open question in this document |
| Does a fee for sourcing a warehouse loan make Bele a lending service provider? | Probably, under RBI's digital lending rules | Work under a regulated lender's agreement, or drop the fee |

These four questions are the first items on the pilot's checklist, to be closed with a bank and an FPO as partners before the first real lot.
