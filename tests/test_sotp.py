import unittest
from models.sotp import calculate, load_sotp, sensitivity, curve

class TestSOTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs,cls.coverage,cls.cfg=load_sotp()
        cls.summary,cls.rows=calculate()
    def test_bridge(self):
        for result in self.summary:
            r=result
            self.assertAlmostEqual(sum(r['components_pv_m'].values()),r['operating_sotp_m'])
            self.assertAlmostEqual(r['raw_equity_m'],r['operating_sotp_m']+r['cash_m']-r['debt_principal_m'])
            self.assertAlmostEqual(r['indicative_per_share'],max(0,r['raw_equity_m'])/r['modeled_shares_m'])
            self.assertFalse(r['publication_ready'])
    def test_central_range(self):
        for ticker in ('IONS','NRIX'):
            s={r['case']:r['indicative_per_share'] for r in self.summary if r['ticker']==ticker}
            self.assertLess(s['bear'],s['base'])
            self.assertLess(s['base'],s['bull'])
            self.assertLess(s['stress_low'],s['bear'])
            self.assertGreater(s['stress_high'],s['bull'])
    def test_royalty_cap(self):
        p=self.cfg['companies']['IONS']['spinraza']
        for case in ('bear','base','bull'):
            paid=sum(r['royalty_sale_payment_m'] for r in self.rows if r['ticker']=='IONS' and r['case']==case and r['component']=='spinraza')
            self.assertLessEqual(paid+p['prior_payments_m'],p['cumulative_payment_cap_m']+1e-8)
    def test_cost_reconciliation(self):
        for ticker,c in self.cfg['companies'].items():
            for year,target in c['near_term_total_cash_cost_m'].items():
                rows=[r for r in self.rows if r['ticker']==ticker and r['case']=='base' and r['year']==int(year)]
                self.assertGreaterEqual(sum(r['explicit_cash_cost_m'] for r in rows)+1e-8,target)
    def test_curve_and_cost_sensitivity(self):
        self.assertEqual(curve(2029,2030,10,2035,100,2040,.3),0)
        self.assertAlmostEqual(curve(2040,2030,10,2035,100,2040,.3),70)
        s=sensitivity()
        for ticker in ('IONS','NRIX'):
            vals=[r['indicative_per_share'] for r in s if r['ticker']==ticker and r['factor']=='platform_multiplier']
            self.assertGreater(vals[0],vals[2])
    def test_financing_gap(self):
        for r in self.summary:
            self.assertGreaterEqual(r['financing_gap_after_principal_and_coupon_m']+1e-8,r['financing_gap_before_debt_service_m'])

class TestCalibration(unittest.TestCase):
    def test_calibrated_anchors(self):
        from models.sotp import commercial_anchors,load_sotp
        _,_,cfg=load_sotp()
        p={x['id']:x for x in cfg['companies']['IONS']['components']}
        a,b=commercial_anchors(p['dawnzera'])
        self.assertGreater(a,115)
        self.assertTrue(450<b<550)
        self.assertEqual(commercial_anchors(p['hibsago']),(19.8,165.))
    def test_claims_and_conversion(self):
        from models.sotp import equity_waterfall
        awards=dict(options_m=10,weighted_strike=10,rsus_m=2,prsus_m=0)
        notes=[dict(year=2028,principal_m=100,conversion_price=20)]
        p,shares,debt,conv=equity_waterfall(500,0,10,awards,notes)
        self.assertGreater(p,20)
        self.assertEqual(debt,0)
        self.assertEqual(conv,[2028])
        self.assertAlmostEqual(p*shares,500)
        p,shares,debt,conv=equity_waterfall(110,0,10,awards,notes)
        self.assertAlmostEqual(p,10/12)
        self.assertEqual(debt,100)
    def test_no_publish_and_current_tax(self):
        from models.sotp import audit
        summary,rows=calculate()
        for r in summary:
            self.assertIsNone(r['per_share_fair_value'])
        for ticker in ('IONS','NRIX'):
            self.assertFalse(audit()[ticker]['publication_ready'])
            for year in range(2027,2061):
                rs=[r for r in rows if r['ticker']==ticker and r['year']==year and r['case']=='base']
                self.assertGreaterEqual(sum(r['cash_tax_m'] for r in rs)+1e-8,0)
