import copy
import unittest

from models.clinical import (CASES, binomial_tail, clinical_probabilities, load_clinical,
                             orr_power, pfs_power, power_sensitivities, risk_weighted_sales,
                             validate_clinical)

POST = "NRIX_BEXOBRUTIDEG_US_CLL_POST_CBTKI"
TRIPLE = "NRIX_BEXOBRUTIDEG_US_CLL_TRIPLE_EXPOSED"


class ClinicalTests(unittest.TestCase):
    def setUp(self):
        self.inputs = load_clinical()

    def test_gate_math_and_approval(self):
        rows = clinical_probabilities(self.inputs)
        self.assertEqual(len(rows), 12)
        for r in rows:
            self.assertAlmostEqual(r["no_initial_approval_pos"] + r["approval_then_confirmation_failure_pos"] +
                                   r["durable_approval_pos"],1)
            if r["ticker"] == "IONS":
                self.assertEqual(r["initial_approval_pos"],1)
                self.assertEqual(r["durable_approval_pos"],1)
        lookup={(r["program_id"],r["clinical_case"]):r for r in rows}
        self.assertAlmostEqual(lookup[POST,"base"]["initial_approval_pos"],.6*.9)
        self.assertAlmostEqual(lookup[TRIPLE,"base"]["initial_approval_pos"],.6*.65)
        self.assertAlmostEqual(lookup[TRIPLE,"base"]["durable_approval_pos"],.6*.65*.85)
        for pid in (POST,TRIPLE):
            values=[lookup[pid,c]["initial_approval_pos"] for c in CASES]
            self.assertEqual(values,sorted(values))

    def test_cross_scenarios_and_review(self):
        rows = risk_weighted_sales(self.inputs)
        self.assertEqual(len(rows),3*3*4*19)
        for r in rows:
            self.assertGreaterEqual(r["risk_weighted_net_sales_usd"],0)
            self.assertLessEqual(r["risk_weighted_net_sales_usd"],r["net_sales_usd"])
            if r["year"] < r["launch_year"]:
                self.assertEqual(r["risk_weighted_net_sales_usd"],0)
            if r["ticker"] == "IONS":
                self.assertEqual(r["risk_weighted_net_sales_usd"],r["net_sales_usd"])
            if r["program_id"] == TRIPLE:
                expected=r["durable_approval_pos"] if r["year"]>=r["illustrative_confirmation_review_year"] else r["initial_approval_pos"]
                self.assertEqual(r["clinical_revenue_weight"],expected)
        self.assertEqual(len({(r["scenario"],r["clinical_case"]) for r in rows}),9)

    def test_pfs_null_and_monotonicity(self):
        self.assertAlmostEqual(pfs_power(300,1),.05)
        self.assertGreater(pfs_power(400,.75),pfs_power(200,.75))
        self.assertGreater(pfs_power(300,.65),pfs_power(300,.85))

    def test_exact_binomial(self):
        self.assertAlmostEqual(binomial_tail(3,2,.5),.5)
        r=orr_power(100,.40,.58)
        self.assertLessEqual(r["achieved_type1_error"],.025)
        self.assertGreater(binomial_tail(100,r["critical_responses"]-1,.40),.025)
        self.assertGreater(orr_power(100,.40,.70)["power"],r["power"])
        self.assertEqual(len(power_sensitivities(self.inputs)["orr"]),6)

    def test_validation(self):
        x=copy.deepcopy(self.inputs)
        x["clinical_pos"]["programs"][POST]["gates"][0]["probabilities"]["base"]=.65
        with self.assertRaises(ValueError):
            validate_clinical(x)
        x=copy.deepcopy(self.inputs)
        x["clinical_pos"]["programs"][TRIPLE]["evidence_ids"]=["balance"]
        with self.assertRaises(ValueError):
            validate_clinical(x)


if __name__ == "__main__":
    unittest.main()
