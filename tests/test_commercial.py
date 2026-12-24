"""Commercial engine regression and accounting checks (stdlib unittest)."""
import copy
import unittest

from models.commercial import (CLL, FCS, SHTG, asset_annual, forecast,
                               forecast_all, historical_anchor, load_inputs,
                               peak_sales, population, validate)


class CommercialTests(unittest.TestCase):
    def setUp(self):
        self.inputs = load_inputs()

    def test_all_rows_and_order(self):
        rows = forecast_all(self.inputs)
        self.assertEqual(len(rows), 3 * 4 * 19)
        self.assertEqual(rows, forecast_all(self.inputs))
        self.assertEqual(len(asset_annual(rows)), 3 * 2 * 19)
        peaks = {(r["asset_id"], r["scenario"]): r["net_sales_usd"] for r in peak_sales(rows)}
        for a in ("IONS_OLEZARSEN", CLL):
            self.assertLess(peaks[a, "bear"], peaks[a, "base"])
            self.assertLess(peaks[a, "base"], peaks[a, "bull"])

    def test_population_and_accounting(self):
        previous = {}
        for r in forecast_all(self.inputs):
            key = r["scenario"], r["program_id"]
            if key in previous:
                self.assertAlmostEqual(previous[key], r["opening_active"])
            previous[key] = r["year_end_active"]
            self.assertAlmostEqual(r["opening_active"] + r["new_starts"] - r["discontinuations"], r["year_end_active"])
            self.assertAlmostEqual(r["patient_years"] * r["net_annual_price"], r["net_sales_usd"])
            for field in ("patient_years", "new_starts", "discontinuations", "net_sales_usd"):
                self.assertGreaterEqual(r[field], 0)
            if r["population_basis"] == "eligible prevalent stock":
                self.assertLessEqual(r["year_end_active"], r["eligible_population"] + 1e-8)

    def test_approved_prices_not_net_wac(self):
        r = next(r for r in forecast(self.inputs) if r["program_id"] == SHTG)
        self.assertEqual(r["gross_annual_price_proxy"], 40000)
        self.assertEqual(r["net_annual_price"], 30000)
        self.assertEqual(historical_anchor(self.inputs)["net_sales_guidance_fy2026"], 50_000_000)

    def test_prelaunch_and_conditional(self):
        for r in forecast_all(self.inputs):
            if r["year"] < r["launch_year"]:
                self.assertEqual(r["net_sales_usd"], 0)
                self.assertEqual(r["new_starts"], 0)
            if r["asset_id"] == CLL:
                self.assertIn("conditional", r["revenue_basis"])

    def test_exclusion_and_finite_backlog(self):
        ps = self.inputs["scenarios"]["scenarios"]["base"]["programs"]
        self.assertEqual(population(self.inputs, ps, SHTG, 2027), 1_000_000 - ps[FCS]["prevalence_pool"])
        rows = forecast(self.inputs)
        for pid, p in ps.items():
            if pid.startswith(CLL):
                offered = sum(r["launch_backlog_offered"] for r in rows if r["program_id"] == pid)
                self.assertAlmostEqual(offered, 235781 * p["prevalence_backlog_fraction"])

    def test_competitor_and_erosion(self):
        original = forecast(self.inputs)
        changed = copy.deepcopy(self.inputs)
        p = changed["scenarios"]["scenarios"]["base"]["programs"][SHTG]
        p["brand_share_post"] = p["brand_share_pre"]
        p["annual_price_erosion"] = p["annual_capture_erosion"] = 0
        alt = forecast(changed)
        for a,b in zip(original, alt):
            if a["program_id"] == SHTG:
                self.assertLessEqual(a["net_sales_usd"], b["net_sales_usd"])
                if a["year"] >= p["first_erosion_year"]:
                    self.assertLess(a["net_annual_price"], b["net_annual_price"])

    def test_zero_capture_and_full_discount(self):
        p = self.inputs["scenarios"]["scenarios"]["base"]["programs"][SHTG]
        p["initial_capture"] = p["peak_capture"] = 0
        p["gross_to_net"] = 1
        for r in forecast(self.inputs):
            if r["program_id"] == SHTG:
                self.assertEqual(r["new_starts"], 0)
                self.assertEqual(r["net_sales_usd"], 0)

    def test_invalid_assumptions(self):
        for field, value in (("gross_to_net", 1.1), ("source_ids", ["unknown"]),
                             ("subtract_fcs", False), ("opening_active", 1e9)):
            x = copy.deepcopy(self.inputs)
            x["scenarios"]["scenarios"]["base"]["programs"][SHTG][field] = value
            with self.assertRaises(ValueError):
                validate(x)


if __name__ == "__main__":
    unittest.main()
