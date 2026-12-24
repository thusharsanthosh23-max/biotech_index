"""Reproduce the IONS revenue anchor and solve initial adoption; no external dependencies."""
from __future__ import annotations

import argparse
import copy
import json

from models.commercial import DATA, FCS, SHTG, SCENARIOS, forecast, historical_anchor, load_inputs, reference_price


def anchor_details(inputs):
    history = historical_anchor(inputs)
    q3 = history["net_sales_q3_2026"]
    q4_implied = history["net_sales_guidance_fy2026"] - history["net_sales_9m_2026"]
    if q3 <= 0 or q4_implied <= 0:
        raise ValueError("Invalid sales anchor; review reported results and guidance")
    return {"q3_actual": q3, "q4_guidance_implied": q4_implied,
            "annualized_reference": 2 * (q3 + q4_implied)}


def calibrate_ions(inputs):
    """Return copied inputs with IONS openings and sHTG first-year capture recalculated.

    This is a revenue-anchor reconciliation, not a statistical fit: the first-year
    targets, assumed mix, and net price are judgment inputs. Re-run after changing
    those assumptions or the source data.
    """
    calibrated = copy.deepcopy(inputs)
    cfg = calibrated["scenarios"]
    knobs = cfg["calibration"]["ions"]
    reference = anchor_details(calibrated)["annualized_reference"]
    fcs_mix = knobs["fcs_opening_revenue_fraction"]
    if not 0 <= fcs_mix <= 1:
        raise ValueError("Invalid FCS opening revenue mix")
    first = cfg["forecast_start_year"]
    for scenario in SCENARIOS:
        ps = cfg["scenarios"][scenario]["programs"]
        for pid, fraction in ((FCS, fcs_mix), (SHTG, 1 - fcs_mix)):
            p = ps[pid]
            net = reference_price(calibrated, p) * p["price_multiplier"] * (1 - p["gross_to_net"])
            if net <= 0:
                raise ValueError("Positive net price required to reconcile opening exposures")
            p["opening_active"] = reference * fraction / net
        p = ps[SHTG]
        target = reference * knobs["target_2027_run_rate_multiples"][scenario]
        def sales_at(capture):
            p["initial_capture"] = capture
            return sum(r["net_sales_usd"] for r in forecast(calibrated, scenario)
                       if r["year"] == first and r["program_id"] in (FCS, SHTG))
        lo, hi = 0.0, p["peak_capture"]
        if not sales_at(lo) <= target <= sales_at(hi):
            raise ValueError(f"{scenario}: first-year sales target outside feasible adoption interval")
        for _ in range(45):
            mid = (lo + hi) / 2
            if sales_at(mid) < target:
                lo = mid
            else:
                hi = mid
        p["initial_capture"] = (lo + hi) / 2
    return calibrated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Persist recalculated scenario assumptions")
    args = parser.parse_args()
    inputs = load_inputs()
    output = calibrate_ions(inputs)
    print(json.dumps(anchor_details(inputs), indent=2))
    for scenario in SCENARIOS:
        ps = output["scenarios"]["scenarios"][scenario]["programs"]
        rows = forecast(output, scenario)
        sales = sum(r["net_sales_usd"] for r in rows if r["year"] == output["scenarios"]["forecast_start_year"]
                    and r["program_id"] in (FCS,SHTG))
        print(scenario, "2027 sales", round(sales), "sHTG initial capture", round(ps[SHTG]["initial_capture"], 6))
    if args.write:
        (DATA / "scenarios.json").write_text(json.dumps(output["scenarios"], indent=2) + "\n")


if __name__ == "__main__":
    main()
