# Pharmaceutical Asset Intelligence — Pilot roadmap

As of 2026-12-23. Objective: demonstrate pharmaceutical commercial strategy, clinical/competitive intelligence, asset valuation and BD decision support. The pilot covers two molecules, not two complete company valuations.

## Step 1 — scope and evidence (implemented on this branch)

| Asset | Modeling programs | Model |
| --- | --- | --- |
| IONS / olezarsen (TRYNGOLZA) | US FCS and US severe hypertriglyceridemia (sHTG); explicitly exclude FCS overlap in the second segment | Commercial DCF |
| NRIX / bexobrutideg (NX-5948) | US post-covalent-BTKi CLL/SLL (DAYBreak CLL-306), US triple-class-exposed CLL (DAYBreak CLL-201) | Stage-gated rNPV, separate Roche deal economics |

See data/asset_intelligence/assets.json for development statuses, comparators, exclusions, trial IDs and source references; sources.json holds the referenced URLs. These are preliminary research records, not validated efficacy comparisons or price targets. ASO and BTK degrader pilots permit comparison of launch planning and clinical development with licensing economics.

Legacy discrepancies: the existing pipeline only lists FCS for olezarsen, although the FDA label includes sHTG from June 2026; Bexobrutideg's CLL-306 population is defined by prior covalent BTKi, not uniformly second line. The original thesis's superiority claim is not established by indirect comparisons. MS/CSU development is explicitly excluded until independently verified. Correct these through the pilot overlay when the integration is implemented; do not silently overwrite unrelated legacy data.

## Target directory layout

Existing files (unchanged): data/data.xlsx, scores.csv, catalysts.csv, pipeline.csv, theses.json; utils/helpers.py, _pages/*, app.py, update_data.py.

New:
- data/asset_intelligence/assets.json — canonical pilot molecule and program registry; stable asset_id/program_id, indication, geography, stage, sponsor rights, relevant comparator and trial IDs.
- data/asset_intelligence/sources.json — canonical source registry: source_id, publisher, title, publication date, URL, evidence type, accessed date. Partial date precision is intentional.
- data/asset_intelligence/clinical_evidence.json (Step 2) — observations keyed by trial ID and program ID, cohort, treatment arm, endpoint, denominator, assessment date, follow-up, confidence intervals, source ID and caveats.
- data/asset_intelligence/market_inputs.json (Step 3) — population funnel, diagnosis, eligibility, access, uptake, persistence, net price, competition and exclusivity by program ID and geography.
- data/asset_intelligence/scenarios.json (Steps 3–4) — bear/base/bull overrides keyed by program ID; probability assumptions, launch timing, cost/price and market share. Version and as-of date every set.
- data/asset_intelligence/deal_inputs.json (Step 5) — asset-level future milestone and cost allocation assumptions, revenue/profit/royalty terms and rights by territory. Facts already recorded in assets.json are referenced by asset_id; do not re-enter them here.
- utils/asset_data.py — path-safe cached loading, schema and foreign-key validation, provenance and missing-data reporting, and legacy-compatible pipeline view.
- models/commercial.py — pure patient-flow and branded net sales forecasts.
- models/clinical_risk.py — evidence-based, stage-dependent approval probability assumptions with intervals, not a clinically validated predictor.
- models/valuation.py — pure discounted cash flow and stage-gated rNPV with partner-specific cash-flow bridge, scenario and sensitivities.
- _pages/asset_intelligence.py — Streamlit page rendering validated inputs and model outputs.
- tests/ — schema/IDs, overlap and units, calculation identities and regression fixtures.
- docs/ — methodology, model limitations and source update procedure.

Only the two populated pilot JSON files and this plan are added in Step 1. Future files are not placeholders; create them when usable.

## Data contract

- asset_id identifies the molecule; program_id identifies the asset × indication/cohort × territory. A trial may map to multiple programs through explicit references; a molecule with multiple indications is not several independent assets.
- Keep factual observations separate from analyst inputs. Model input records must carry value, unit, geography, effective/as-of date, source_ids (where applicable), and classification (reported / analyst_assumption / derived); use null plus reason for unavailable values. No simulated figures masquerading as reported facts.
- Fractions are 0–1; all base money inputs USD, no mixed $M/$ scales; display USD millions only in UI. Distinguish gross price vs net manufacturer revenue; nominal cash flows and discount rates use the same basis.
- Use annual explicit forecast years, consistent valuation date, patent/exclusivity assumptions, treatment duration and commercial erosion. Avoid perpetual terminal value without justification.
- One source record can support multiple fields. Conflicting source facts get explicit review flags, not silent substitutions. No unsupported cross-trial rankings. Validate trial eligibility before any efficacy comparison.
- Revenue cohorts must be mutually exclusive within a period; FCS is removed from the sHTG increment, and earlier/later CLL populations must reconcile by prior exposure and time. US is the first market; other territories are excluded until their market and rights inputs are sourced. Shared trial costs, milestones and overhead are allocated once at the appropriate asset or company level.
- Approved indications have no remaining initial approval risk in the US; forecast uncertainty still applies. Investigational programs use conditional stage/approval probabilities: future costs weighted by probability of reaching their stage, revenue by probability of launch. Do not apply risk twice.
- Global asset value and owner-attributable value are different. Nurix's US profit/loss share, development-cost share and ex-US royalties are not a uniform sales haircut. Reconcile historical upfront cash and future milestones; the disclosed $2.3B potential total includes upfront. Report partial asset values, not whole-company targets, until all material assets, unallocated overhead, cash/debt and shares are covered.

## Integration and workflow

1. Research: update source registry and dated facts; create evidence and market records. Human review clinical comparisons, geography and material finance inputs.
2. Validate: JSON/schema references, unique IDs, units, plausible ranges, missing values, mutually exclusive cohorts and remaining rights assumptions. Block invalid or missing required inputs instead of defaulting to zero.
3. Calculate: deterministic Python model functions; scenarios are inputs, forecasts/valuation outputs computed at runtime. Don't store separately editable NPV outputs. Snapshots/exports, if later needed, must record model version, inputs and valuation date.
4. Render: add Asset Intelligence & Valuation to app.py using the existing _pages/ pattern and shared theme/chart helpers. Company selector > asset > program; expose forecast curves, clinical risk, competitive landscape, rNPV/DCF, deal bridge and source links. Adjustable assumptions stay session-local, with a reset to versioned inputs.
5. Integrate without duplicate data: keep existing files for all unmodeled holdings; build pipeline view that overlays canonical pilot programs by explicitly mapped legacy entries, retaining out-of-scope legacy rows with a legacy/unverified label. Add linked summaries on Company Deep Dive and Pipeline, and eventually Holdings/Score Breakdown only when valuation coverage and methodology justify it. Do not rank or show portfolio-wide implied upside from a partial two-asset model. Existing market refresh remains independent.
6. Update: use one feature branch per deliverable, review diff and tests, then merge to main for Streamlit redeployment. Market data stays on the existing update_data.py path; clinical and financial evidence use source-backed commits. Schedule human review around earnings and clinical/regulatory announcements. No live scraping or API keys required for the pilot.
7. Export: generate reports using the same model outputs and sources as the app. Include strategic fit, commercial risks, scenario ranges and explicit exclusions.

## Acceptance criteria for next steps
- Step 2: reviewed primary trial evidence and comparator table, endpoint/cohort caveats and transparent PoS ranges for investigational programs.
- Step 3: auditable annual sales forecasts, net-price assumptions and non-overlapping cohorts for the four programs.
- Step 4: validated model with scenarios, sensitivity tables, explicit partial valuation scope and risk treatment.
- Step 5: company-attributable economics, documented licensing constraints and strategic partner analysis (not an acquisition recommendation).
- Step 6: existing pages still function, overlay is reconciled, new page works for both companies, source links visible.
- Step 7: two reports grounded in the same validated model and reproducible source/version history.
