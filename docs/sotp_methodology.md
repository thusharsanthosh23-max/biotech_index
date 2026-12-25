# Company-level SOTP — provisional, December 2026

Run `python -m models.sotp --sensitivity --json sotp.json --annual-csv sotp.csv`.
No Streamlit price target is published yet. The separate equity readiness audit remains conservative.

- Combine existing indication-level rNPVs with incremental direct sales, retained royalties, partner profit shares and milestones. Keep US and ex-US economics separate; early overlapping programs use incremental rather than gross sales.
- Annual cash-flow forecasts through 2060, finite erosion rather than perpetual terminal values; 10% required return, 21% tax on positive operating profit; clinical probabilities held at base for central commercial cases. Separate joint commercial/clinical stress scenarios are not statistical confidence intervals.
- New curves use known recent sales and disclosed sponsor opportunities where available, with explicit analyst estimates for launch timing, peak sales, margin, erosion, stage reach and PoS. Source IDs establish context, not validation of every numeric estimate. New pipeline PoSs are judgmental, not yet independently clinical-model calibrated.
- SPINRAZA accounts for cash payments to Royalty Pharma until the cumulative contractual cap; the book liability is not deducted again. NRIX Roche upfront is already included in reported cash, so only prospective milestone cash flows are modeled. Roche milestone tranches are hypothetical, confined to disclosed category caps (see calibration below).
- Reconcile early total cash expense assumptions against asset-level expenses to calculate an unallocated residual; separately taper post-2029 platform costs. Cost reduction is an analyst scenario, not guidance. Asset cash flows initially taxed; current-year consolidated cash-flow reconciliation added below, with no NOL carryforward.
- Roll cash forward from filing snapshots using estimated year-end balances; subtract principal debt and divide by estimated share equivalents. Show projected negative cash gaps with and without scheduled principal and coupon repayments. Funding gap is not added to equity or mechanically converted into dilution; actual financing price, options and convertible settlement remain unresolved.
- Ex-US CLL uses regional treatment-flow ratios and assumed relative prices, access and launch lag. It is a proxy, not a bottom-up country model; loss-of-exclusivity dates and contract tiers unverified. No automatic valuation of unknown economics; excluded items are returned explicitly.
- The central range is an evidence-constrained scenario spread, not a probability interval. Cost and required-return one-way sensitivities are separate. A funding gap, missing contractual terms or unverified equity denominator prevents a publication-ready target. No calibration to market share price or forced range narrowing.

Next validation: replace assumed product-level sales curves with patient/price/adoption models, confirm patent and contract terms, independently calibrate clinical PoS, reconcile costs to historical and forward operating guidance, and model financing/conversion. The model is an illustrative SOTP, not an investment recommendation.

## Evidence calibration (December 24, 2026)

The second pass replaces arbitrary assumptions where independently available public disclosures support a more defensible model. `python -m models.sotp --audit audit.json --json sotp.json --annual-csv sotp.csv --sensitivity` provides a traceable export.

| Area | Evidence-backed change | Remaining qualification |
|---|---|---|
| IONS DAWNZERA | 7,000 US HAE patients, reported 75% prophylaxis use, $57,462 list price per dose; derive commercial anchors against FY26 guidance and independent $509m peak estimate | Age eligibility, dosing mix, rebates, peak adoption are estimated; not measured |
| IONS HIBSAGO | 10–12% contract royalties outside China/HK/Macau; model 11% on estimated $1.5bn peak partner sales | Partner peak sales and tier timing are assumptions, secondary analyst royalty estimate is a cross-check, not verified peak |
| IONS collaboration | Include specifically disclosed forward China approval, NDA acceptance, license, and approval milestones; distinct legacy distribution revenue | Dates and event PoS are judgments; $100m starting residual collaboration receipts (runoff) are a conservative proxy based on historical licensing revenue, not a guaranteed contract or historical cash receipts; zero-receipt sensitivity |
| NRIX Roche | SEC contract sections 9.2–9.5 show $160m oncology development, $280m oncology approval, $130m redacted development, $210m oncology launch, $90m redacted launch, $710m ex-US net sales caps (sum $1.58bn, rounded to $1.6bn) | Specific triggers and sub-tranches redacted; only partial scenarios, not a contract payment forecast |
| NRIX treatment duration | ASH 2026: 66.6% estimated 12-month PFS, 54% 18-month PFS; annual retention proxy 60% with attrition haircut | PFS is not actual treatment persistence; Phase 1 single-arm data do not substantiate Phase 3 superiority or a higher approval probability |
| Cash operations | IONS 2026 non-GAAP expense midpoint $1,337.5m from revenue + loss guidance; NRIX annualized historical cash burn excluding Roche upfront ~$337m | Both cost runoff curves are analyst estimates; NRIX burn includes transaction/timing effects; no corporate expense guidance after 2026. Not a forecast of actual annual expenses |
| Equity bridge | Filing award counts, weighted-strike treasury-stock calculation; model notes' principal, coupon and conversion thresholds | IONS awards stale (2025), both issuers' future grants, incremental financing and actual convertible settlement not estimated |
| Taxes | Reconcile asset-level cash taxes to approximate consolidated annual pretax cash flow; no NOL carried forward and no negative annual cash tax | Expected cash-flow basis is a proxy for taxable income, not full jurisdiction-specific or state-contingent tax forecasting |

The revised SOTP models future operating deficits and existing debt, but projected cash shortfalls still require a financing plan. The price-like output is **indicative only** and not the fair value of a fully funded capital structure. `per_share_fair_value` is explicitly null; no published targets. Central scenarios are not confidence intervals. The reported cash shortfall is a conservative scheduled-cash-debt-service case, including coupon but excluding new funding/refinancing, option proceeds and minimum operating cash buffer.

Key remaining work: clinical trial comparative data, validated net prices/payer access, regional commercial data, actual patent/royalty term schedules, unmodeled platform economics and verified profitability/financing path. Do not force an equity range or match stock prices by adjusting unverified inputs.


## Ten-year evidence-constrained model (December 24, 2026)

**Supersedes the 2060 company valuation approach above.** Model 2027–2036 annual operating cash flows. Do not discard economically viable products at the cutoff or use indefinite growth: separately estimate a finite, zero-growth runoff of recurring 2036 cash flow, limited to 7 years and declining at no less than 25% after the earlier modeled protection/erosion anchor. For unverified protection, use two declining years; exclude speculative early pipeline options and one-time payments from runoff. Allocate recurring platform support before tax. The runoff is an analyst assumption, not a patent legal opinion; disclosed estimated protection and commercial erosion differ.

Use Ionis 2025 10-K patent anchors (TRYNGOLZA 2034, DAWNZERA 2035, WAINUA 2034, HIBSAGO 2032, ZANVASTRO US 2041/EU 2040, obudanersen 2040, sefaxersen 2035, ulefnersen 2040); for Nurix use the earliest disclosed end of its patent ranges (bexobrutideg 2039, NX-1607 2040). No unsupported patent extensions. HIBSAGO's original launch slope yields only $123.5m in pre-erosion attributable royalties, rather than assuming accelerated uptake.

NRIX separates first-line, BTKi-naive relapsed, previously exposed and triple-exposed CLL cohorts and models geographic/access/price differences. Roche's >3bn CLL potential (secondary webcast reporting US$3bn) and Lilly's $228m Q3 Jaypirca sales serve as commercial cross-checks, not automatic sales projections. Additional NRIX collaboration receipts are analyst proxies ($15m, $15m, $10m, $5m for 2027–30) with a zero-collection sensitivity; existing upfront receipts are not counted again.

Financing: stage annual hypothetical equity offerings to maintain $150m (IONS) or $100m (NRIX) cash buffers, after scheduled debt payments. Model fees of 5% of gross proceeds and 15% issuance discount to estimated remaining intrinsic equity, and deduct present value of financing friction (not operating deficits already included in DCF). If pre-money intrinsic value is nonpositive, mark financing-adjusted valuation not estimable rather than force an arbitrary issuance price. Expected-value operating cash flow is not a realized clinical path; neither the illustrative raise nor a non-estimable result predicts real funding or bankruptcy. Future debt terms, share-based compensation, tax carryforwards and contingent capital structures are not fully modeled.

### Validation and publication guardrails

| Base case (USD m except share values) | IONS | NRIX |
|---|---:|---:|
| 2027–36 operating PV | 339.6 | −938.1 |
| Finite residual PV | 379.7 | 21.2 |
| Known-asset indicative value/share, pre-financing | $5.97 | $0.46 |
| Financing-adjusted known-asset indication/share | $5.21 | Not estimable |
| Hypothetical gross equity raises | 1,345 | 448 |
| First modeled funding year | 2028 | 2030 |

These are **partial-coverage stress estimates**, not full company fair values, investment recommendations or target prices. Full corporate operating costs are included while unpriced future pipeline/platform economics are excluded. IONS's modeled 2028 operating cash flow of −$536m is materially below the earlier management cash breakeven objective (prior to the Q3 TRYNGOLZA guidance reduction); reconcile current expense and launch estimates rather than accept the output as standalone fair value. NRIX's first annual cash shortfall in 2030 is broadly compatible with management's H2 2029 runway estimate, but annual modeling cannot validate the exact quarter. Base conditional 2036 CLL revenue is $1.497bn, materially below the Roche disclosed opportunity; the horizons and definitions differ, so this is a reason to validate assumptions, not a target to force-fit.

Run:
```sh
python -m models.sotp --json sotp.json --annual-csv sotp.csv --audit audit.json --statements cashflows.json --sensitivity
python -m models.sotp --reverse-dcf NRIX 15
python -m unittest discover -s tests
```
The reverse DCF example is an arbitrary hypothetical share price and calculates the additional annual after-tax cash flow required to justify it, not a forecast. Statements are risk-weighted attributable cash flow, not GAAP. Use sensitivity outputs for discount rate, expense levels, residual value and uncontracted collaboration receipts; keep scenario labels distinct from statistical confidence intervals. Before publication, obtain dated forward company operating expense and commercial forecasts, validate contractual partner economics and clinical probabilities, reconcile pipeline/platform coverage, and validate outstanding equity instruments. No target is published when these gates fail.
