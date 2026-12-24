import copy
import unittest

from models.valuation import (commercial_and_risk, cost_schedule, load_valuation,
                              sensitivity, summarize, validate_valuation, valuation_rows)

POST="NRIX_BEXOBRUTIDEG_US_CLL_POST_CBTKI"
TRIPLE="NRIX_BEXOBRUTIDEG_US_CLL_TRIPLE_EXPOSED"


class ValuationTests(unittest.TestCase):
    def setUp(self):
        self.inputs=load_valuation()
        self.rows=valuation_rows(self.inputs)

    def test_cashflow_identity_and_discount(self):
        self.assertEqual(len(self.rows),3*3*4*34)
        for r in self.rows:
            self.assertAlmostEqual(r["expected_owner_cashflow_usd"],
                                   r["expected_owner_commercial_cashflow_usd"]-r["expected_owner_development_cost_usd"])
            self.assertAlmostEqual(r["pv_expected_owner_cashflow_usd"],r["expected_owner_cashflow_usd"]*r["discount_factor"])
            self.assertAlmostEqual(r["conditional_operating_profit_usd"],
                r["conditional_product_sales_usd"]-r["conditional_cogs_usd"]-r["conditional_sga_usd"]-r["conditional_ongoing_rd_usd"])
            self.assertGreaterEqual(r["expected_owner_commercial_tax_usd"],0)
            if r["year"]==2027:
                self.assertAlmostEqual(r["discount_factor"],1/1.1)

    def test_partner_and_stage_costs(self):
        for r in self.rows:
            if r["ticker"]=="NRIX":
                self.assertEqual(r["commercial_share"],.5)
                self.assertEqual(r["development_share"],.4)
                self.assertAlmostEqual(r["expected_owner_development_cost_usd"],.4*sum(r[k] for k in (
                    "expected_global_pivotal_cost_usd","expected_global_submission_cost_usd","expected_global_confirmation_cost_usd")))
            else:
                self.assertEqual(r["commercial_share"],1)
                self.assertEqual(r["expected_owner_development_cost_usd"],0)
                self.assertAlmostEqual(r["pv_expected_owner_cashflow_usd"],r["pv_owner_success_case_cashflow_usd"])
        base=[r for r in self.rows if r["commercial_case"]=="base" and r["clinical_case"]=="base"]
        for pid,total in ((POST,70e6),(TRIPLE,20e6)):
            subset=[r for r in base if r["program_id"]==pid]
            self.assertAlmostEqual(sum(r["expected_global_pivotal_cost_usd"] for r in subset),total)
            self.assertEqual(subset[0]["risk_weighted_product_sales_usd"],0)
            self.assertLess(subset[0]["expected_owner_cashflow_usd"],0)
        self.assertAlmostEqual(sum(r["expected_global_submission_cost_usd"] for r in base if r["program_id"]==POST),15e6*.60)
        self.assertAlmostEqual(sum(r["expected_global_confirmation_cost_usd"] for r in base if r["program_id"]==TRIPLE),15e6*.39)

    def test_zero_approval_does_not_eliminate_current_trial_cost(self):
        p=self.inputs["valuation"]["programs"][POST]
        result=cost_schedule(p,{"pathway":"traditional","gate_probabilities":{"phase3_to_submission":0},"initial_approval_pos":0},2027,2027,2030,0)
        self.assertAlmostEqual(result[0],70e6/3)
        self.assertEqual(result[1:],(0,0))

    def test_aggregation_and_scope(self):
        assets=summarize(self.rows)
        indications=summarize(self.rows,by_program=True)
        self.assertEqual(len(assets),18)
        self.assertEqual(len(indications),36)
        for a in assets:
            self.assertAlmostEqual(a["pv_expected_owner_cashflow_usd"],sum(r["pv_expected_owner_cashflow_usd"] for r in indications if all(r[k]==a[k] for k in ("asset_id","commercial_case","clinical_case"))),delta=.001)
            self.assertLess(a["terminal_sales_pct_of_peak"],.05)
        self.assertEqual(self.inputs["scenarios"]["forecast_end_year"],2045)
        self.assertEqual(max(r["year"] for r in self.rows),2060)

    def test_sensitivity(self):
        s=sensitivity(self.inputs)
        for asset in ("IONS_OLEZARSEN","NRIX_BEXOBRUTIDEG"):
            for param in ("discount_rate","cogs_delta","development_cost_multiplier"):
                v=[r["owner_rnpv_usd"] for r in s if r["asset_id"]==asset and r["parameter"]==param]
                self.assertEqual(v,sorted(v,reverse=True))
        base=[r for r in self.rows if r["commercial_case"]=="base" and r["clinical_case"]=="base"]
        for r in summarize(base):
            match=next(x for x in s if x["parameter"]=="discount_rate" and x["value"]==.1 and x["asset_id"]==r["asset_id"])
            self.assertAlmostEqual(match["owner_rnpv_usd"],r["pv_expected_owner_cashflow_usd"])

    def test_invalid_assumptions(self):
        for field,value in (("cogs_fraction",1.1),("remaining_pivotal_cost_usd",-1),("source_ids",["missing"])):
            x=copy.deepcopy(self.inputs)
            x["valuation"]["programs"][POST][field]=value
            with self.assertRaises(ValueError):
                validate_valuation(x)


if __name__=="__main__":
    unittest.main()
