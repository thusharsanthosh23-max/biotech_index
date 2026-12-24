import copy
import unittest

from models.commercial import CLL, forecast, validate
from models.equity_bridge import central_and_stress, company_readiness, delay_sensitivity, load_coverage

POST=CLL+"_US_CLL_POST_CBTKI"
TRIPLE=CLL+"_US_CLL_TRIPLE_EXPOSED"


class EquityBridgeTests(unittest.TestCase):
    def test_treatment_flow_and_nonoverlap(self):
        inputs,_=load_coverage()
        subset=[r for r in forecast({k:inputs[k] for k in ("assets","market_inputs","sources","scenarios")}) if r["year"]==2030]
        post=next(r for r in subset if r["program_id"]==POST)
        triple=next(r for r in subset if r["program_id"]==TRIPLE)
        self.assertEqual(post["raw_population"],19000)
        self.assertEqual(post["eligible_population"],7200)
        self.assertEqual(triple["eligible_population"],600)
        self.assertEqual(post["launch_backlog_offered"],0)
        inputs=copy.deepcopy(inputs)
        inputs["scenarios"]["scenarios"]["base"]["programs"][TRIPLE]["third_plus_line_eligible_fraction"]=.8
        with self.assertRaises(ValueError):
            validate({k:inputs[k] for k in ("assets","market_inputs","sources","scenarios")})

    def test_central_vs_stress(self):
        r=central_and_stress()[CLL]
        c=r["central_commercial"]
        self.assertLess(c["bear"],c["base"])
        self.assertLess(c["base"],c["bull"])
        self.assertLess(r["combined_stress"]["low"],c["bear"])
        self.assertGreater(r["combined_stress"]["high"],c["bull"])
        self.assertAlmostEqual(c["base"],r["clinical_sensitivity"]["base"])
        d=delay_sensitivity()
        self.assertEqual([r["owner_rnpv_usd"] for r in d],sorted([r["owner_rnpv_usd"] for r in d],reverse=True))

    def test_no_price_target_for_incomplete_scope(self):
        r=company_readiness()
        self.assertEqual(r["NRIX"]["reported_cash_and_securities_usd"],1063087000)
        self.assertEqual(r["IONS"]["cash_less_debt_principal_usd"],538907000)
        for c in r.values():
            self.assertFalse(c["publication_ready"])
            self.assertIsNone(c["per_share_fair_value_usd"])
            self.assertIsNone(c["equity_fair_value_usd"])
            self.assertTrue(all(x["value_usd"] is None for x in c["unvalued_components"]))


if __name__=="__main__":
    unittest.main()
