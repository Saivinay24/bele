# Business model

Inputs are marked **[S]** sourced (link), **[M]** measured by us (evidence file), or **[A]** our assumption, to be tested with buyers and lenders. No [A] number goes in the deck as a fact.

## Who pays

| Party | Why they pay | Fee |
|---|---|---|
| Farmer | Never pays. The whole point is that more reaches him | ₹0 |
| Winning buyer | Gets graded, consented supply from many farmers without going through a commission agent. Commission on grain is commonly 2 to 3% of the sale **[S]** ([Scroll](https://scroll.in/article/828159/scroll_in)) | ₹5 per quintal won **[A]**, about 0.3% of a ₹1,600/qtl sale |
| Warehouse lender / bank | A pre-checked borrower with an electronic receipt and a co-signing local operator. eNWR pledge finance was ₹4,271.61 cr in FY25 **[S]** ([WDRA Annual Report 2024-25](https://wdra.gov.in/documents/d/wdra/wdra_englsih-an_24-25-final-to-print-compressed)) | 0.5% of the loan sourced **[A]** (no public source for sourcing fees; to confirm with a lender) |

## One lot, worked through (20 quintal maize)

| Line | Amount | Basis |
|---|---|---|
| Extra the farmer keeps vs selling at the home mandi | **₹1,438** mean, ₹480 median | **[M]** `R-where-when_maize_20261208-0951.json` (+₹71.9 and +₹24 per qtl × 20) |
| Buyer fee | ₹100 | [A] ₹5 × 20 qtl |
| Loan sourcing fee, only on lots that are stored | ₹110 on a ₹22,000 loan | [A] 0.5%; loan = 70% of lot value (20 × ₹1,560 × 0.7) |
| Cafe operator's share | ₹40 per lot | [A] 40% of the buyer fee |
| Bele keeps | ₹60 to ₹170 per lot | buyer fee minus operator share, plus sourcing fee when stored |

The farmer's measured gain (₹1,438 mean) is about 14 times the buyer fee. The buyer still pays far less than a 2 to 3% commission (₹640 to ₹960 on this lot).

## Cost to serve one lot

| Item | Estimate | Basis |
|---|---|---|
| Voice (one listing + 3 to 4 replies + spoken messages) | a few rupees | [A] Gemini Flash audio pricing at prototype volume; to measure in a pilot |
| Forecast | ~0 | [M] 37 ms per mandi on a laptop, cached per mandi per week |
| Servers | ~0 per lot | [M] API steps under 35 ms |

## How big

- Karnataka has about 86.8 lakh operational holdings, around 80% under 2 hectares **[S, secondary]** (Agriculture Census 2015-16 as cited from the Karnataka Economic Survey; to replace with the census table).
- e-NAM traded ₹80,262 cr in FY25, but only about 2.2% crossed mandis **[S]** ([Financial Express via Magzter](https://www.magzter.com/ja/stories/newspaper/Financial-Express-Hyderabad/ENAM-REMAINS-LOCAL-INTERSTATE-TRADE-MINIMAL)). The buyers exist; the cross-mandi sale does not happen. That gap is the market.
- Illustration only: if 1% of e-NAM's FY25 value moved through Bele at a 0.3% buyer fee, that is ₹2.4 cr a year **[A]**.

## Jobs

Each JanAI Cafe operator earns per lot handled. At 10 lots a day in harvest weeks, that is ₹400 a day **[A]**, in the village, for helping neighbours sell.

## Go to market

1. Storable crops first (maize, then onion, potato), one taluk around Davangere, with one Cafe operator and the traders who already advance inputs there. Traders keep their money and get a fair last look, so they have a reason not to block it.
2. Add perishables (tomato): routing and fast sealed bids, no storage.
3. Plug into e-NAM buyers and FPOs on ONDC as bidders; plug into Bharat-VISTAAR as the action layer behind its advice.

## What would prove or kill this

| Test | Pass | Kill |
|---|---|---|
| 30-lot pilot with one Cafe | Farmers' take-home beats their own last sale, net of everything | Traders refuse to bid or to accept netted dues |
| Buyer fee | ≥ 3 buyers accept ₹5/qtl after 5 lots | Buyers only bid when the fee is zero |
| Lender | One eNWR lender accepts co-signed small lots | Minimum lot size above what a farmer stores |
