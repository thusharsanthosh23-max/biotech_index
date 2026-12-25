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
            self.assertLessEqual(s['stress_low'],s['bear'])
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
        self.assertAlmostEqual(commercial_anchors(p['hibsago'])[0],19.8)
        self.assertAlmostEqual(commercial_anchors(p['hibsago'])[1],123.51428571428572)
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


class TestTenYearSOTP(unittest.TestCase):
    def test_horizon_and_residual(self):
        s,rows=calculate()
        self.assertEqual({r['year'] for r in rows},set(range(2027,2037)))
        no_tail,_=calculate(residual_multiplier=0)
        for a,b in zip(s,no_tail):
            self.assertEqual(a['forecast_end_year'],2036)
            self.assertAlmostEqual(a['operating_sotp_m'],a['explicit_period_pv_m']+a['residual_pv_m'])
            self.assertAlmostEqual(b['residual_pv_m'],0)
            self.assertAlmostEqual(a['explicit_period_pv_m'],b['explicit_period_pv_m'])
            self.assertTrue(all(x['runoff_years']<=7 for x in a['residual_components'].values()))
    def test_financing_friction_no_double_count(self):
        from models.sotp import funding_plan
        p=dict(minimum_cash_buffer_m=0,issuance_fee_fraction=0,discount_to_intrinsic=0)
        r=funding_plan({2027:-50,2028:100},0,[],p,.1,2028,0)
        self.assertTrue(r['funding_feasible_in_model'])
        self.assertAlmostEqual(r['gross_raise_m'],50)
        self.assertAlmostEqual(r['financing_friction_pv_m'],0)
        worse=funding_plan({2027:-50,2028:100},0,[],{**p,'discount_to_intrinsic':.15},.1,2028,0)
        self.assertGreater(worse['financing_friction_pv_m'],0)
        fail=funding_plan({2027:-50,2028:10},0,[],p,.1,2028,0)
        self.assertFalse(fail['funding_feasible_in_model'])
        self.assertIsNone(fail['financing_friction_pv_m'])
    def test_combo_cohort_nonoverlap(self):
        from models.sotp import combo_anchors
        _,_,c=load_sotp()
        n=c['companies']['NRIX'];a={x['id']:x for x in n['components']}
        self.assertEqual(a['frontline']['combo_calibration']['us_line_starts'],19000)
        self.assertEqual(a['btki_naive_relapsed_combo']['combo_calibration']['us_line_starts']+7200+600,19000)
        i,p,e,g=combo_anchors(a['frontline'])
        self.assertGreater(p,i)
        self.assertGreater(g,e)
    def test_reverse_dcf(self):
        from models.sotp import reverse_dcf
        s,_=calculate()
        r=next(x for x in s if x['ticker']=='IONS' and x['case']=='base')
        self.assertAlmostEqual(reverse_dcf('IONS',r['indicative_per_share'])['additional_operating_pv_m'],0,places=6)
        self.assertGreater(reverse_dcf('IONS',r['indicative_per_share']+10)['additional_constant_annual_after_tax_cf_m'],0)
