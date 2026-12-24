"""Separate central asset range and clinical stress; gate incomplete equity targets."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from models.commercial import DATA
from models.valuation import load_valuation, summarize, valuation_rows


def load_coverage(directory=DATA):
    directory=Path(directory)
    inputs=load_valuation(directory)
    coverage=json.loads((directory/"company_valuation_coverage.json").read_text())
    sources={r["source_id"] for r in inputs["sources"]["sources"]}
    if coverage["schema_version"]!=1:
        raise ValueError("Unsupported company coverage schema")
    assets={a["ticker"]:a["asset_id"] for a in inputs["assets"]["assets"]}
    if set(coverage["companies"])!=set(assets):
        raise ValueError("Company coverage mismatch")
    for ticker,item in coverage["companies"].items():
        if item["pilot_asset_id"]!=assets[ticker]:
            raise ValueError("Pilot asset mismatch")
        for r in [item["balance_sheet"],item["observations"],*item["required_components"]]:
            if not r["source_ids"] or not set(r["source_ids"])<=sources:
                raise ValueError("Invalid coverage source")
        if len({r["id"] for r in item["required_components"]})!=len(item["required_components"]):
            raise ValueError("Duplicate coverage component")
        if any(r["status"]!="unvalued" or r["value_usd"] is not None for r in item["required_components"]):
            raise ValueError("Coverage audit only: validated full SOTP computation not yet implemented")
    return inputs,coverage


def central_and_stress(inputs=None):
    """Central operating range holds clinical probabilities fixed; stress separately."""
    inputs=load_valuation() if inputs is None else inputs
    by={(r["asset_id"],r["commercial_case"],r["clinical_case"]):r["pv_expected_owner_cashflow_usd"]
        for r in summarize(valuation_rows(inputs))}
    return {asset:{
        "central_commercial":{s:by[asset,s,"base"] for s in ("bear","base","bull")},
        "clinical_sensitivity":{c:by[asset,"base",c] for c in ("low","base","high")},
        "combined_stress":{"low":by[asset,"bear","low"],"high":by[asset,"bull","high"]},
        "classification":"partial asset only; central cases not confidence bounds"
    } for asset in sorted({a for a,_,_ in by})}


def delay_sensitivity(inputs=None):
    """Independent 1y/2y conditional launch delay at base adoption and clinical case."""
    import copy
    inputs=load_valuation() if inputs is None else inputs
    results=[]
    for delay in (0,1,2):
        trial=copy.deepcopy(inputs)
        for p in trial["scenarios"]["scenarios"]["base"]["programs"].values():
            if p["type"]=="incidence":
                p["launch_year"]+=delay
        for row in summarize(valuation_rows(trial)):
            if row["commercial_case"]=="base" and row["clinical_case"]=="base" and row["asset_id"].startswith("NRIX"):
                results.append({"conditional_delay_years":delay,"owner_rnpv_usd":row["pv_expected_owner_cashflow_usd"],
                  "notes":"Fixed remaining development budget spread over longer horizon; incremental delay spending not captured."})
    return results


def company_readiness(directory=DATA):
    """Expose dated cash/debt and unvalued items; no equity value until full reconciliation."""
    inputs,coverage=load_coverage(directory)
    cases=central_and_stress(inputs)
    result={}
    for ticker,c in coverage["companies"].items():
        b=c["balance_sheet"]
        cash=b["cash_and_equivalents_usd"]+b["marketable_securities_usd"]
        result[ticker]={"balance_sheet_as_of":b["as_of"],"valuation_date":inputs["valuation"]["valuation_date"],
            "reported_cash_and_securities_usd":cash,"reported_debt_principal_usd":b["debt_principal_usd"],
            "cash_less_debt_principal_usd":cash-b["debt_principal_usd"],
            "royalty_sale_liability_book_usd":b["royalty_sale_liability_book_usd"],
            "basic_plus_prefunded_shares_snapshot":b["basic_shares"]+b["prefunded_warrants"],
            "partial_asset_cases":cases[c["pilot_asset_id"]],"observations":c["observations"],
            "unvalued_components":c["required_components"],"publication_ready":False,
            "equity_fair_value_usd":None,"per_share_fair_value_usd":None,
            "notes":"Reported balance sheet and modeled asset values have different dates; no additive fair-value floor. Other commercial/clinical programs, partner economics, central costs, debt conversion and dilution require reconciliation."}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay",action="store_true")
    args=parser.parse_args()
    print(json.dumps(company_readiness(),indent=2))
    if args.delay:
        print(json.dumps(delay_sensitivity(),indent=2))


if __name__=="__main__":
    main()
