"""Indication-level DCF/rNPV with stage-reach development costs and partner economics."""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from models.clinical import CASES, clinical_probabilities, load_clinical, risk_weighted_sales, validate_clinical
from models.commercial import DATA, SCENARIOS, forecast_all, programs

OPERATING_FRACTIONS = ("cogs_fraction", "variable_sga_fraction", "ongoing_medical_rd_fraction",
                       "net_reinvestment_fraction")
COST_FIELDS = ("launch_support_annual_usd", "remaining_pivotal_cost_usd",
               "submission_cmc_cost_usd", "incremental_confirmatory_cost_usd")


def load_valuation(directory=DATA):
    directory = Path(directory)
    inputs = load_clinical(directory)
    inputs["valuation"] = json.loads((directory / "valuation.json").read_text())
    validate_valuation(inputs)
    return inputs


def validate_valuation(inputs):
    validate_clinical(inputs)
    cfg = inputs["valuation"]
    if cfg["schema_version"] != 1:
        raise ValueError("Unsupported valuation schema")
    first = inputs["scenarios"]["forecast_start_year"]
    if cfg["valuation_date"] != f"{first-1}-12-31" or type(cfg["terminal_year"]) != int or cfg["terminal_year"] < inputs["scenarios"]["forecast_end_year"]:
        raise ValueError("Valuation date or forecast horizon mismatch")
    if not 0 <= cfg["discount_rate"] <= 1 or not 0 <= cfg["cash_tax_rate"] <= 1:
        raise ValueError("Invalid discount or tax rate")
    sources = {s["source_id"] for s in inputs["sources"]["sources"]}
    if not set(cfg["tax_source_ids"]) <= sources or not set(cfg["cost_benchmarks"]["source_ids"]) <= sources:
        raise ValueError("Unknown valuation evidence source")
    progs = programs(inputs)
    if set(cfg["programs"]) != set(progs):
        raise ValueError("Valuation coverage mismatch")
    for pid, p in cfg["programs"].items():
        for key in OPERATING_FRACTIONS + COST_FIELDS:
            x = p[key]
            if type(x) not in (int,float) or not math.isfinite(x) or x < 0 or (key in OPERATING_FRACTIONS and x > 1):
                raise ValueError(f"Invalid {pid} {key}")
        if sum(p[k] for k in OPERATING_FRACTIONS) > 1:
            raise ValueError("Operating/reinvestment fractions exceed revenue")
        if type(p["launch_support_years"]) is not int or p["launch_support_years"] < 0 or not p["source_ids"] or not set(p["source_ids"]) <= sources:
            raise ValueError("Invalid launch costs or source IDs")
        pathway = inputs["clinical_pos"]["programs"][pid]["pathway"]
        if pathway == "approved" and any(p[k] for k in COST_FIELDS[1:]):
            raise ValueError("Approved pilot indication has unexpected preapproval budget")
        if pathway != "accelerated" and p["incremental_confirmatory_cost_usd"]:
            raise ValueError("Confirmation budget assigned to nonaccelerated program")
        for case in inputs["scenarios"]["scenarios"].values():
            launch = case["programs"][pid]["launch_year"]
            if pathway != "approved" and not first < launch <= cfg["terminal_year"]:
                raise ValueError("Investigational launch outside modeled development horizon")
            if pathway == "accelerated" and launch + inputs["clinical_pos"]["programs"][pid]["confirmatory_review_lag_years"] > cfg["terminal_year"]:
                raise ValueError("Confirmation review falls beyond horizon")
        rights=progs[pid][0]["rights"]
        if rights["model"] == "profit_share_royalty":
            for key in ("nurix_us_profit_loss_share","nurix_global_development_cost_share"):
                if not 0 <= rights[key] <= 1:
                    raise ValueError("Invalid contractual share")
        elif rights["model"] != "direct_product_sales":
            raise ValueError("Unknown rights model")


def commercial_and_risk(inputs):
    """Extend the existing finite commercial model without changing saved assumptions."""
    extended = {k:copy.deepcopy(inputs[k]) for k in ("assets","market_inputs","sources","scenarios")}
    extended["scenarios"]["forecast_end_year"] = inputs["valuation"]["terminal_year"]
    return risk_weighted_sales(inputs,forecast_all(extended))


def cost_schedule(p, risk, year, start, launch, lag, dev_multiplier=1):
    """Return nominal stage budgets and reach-weighted expected spending.

    Current pivotal costs are incurred regardless of eventual approval; submission
    costs depend on reaching submission, and confirmation costs require initial AA.
    """
    ongoing = filing = confirmation = 0.0
    path = risk["pathway"]
    gates = risk["gate_probabilities"]
    if path != "approved":
        if start <= year < launch:
            # Spend remaining pivotal budget through prelaunch period, evenly,
            # including filing year because ongoing study closeout can overlap.
            ongoing = p["remaining_pivotal_cost_usd"] / (launch-start)
        if year == launch-1:
            filing = p["submission_cmc_cost_usd"]
        if path == "accelerated" and launch <= year < launch+lag:
            confirmation = p["incremental_confirmatory_cost_usd"]/lag
    submission_weight = gates.get("phase3_to_submission",gates.get("pivotal_evidence_to_submission",1))
    return (ongoing*dev_multiplier,filing*dev_multiplier*submission_weight,
            confirmation*dev_multiplier*risk["initial_approval_pos"])


def valuation_rows(inputs=None, *, discount_rate=None, cogs_delta=0, development_cost_multiplier=1, risk_rows=None):
    """Cross commercial and clinical cases; return annual owner and undivided cash flows."""
    inputs=load_valuation() if inputs is None else inputs
    validate_valuation(inputs)
    cfg=inputs["valuation"]
    rate=cfg["discount_rate"] if discount_rate is None else discount_rate
    if not math.isfinite(rate) or not 0 <= rate <= 1 or not math.isfinite(cogs_delta) or not math.isfinite(development_cost_multiplier) or development_cost_multiplier<0:
        raise ValueError("Invalid sensitivity inputs")
    first=inputs["scenarios"]["forecast_start_year"]
    tax=cfg["cash_tax_rate"]
    risks={(r["program_id"],r["clinical_case"]):r for r in clinical_probabilities(inputs)}
    ports=programs(inputs)
    original=commercial_and_risk(inputs) if risk_rows is None else risk_rows
    rows=[]
    for r in original:
        pid=r["program_id"]
        p=cfg["programs"][pid]
        asset,_=ports[pid]
        rights=asset["rights"]
        partner=rights["model"]=="profit_share_royalty"
        op_share=rights["nurix_us_profit_loss_share"] if partner else 1
        dev_share=rights["nurix_global_development_cost_share"] if partner else 1
        cogs_rate=p["cogs_fraction"]+cogs_delta
        if not 0<=cogs_rate<=1 or cogs_rate+sum(p[k] for k in OPERATING_FRACTIONS[1:])>1:
            raise ValueError("Invalid sensitized cost fraction")
        sales=r["net_sales_usd"]
        weight=r["clinical_revenue_weight"]
        launch=r["launch_year"]
        year=r["year"]
        commercial_fixed=p["launch_support_annual_usd"] if launch<=year<launch+p["launch_support_years"] else 0
        cogs=sales*cogs_rate
        sga=sales*p["variable_sga_fraction"]+commercial_fixed
        medical=sales*p["ongoing_medical_rd_fraction"]
        operating_profit=sales-cogs-sga-medical
        reinvest=sales*p["net_reinvestment_fraction"]
        # Tax only positive conditional operating profit, no NOL/tax shield.
        conditional_owner_tax=max(0,operating_profit*op_share)*tax
        conditional_owner_commercial_cf=(operating_profit-reinvest)*op_share-conditional_owner_tax
        risk=risks[pid,r["clinical_case"]]
        lag=inputs["clinical_pos"]["programs"][pid].get("confirmatory_review_lag_years",0)
        ongoing,submission,confirmation=cost_schedule(p,risk,year,first,launch,lag,development_cost_multiplier)
        global_dev=ongoing+submission+confirmation
        owner_dev=global_dev*dev_share
        owner_commercial=conditional_owner_commercial_cf*weight
        owner_cf=owner_commercial-owner_dev
        undivided_cf=(operating_profit-max(0,operating_profit)*tax-reinvest)*weight-global_dev
        # Compare full successful path, ignoring clinical gate failures; do not multiply costs by approval PoS.
        full_risk={**risk,"initial_approval_pos":1,"gate_probabilities":{k:1 for k in risk["gate_probabilities"]}}
        full_cost=sum(cost_schedule(p,full_risk,year,first,launch,lag,development_cost_multiplier))*dev_share
        success_cf=conditional_owner_commercial_cf-full_cost
        discount=(1+rate)**(-(year-first+1))
        rows.append({
            "asset_id":r["asset_id"],"ticker":r["ticker"],"program_id":pid,
            "commercial_case":r["scenario"],"clinical_case":r["clinical_case"],"year":year,
            "conditional_product_sales_usd":sales,"clinical_weight":weight,
            "risk_weighted_product_sales_usd":sales*weight,
            "conditional_cogs_usd":cogs,"conditional_sga_usd":sga,"conditional_ongoing_rd_usd":medical,
            "conditional_operating_profit_usd":operating_profit,"conditional_net_reinvestment_usd":reinvest,
            "commercial_share":op_share,"development_share":dev_share,
            "expected_owner_commercial_tax_usd":conditional_owner_tax*weight,
            "expected_global_pivotal_cost_usd":ongoing,"expected_global_submission_cost_usd":submission,
            "expected_global_confirmation_cost_usd":confirmation,"expected_owner_development_cost_usd":owner_dev,
            "expected_owner_commercial_cashflow_usd":owner_commercial,"expected_owner_cashflow_usd":owner_cf,
            "owner_success_case_cashflow_usd":success_cf,"discount_rate":rate,"discount_factor":discount,
            "pv_expected_owner_cashflow_usd":owner_cf*discount,"pv_owner_success_case_cashflow_usd":success_cf*discount,
            "pv_undivided_us_cashflow_less_global_dev_usd":undivided_cf*discount,
            "pv_owner_development_cost_usd":owner_dev*discount,"pv_owner_commercial_cashflow_usd":owner_commercial*discount,
            "scope":cfg["scope_note"],"classification":cfg["classification"]
        })
    return rows


def summarize(rows, *, by_program=False):
    """Sum disjoint indications (or report individually); preserve tail and ownership economics."""
    by=defaultdict(lambda:defaultdict(float))
    peak=defaultdict(lambda:defaultdict(float))
    terminal=defaultdict(lambda:defaultdict(float))
    for r in rows:
        key=(r["asset_id"],r["commercial_case"],r["clinical_case"],r["program_id"] if by_program else None)
        a=by[key]
        for field in ("pv_expected_owner_cashflow_usd","pv_owner_success_case_cashflow_usd",
                      "pv_undivided_us_cashflow_less_global_dev_usd","pv_owner_development_cost_usd",
                      "pv_owner_commercial_cashflow_usd"):
            a[field]+=r[field]
        if r["year"]>2045:
            a["pv_post_2045_owner_cashflow_usd"]+=r["pv_expected_owner_cashflow_usd"]
        peak[key][r["year"]]+=r["conditional_product_sales_usd"]
        terminal[key][r["year"]]+=r["expected_owner_cashflow_usd"]
    return [{"asset_id":k[0],"commercial_case":k[1],"clinical_case":k[2],**({"program_id":k[3]} if by_program else {}),**v,
             "terminal_year":max(peak[k]),"terminal_sales_pct_of_peak":peak[k][max(peak[k])]/max(peak[k].values()) if max(peak[k].values()) else 0,
             "final_year_expected_owner_cashflow_usd":terminal[k][max(terminal[k])]}
            for k,v in sorted(by.items())]


def sensitivity(inputs=None):
    """One-way sensitivity at base commercial/base clinical, not a joint distribution."""
    inputs=load_valuation() if inputs is None else inputs
    cfg=inputs["valuation"]["sensitivity"]
    base=[r for r in commercial_and_risk(inputs) if r["scenario"]=="base" and r["clinical_case"]=="base"]
    out=[]
    for param,values in (("discount_rate",cfg["discount_rates"]),("cogs_delta",cfg["cogs_delta"]),
                         ("development_cost_multiplier",cfg["development_cost_multipliers"])):
        for v in values:
            for row in summarize(valuation_rows(inputs,risk_rows=base,**{param:v})):
                out.append({"asset_id":row["asset_id"],"parameter":param,"value":v,
                            "owner_rnpv_usd":row["pv_expected_owner_cashflow_usd"]})
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv",type=Path,help="Write annual cash flow rows")
    parser.add_argument("--sensitivity",action="store_true")
    args=parser.parse_args()
    inputs=load_valuation()
    rows=valuation_rows(inputs)
    print("Central commercial cases (clinical PoS held at base):")
    for row in summarize(rows):
        if row["clinical_case"] == "base":
            print(row["asset_id"],row["commercial_case"],row["clinical_case"],
                  f"owner DCF/rNPV: ${row['pv_expected_owner_cashflow_usd']/1e6:,.1f}m",
                  f"success-only DCF: ${row['pv_owner_success_case_cashflow_usd']/1e6:,.1f}m")
    print("Combined clinical/commercial stress cases (not central valuation range):")
    for row in summarize(rows):
        if (row["commercial_case"],row["clinical_case"]) in (("bear","low"),("bull","high")):
            print(row["asset_id"],row["commercial_case"],row["clinical_case"], f"owner DCF/rNPV: ${row['pv_expected_owner_cashflow_usd']/1e6:,.1f}m")
    if args.csv:
        with args.csv.open("w",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    if args.sensitivity:
        print(json.dumps(sensitivity(inputs),indent=2))
    print("Partial asset valuation only; excludes ex-US, milestones, corporate cash/debt and other assets.")


if __name__=="__main__":
    main()

