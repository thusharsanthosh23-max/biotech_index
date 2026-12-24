"""Transparent clinical/regulatory gate model and illustrative trial power sensitivities."""
from __future__ import annotations

import argparse
import json
import math
from statistics import NormalDist
from pathlib import Path

from models.commercial import DATA, SCENARIOS, forecast_all, load_inputs, programs

CASES = ("low", "base", "high")
APPROVAL_GATES = {
    "approved": (),
    "traditional": ("phase3_to_submission", "submission_to_approval"),
    "accelerated": ("pivotal_evidence_to_submission", "submission_to_accelerated_approval",
                    "confirmatory_durable_approval"),
}


def load_clinical(directory=DATA):
    directory = Path(directory)
    inputs = load_inputs(directory)
    inputs["clinical_evidence"] = json.loads((directory / "clinical_evidence.json").read_text())
    inputs["clinical_pos"] = json.loads((directory / "clinical_pos.json").read_text())
    validate_clinical(inputs)
    return inputs


def validate_clinical(inputs):
    cfg = inputs["clinical_pos"]
    evidence = inputs["clinical_evidence"]
    if cfg["schema_version"] != 1 or evidence["schema_version"] != 1:
        raise ValueError("Unsupported clinical schema")
    sources = {row["source_id"] for row in inputs["sources"]["sources"]}
    records = {row["record_id"]: row for row in evidence["records"]}
    progs = programs(inputs)
    if set(cfg["programs"]) != set(progs) or tuple(cfg["case_labels"]) != CASES:
        raise ValueError("Clinical model program or case mismatch")
    ref = cfg["historical_reference"]
    matches = [r for r in evidence["historical_pos"]
               if r["population"] == ref["population"] and r["period"] == ref["period"]]
    if len(matches) != 1 or not set(ref["source_ids"]) <= sources:
        raise ValueError("Historical reference unavailable")
    history = matches[0]
    for pid, p in cfg["programs"].items():
        status = progs[pid][1]["status"]
        if p["pathway"] not in APPROVAL_GATES:
            raise ValueError(f"Unknown pathway: {pid}")
        if (status == "approved") != (p["pathway"] == "approved"):
            raise ValueError(f"Approved status inconsistency: {pid}")
        if (not p["source_ids"] or not set(p["source_ids"]) <= sources or not p["evidence_ids"]
            or any(i not in records or pid not in records[i]["program_ids"] for i in p["evidence_ids"])):
            raise ValueError(f"Missing or mismatched clinical evidence: {pid}")
        if any(not set(records[i]["source_ids"]) <= sources for i in p["evidence_ids"]):
            raise ValueError("Unresolved evidence source")
        if tuple(g["gate"] for g in p["gates"]) != APPROVAL_GATES[p["pathway"]]:
            raise ValueError(f"Invalid gate sequence: {pid}")
        for gate in p["gates"]:
            probs = gate["probabilities"]
            if set(probs) != set(CASES):
                raise ValueError("Missing probability case")
            vals = [probs[c] for c in CASES]
            if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in vals) or vals != sorted(vals):
                raise ValueError("Invalid or unordered gate probability")
            metric = gate.get("historical_base_metric")
            if metric and probs["base"] != history[metric]:
                raise ValueError("Base rate must equal referenced historical rate")
            if not gate["rationale"]:
                raise ValueError("Gate must include rationale")
        if p["pathway"] == "accelerated":
            lag = p["confirmatory_review_lag_years"]
            if type(lag) is not int or lag < 1:
                raise ValueError("Invalid illustrative confirmation timing")


def clinical_probabilities(inputs=None):
    """Marginal approval and durable-approval probabilities by indication and case."""
    inputs = load_clinical() if inputs is None else inputs
    validate_clinical(inputs)
    rows = []
    cfg = inputs["clinical_pos"]
    for pid, p in cfg["programs"].items():
        asset, _ = programs(inputs)[pid]
        for case in CASES:
            gates = {g["gate"]: g["probabilities"][case] for g in p["gates"]}
            initial = math.prod(v for k, v in gates.items() if k != "confirmatory_durable_approval")
            durable = initial * gates.get("confirmatory_durable_approval", 1)
            rows.append({"ticker":asset["ticker"],"asset_id":asset["asset_id"],"program_id":pid,
                         "clinical_case":case,"pathway":p["pathway"],"gate_probabilities":gates,
                         "initial_approval_pos":initial,"durable_approval_pos":durable,
                         "no_initial_approval_pos":1-initial,
                         "approval_then_confirmation_failure_pos":initial-durable,
                         "classification":cfg["classification"],"source_ids":p["source_ids"]})
    return rows


def risk_weighted_sales(inputs=None, commercial_rows=None):
    """Cross all commercial scenarios with all clinical cases; keep original sales intact.

    Initial-approval weighting assumes launch in the commercial scenario's year.
    Durable adjustment is applied from an illustrative review year, conservatively
    treating failed confirmation as zero subsequent sales (not a forecast of withdrawal).
    """
    inputs = load_clinical() if inputs is None else inputs
    original = commercial_rows
    if commercial_rows is None:
        # Commercial validation expects only its four versioned inputs; preserve supplied data.
        original = forecast_all({k: inputs[k] for k in ("assets","market_inputs","scenarios","sources")})
    risks = {(r["program_id"],r["clinical_case"]):r for r in clinical_probabilities(inputs)}
    cfg = inputs["clinical_pos"]["programs"]
    rows = []
    for r in original:
        pid = r["program_id"]
        for case in CASES:
            clinical = risks[pid,case]
            lag = cfg[pid].get("confirmatory_review_lag_years")
            review_year = r["launch_year"] + lag if lag is not None else None
            weight = clinical["durable_approval_pos"] if review_year is not None and r["year"] >= review_year else clinical["initial_approval_pos"]
            rows.append({**r,"clinical_case":case,"clinical_pathway":clinical["pathway"],
                         "initial_approval_pos":clinical["initial_approval_pos"],
                         "durable_approval_pos":clinical["durable_approval_pos"],
                         "illustrative_confirmation_review_year":review_year,
                         "clinical_revenue_weight":weight,
                         "risk_weighted_net_sales_usd":r["net_sales_usd"]*weight})
    return rows


def pfs_power(events, hazard_ratio, alpha=.05, allocation=.5):
    """Two-sided normal log-rank approximation under proportional hazards."""
    if type(events) is not int or events <= 0 or hazard_ratio <= 0 or not 0 < alpha < 1 or not 0 < allocation < 1:
        raise ValueError("Invalid PFS sensitivity inputs")
    normal = NormalDist()
    z = normal.inv_cdf(1-alpha/2)
    shift = abs(math.log(hazard_ratio))*math.sqrt(events*allocation*(1-allocation))
    return normal.cdf(shift-z) + normal.cdf(-shift-z)


def binomial_tail(n, threshold, p):
    """P(X >= threshold) for integer binomial counts."""
    if type(n) is not int or n < 1 or type(threshold) is not int or not 0 <= threshold <= n+1 or not 0 <= p <= 1:
        raise ValueError("Invalid binomial inputs")
    return sum(math.comb(n,k) * p**k * (1-p)**(n-k) for k in range(threshold,n+1))


def orr_power(n, null, alternative, alpha=.025):
    """Exact one-sided binomial superiority test: hypothetical null and alternative."""
    if not 0 < alpha < 1 or not 0 <= null < 1 or not 0 <= alternative <= 1:
        raise ValueError("Invalid ORR test inputs")
    cutoff = next(k for k in range(n+2) if binomial_tail(n,k,null) <= alpha)
    return {"critical_responses":cutoff,"achieved_type1_error":binomial_tail(n,cutoff,null),
            "power":binomial_tail(n,cutoff,alternative)}


def power_sensitivities(inputs=None):
    inputs = load_clinical() if inputs is None else inputs
    cfg = inputs["clinical_pos"]["statistical_sensitivity"]
    p3, p2 = cfg["phase3"],cfg["phase2"]
    return {
        "pfs":[{"events":e,"hazard_ratio":hr,"power":pfs_power(e,hr,p3["two_sided_alpha"],p3["allocation_fraction"])}
               for e in p3["hypothetical_pfs_events"] for hr in p3["hypothetical_hazard_ratios"]],
        "orr":[{"n":p2["hypothetical_evaluable_n"],"null_orr":p0,"true_orr":p1,
                **orr_power(p2["hypothetical_evaluable_n"],p0,p1,p2["one_sided_alpha"])}
               for p0 in p2["hypothetical_null_orrs"] for p1 in p2["hypothetical_true_orrs"]],
        "notes":"Hypothetical single-endpoint statistical power only; not protocol power, p-value forecast, or clinical PoS."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--power", action="store_true", help="Show hypothetical endpoint power grids")
    args = parser.parse_args()
    inputs = load_clinical()
    for row in clinical_probabilities(inputs):
        print(row["program_id"],row["clinical_case"],
              f"initial={row['initial_approval_pos']:.1%}, durable={row['durable_approval_pos']:.1%}")
    if args.power:
        print(json.dumps(power_sensitivities(inputs),indent=2))


if __name__ == "__main__":
    main()
