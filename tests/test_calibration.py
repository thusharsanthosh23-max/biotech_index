import unittest

from models.calibration import anchor_details, calibrate_ions
from models.commercial import FCS, SHTG, SCENARIOS, forecast, load_inputs, reference_price


class CalibrationTests(unittest.TestCase):
    def test_sales_anchor_and_reproducibility(self):
        inputs = load_inputs()
        result = calibrate_ions(inputs)
        cfg = inputs["scenarios"]
        anchor = anchor_details(inputs)
        self.assertEqual(anchor["q4_guidance_implied"], 8997000)
        self.assertEqual(anchor["annualized_reference"], 36652000)
        for s in SCENARIOS:
            ps = cfg["scenarios"][s]["programs"]
            recalibrated = result["scenarios"]["scenarios"][s]["programs"]
            for pid in (FCS, SHTG):
                self.assertAlmostEqual(ps[pid]["opening_active"], recalibrated[pid]["opening_active"])
                self.assertAlmostEqual(ps[pid]["initial_capture"], recalibrated[pid]["initial_capture"])
            revenue_equiv = sum(ps[p]["opening_active"] * reference_price(inputs, ps[p]) *
                                ps[p]["price_multiplier"] * (1-ps[p]["gross_to_net"])
                                for p in (FCS, SHTG))
            self.assertAlmostEqual(revenue_equiv, anchor["annualized_reference"], places=4)
            sales = sum(r["net_sales_usd"] for r in forecast(result, s)
                        if r["program_id"] in (FCS,SHTG) and r["year"] == cfg["forecast_start_year"])
            target = anchor["annualized_reference"] * cfg["calibration"]["ions"]["target_2027_run_rate_multiples"][s]
            self.assertAlmostEqual(sales, target, delta=1)

    def test_impossible_target_rejected(self):
        inputs = load_inputs()
        inputs["scenarios"]["calibration"]["ions"]["target_2027_run_rate_multiples"]["base"] = 1000
        with self.assertRaises(ValueError):
            calibrate_ions(inputs)


if __name__ == "__main__":
    unittest.main()
