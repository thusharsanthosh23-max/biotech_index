"""Deterministic, evidence-linked US commercial sales projections."""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "asset_intelligence"
SCENARIOS = ("bear", "base", "bull")
FCS = "IONS_OLEZARSEN_US_FCS"
SHTG = "IONS_OLEZARSEN_US_SHTG"
CLL = "NRIX_BEXOBRUTIDEG"
FRACTIONS = ("access_fraction", "gross_to_net", "annual_retention",
             "initial_capture", "peak_capture", "annual_price_erosion",
             "annual_capture_erosion", "brand_share_pre", "brand_share_post")


def load_inputs(directory=DATA):
    """Read versioned inputs, preserving research and assumptions separately."""
    directory = Path(directory)
    files = ("assets", "market_inputs", "sources", "scenarios")
    inputs = {name: json.loads((directory / (name + ".json")).read_text())
              for name in files}
    validate(inputs)
    return inputs


def programs(inputs):
    return {p["program_id"]: (a, p) for a in inputs["assets"]["assets"]
            for p in a["programs"]}


def metric(inputs, entity, field):
    for row in inputs["market_inputs"]["programs"] + inputs["market_inputs"]["asset_level"]:
        if entity in (row.get("program_id"), row.get("asset_id")):
            for m in row["metrics"]:
                if m["field"] == field and m["value"] is not None:
                    return m["value"]
    raise ValueError(f"Missing required evidence: {entity}/{field}")


def validate(inputs):
    """Reject incomplete, nonfinite or internally inconsistent assumptions."""
    if any(x["schema_version"] != 1 for x in inputs.values()):
        raise ValueError("Unsupported input schema version")
    cfg = inputs["scenarios"]
    years = cfg["forecast_start_year"], cfg["forecast_end_year"]
    if any(type(y) is not int for y in years) or years[1] < years[0]:
        raise ValueError("Invalid forecast horizon")
    source_ids = {s["source_id"] for s in inputs["sources"]["sources"]}
    progs = programs(inputs)
    if set(cfg["scenarios"]) != set(SCENARIOS):
        raise ValueError("Expected bear, base and bull scenarios")

    def bounded(p, key, lower, upper=math.inf):
        v = p[key]
        if type(v) not in (int, float) or not math.isfinite(v) or not lower <= v <= upper:
            raise ValueError(f"Invalid {key}: {v}")
        return v

    for name, case in cfg["scenarios"].items():
        ps = case["programs"]
        if set(ps) != set(progs):
            raise ValueError(f"Program coverage mismatch: {name}")
        for pid, p in ps.items():
            if not p["source_ids"] or not set(p["source_ids"]) <= source_ids:
                raise ValueError(f"Missing or unknown source IDs: {pid}")
            for key in FRACTIONS:
                bounded(p, key, 0, 1)
            if p["initial_capture"] > p["peak_capture"]:
                raise ValueError("Initial capture exceeds peak capture")
            for key in ("launch_year", "ramp_years", "first_erosion_year"):
                bounded(p, key, 1)
                if type(p[key]) is not int:
                    raise ValueError(f"{key} must be an integer")
            if p["first_erosion_year"] < p["launch_year"]:
                raise ValueError("Erosion before launch")
            for key in ("annual_population_growth", "annual_price_growth"):
                bounded(p, key, -1)
                if p[key] == -1:
                    raise ValueError(f"{key} must exceed -100%")
            bounded(p, "price_multiplier", 0)
            bounded(p, "opening_active", 0)
            if p["competitor_entry_month"] is not None:
                from datetime import date
                date.fromisoformat(p["competitor_entry_month"] + "-01")
            if p["launch_year"] > years[0] and p["opening_active"] != 0:
                raise ValueError("Opening patients before launch")
            status = progs[pid][1]["status"]
            if status != "approved" and (p["opening_active"] or p["launch_year"] < years[0]):
                raise ValueError("Investigational launch must be conditional and prospective")
            if p["type"] == "prevalence":
                for key in ("diagnosed_fraction", "eligible_fraction"):
                    bounded(p, key, 0, 1)
                bounded(p, "prevalence_pool" if pid == FCS else "high_risk_pool_multiplier", 0)
                if pid == SHTG and p.get("subtract_fcs") is not True:
                    raise ValueError("sHTG must exclude FCS")
                pool = population(inputs, ps, pid, years[0])
                if p["opening_active"] > pool * p["diagnosed_fraction"] * p["eligible_fraction"]:
                    raise ValueError("Opening patient count exceeds eligible pool")
            elif p["type"] == "incidence":
                keys = ("second_line_eligible_fraction", "third_plus_line_eligible_fraction") if p.get("flow_reference") == "treated_line" else ("incidence_eligible_fraction",)
                for key in (*keys, "prevalence_backlog_fraction"):
                    bounded(p, key, 0, 1)
                if p.get("flow_reference") == "treated_line" and p["prevalence_backlog_fraction"] != 0:
                    raise ValueError("Treatment-line flow must not add a prevalence backlog")
                bounded(p, "backlog_release_months", 1)
                if type(p["backlog_release_months"]) is not int:
                    raise ValueError("Backlog release months must be integer")
            else:
                raise ValueError(f"Unknown model type: {p['type']}")
            reference_price(inputs, p)
        cohorts = [p for pid, p in ps.items() if pid.startswith(CLL)]
        if len({p.get("flow_reference") for p in cohorts}) > 1:
            raise ValueError("CLL cohorts must use consistent flow denominators")
        keys = ("second_line_eligible_fraction", "third_plus_line_eligible_fraction") if cohorts and cohorts[0].get("flow_reference") == "treated_line" else ("incidence_eligible_fraction", "prevalence_backlog_fraction")
        for key in keys:
            if sum(p[key] for p in cohorts) > 1:
                raise ValueError("CLL cohort shares exceed total population")


def population(inputs, ps, pid, year):
    p = ps[pid]
    start = inputs["scenarios"]["forecast_start_year"]
    if pid == FCS:
        return p["prevalence_pool"] * (1 + p["annual_population_growth"]) ** (year - start)
    if pid == SHTG:
        total = metric(inputs, SHTG, "us_high_risk_population_approx") * p["high_risk_pool_multiplier"]
        total *= (1 + p["annual_population_growth"]) ** (year - start)
        return max(0, total - population(inputs, ps, FCS, year))
    if p.get("flow_reference") == "treated_line":
        return sum(metric(inputs, CLL, k) for k in ("us_cll_second_line_treatment_starts_approx", "us_cll_third_plus_line_treatment_starts_approx")) * (1 + p["annual_population_growth"]) ** (year - start)
    return metric(inputs, CLL, "us_cll_incidence_2026") * (1 + p["annual_population_growth"]) ** (year - start)


def reference_price(inputs, p):
    if p["price_reference"] == "olezarsen_annual_wac":
        return metric(inputs, FCS, "annual_wac")
    if p["price_reference"] == "jaypirca_30_day_wac_x12":
        return 12 * metric(inputs, CLL + "_US_CLL_POST_CBTKI", "comparator_30day_wac_2025")
    raise ValueError("Unknown pricing proxy")


def forecast(inputs=None, scenario="base"):
    """Return annual program rows. Investigational revenue is conditional on launch."""
    inputs = load_inputs() if inputs is None else inputs
    validate(inputs)
    cfg = inputs["scenarios"]
    first, last = cfg["forecast_start_year"], cfg["forecast_end_year"]
    ps = cfg["scenarios"][scenario]["programs"]
    rows = []
    for pid, (asset, program) in programs(inputs).items():
        p = ps[pid]
        active = p["opening_active"]
        retention = p["annual_retention"] ** (1 / 12)
        for year in range(first, last + 1):
            launched = year >= p["launch_year"]
            erosion_years = max(0, year - p["first_erosion_year"] + 1)
            nominal_price = (reference_price(inputs, p) * p["price_multiplier"]
                             * (1 + p["annual_price_growth"]) ** (year - first))
            net_price = nominal_price * (1 - p["gross_to_net"]) * (1 - p["annual_price_erosion"]) ** erosion_years
            erosion_capture = (1 - p["annual_capture_erosion"]) ** erosion_years
            elapsed = max(0, year - max(first, p["launch_year"]))
            ramp = min(1, elapsed / max(1, p["ramp_years"] - 1)) if p["ramp_years"] > 1 else 1
            capture = p["initial_capture"] + (p["peak_capture"] - p["initial_capture"]) * ramp
            raw_pool = population(inputs, ps, pid, year)
            prevalence = p["type"] == "prevalence"
            if prevalence:
                eligible = raw_pool * p["diagnosed_fraction"] * p["eligible_fraction"]
            elif p.get("flow_reference") == "treated_line":
                eligible = (metric(inputs, CLL, "us_cll_second_line_treatment_starts_approx") * p["second_line_eligible_fraction"] + metric(inputs, CLL, "us_cll_third_plus_line_treatment_starts_approx") * p["third_plus_line_eligible_fraction"]) * (1 + p["annual_population_growth"]) ** (year-first)
            else:
                eligible = raw_pool * p["incidence_eligible_fraction"]
            backlog = (0 if prevalence else metric(inputs, CLL, "us_cll_prevalence_2023")
                       * p["prevalence_backlog_fraction"])
            opening = active
            starts = stops = patient_years = backlog_offered = 0.0
            for month in range(1, 13):
                if not launched:
                    continue
                beginning = active
                survivors = beginning * retention
                share = p["brand_share_pre"]
                entry = p["competitor_entry_month"]
                if entry and f"{year:04d}-{month:02d}" >= entry:
                    share = p["brand_share_post"]
                if prevalence:
                    # Only untreated patients are eligible for new starts.
                    survivors = min(survivors, eligible)
                    monthly_start_probability = 1 - (1 - capture) ** (1 / 12)
                    new = max(0, eligible - survivors) * monthly_start_probability
                else:
                    since_launch = (year - p["launch_year"]) * 12 + month - 1
                    offered = backlog / p["backlog_release_months"] if since_launch < p["backlog_release_months"] else 0
                    backlog_offered += offered
                    new = (eligible / 12 + offered) * capture
                new *= p["access_fraction"] * share * erosion_capture
                active = survivors + new
                starts += new
                stops += beginning - survivors
                patient_years += (beginning + active) / 24
            rows.append({
                "scenario": scenario, "ticker": asset["ticker"], "asset_id": asset["asset_id"],
                "program_id": pid, "year": year, "status": program["status"],
                "revenue_basis": "US product net sales; conditional on launch" if program["status"] != "approved"
                                 else "US product net sales; illustrative commercial projection",
                "population_basis": "eligible prevalent stock" if prevalence else ("annual eligible treatment-line starts" if p.get("flow_reference") == "treated_line" else "annual eligible incident flow"),
                "raw_population": raw_pool, "eligible_population": eligible,
                "launch_backlog_offered": backlog_offered,
                "opening_active": opening, "new_starts": starts, "discontinuations": stops,
                "year_end_active": active, "patient_years": patient_years,
                "gross_annual_price_proxy": nominal_price, "net_annual_price": net_price,
                "annual_capture_before_filters": capture, "net_sales_usd": patient_years * net_price,
                "launch_year": p["launch_year"],
                "first_erosion_year": p["first_erosion_year"],
                "source_ids": ";".join(p["source_ids"]),
                "assumption_classification": cfg["classification"],
            })
    return rows


def forecast_all(inputs=None):
    inputs = load_inputs() if inputs is None else inputs
    return [row for scenario in SCENARIOS for row in forecast(inputs, scenario)]


def asset_annual(rows):
    """Aggregate disjoint indications; never apply royalties or partnership shares."""
    by = defaultdict(float)
    metadata = {}
    for r in rows:
        key = (r["scenario"], r["asset_id"], r["year"])
        by[key] += r["net_sales_usd"]
        metadata[key] = (r["revenue_basis"], r["assumption_classification"])
    return [{"scenario": s, "asset_id": a, "year": y, "net_sales_usd": value,
             "revenue_basis": metadata[s, a, y][0],
             "assumption_classification": metadata[s, a, y][1]}
            for (s, a, y), value in sorted(by.items())]


def peak_sales(rows):
    groups = defaultdict(list)
    for row in asset_annual(rows):
        groups[(row["scenario"], row["asset_id"])].append(row)
    return [max(items, key=lambda x: x["net_sales_usd"]) for items in groups.values()]


def historical_anchor(inputs=None):
    inputs = load_inputs() if inputs is None else inputs
    a = "IONS_OLEZARSEN"
    return {field: metric(inputs, a, field) for field in (
        "net_sales_fy2025", "net_sales_q3_2026", "net_sales_9m_2026", "net_sales_guidance_fy2026")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=(*SCENARIOS, "all"), default="all")
    parser.add_argument("--csv", type=Path, help="Optional annual program CSV output")
    args = parser.parse_args()
    rows = forecast_all() if args.scenario == "all" else forecast(scenario=args.scenario)
    if args.csv:
        with args.csv.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    for r in peak_sales(rows):
        print(f"{r['scenario']:>4}  {r['asset_id']:<22}  peak {r['year']}: ${r['net_sales_usd']/1e6:,.1f}m")
    print("Illustrative US product sales; NRIX conditional on launch, not partner-attributable revenue.")


if __name__ == "__main__":
    main()

