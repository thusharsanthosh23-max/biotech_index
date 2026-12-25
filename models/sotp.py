"""Provisional company-level SOTP, independently inspectable cash-flow bridge."""
from __future__ import annotations
import argparse
import copy
import json
import math
from collections import defaultdict
from pathlib import Path
from models.commercial import DATA
from models.equity_bridge import load_coverage
from models.valuation import valuation_rows

CASES = ('bear','base','bull')
M = 1e6

def load_sotp(directory=DATA):
    inputs, coverage = load_coverage(directory)
    cfg = json.loads((Path(directory)/'sotp_assumptions.json').read_text())
    sources={x['source_id'] for x in inputs['sources']['sources']}
    if cfg['schema_version'] != 1 or cfg['forecast_end_year']-inputs['scenarios']['forecast_start_year']!=9 or set(cfg['companies']) != set(coverage['companies']):
        raise ValueError('SOTP schema or universe mismatch')
    for c in cfg['companies'].values():
        ids=[x['id'] for x in c['components']+c['milestones']]
        if len(ids)!=len(set(ids)):
            raise ValueError('Duplicate SOTP component')
        for x in [c,c['equity_awards'],c['historical_cost_anchor'],*c['components'],*c['milestones'],*[c[k] for k in ('spinraza','ex_us_cll') if k in c],*[p[k] for p in c['components'] for k in ('patient_calibration','royalty_calibration','combo_calibration') if k in p]]:
            if not x['source_ids'] or not set(x['source_ids'])<=sources:
                raise ValueError('Unknown SOTP source')
        for x in c['components']:
            if (x['basis'] not in ('direct','royalty','partner') or
                not 2027<=x['launch_year']<=x['peak_year']<x['erosion_start']<=2060 or
                min(x['initial_revenue_m'],x['peak_revenue_m'],x['development_budget_m'],x['ex_us_peak_sales_m'])<0 or
                not all(0<=x[k]<=1 for k in ('approval_pos','owner_margin','annual_erosion','remaining_stage_reach'))):
                raise ValueError('Invalid component assumption')
        for x in c['milestones']:
            if not 0<=x['probability']<=1 or x['amount_m']<0:
                raise ValueError('Invalid milestone')
        if not set(c['residual_protection_source_ids'])<=sources: raise ValueError('Unknown patent source')
        for p in c['components']:
            if 'combo_calibration' in p:
                q=p['combo_calibration']
                if min(q['us_line_starts'],q['ex_us_line_starts'],q['net_price_usd'],q['patient_years_per_start'])<0 or not all(0<=q[k]<=1 for k in ('eligible_access_fraction','peak_capture','initial_capture','ex_us_price_ratio','ex_us_access_ratio')):
                    raise ValueError('Invalid disjoint combination calibration')
        f=c['funding_policy']
        if f['minimum_cash_buffer_m']<0 or not 0<=f['issuance_fee_fraction']<1 or not 0<=f['discount_to_intrinsic']<1:
            raise ValueError('Invalid funding policy')
        if 'roche_milestone_category_caps_m' in c:
            caps=c['roche_milestone_category_caps_m']
            if sum(caps.values())!=1580:
                raise ValueError('Roche visible contractual cap mismatch')
            totals=defaultdict(float)
            for x in c['milestones']:
                if x.get('category') not in caps:
                    raise ValueError('Unknown Roche milestone category')
                totals[x['category']]+=x['amount_m']
            if any(v>caps[k] for k,v in totals.items()):
                raise ValueError('Roche milestone category cap exceeded')
        for p in c['components']:
            if 'patient_calibration' in p:
                q=p['patient_calibration']
                if not all(0<=q[k]<=1 for k in ('prophylaxis_fraction','age_eligible_fraction','q4w_fraction','net_fraction','initial_penetration','peak_penetration')):
                    raise ValueError('Invalid patient model')
            if 'royalty_calibration' in p and not .10<=p['royalty_calibration']['royalty_rate']<=.12:
                raise ValueError('HIBSAGO rate outside contract')
        if min(c['equity_awards'][k] for k in ('options_m','weighted_strike','rsus_m','prsus_m'))<0:
            raise ValueError('Invalid share awards')
    return inputs, coverage, cfg

def curve(year, launch, initial, peak_year, peak, erosion_start, erosion):
    if year<launch: return 0.
    if year<peak_year:
        return initial+(peak-initial)*(year-launch)/max(1,peak_year-launch)
    return peak*(1-erosion)**max(0,year-erosion_start+1)

def interpolate(year, points):
    points=sorted((int(k),v) for k,v in points.items())
    for (a,x),(b,y) in zip(points,points[1:]):
        if a<=year<=b: return x+(y-x)*(year-a)/(b-a)
    return points[0][1] if year<points[0][0] else points[-1][1]

def combo_anchors(p):
    q=p['combo_calibration']
    annual=q['net_price_usd']*q['patient_years_per_start']*q['eligible_access_fraction']/M
    us=q['us_line_starts']*annual
    ex=q['ex_us_line_starts']*annual*q['ex_us_price_ratio']*q['ex_us_access_ratio']
    return us*q['initial_capture'],us*q['peak_capture'],ex*q['initial_capture'],ex*q['peak_capture']

def commercial_anchors(p):
    """Derive annual revenue anchors only when a calibrated denominator exists."""
    if 'combo_calibration' in p: return combo_anchors(p)[:2]
    if 'patient_calibration' in p:
        q=p['patient_calibration']
        eligible=q['us_prevalence']*q['prophylaxis_fraction']*q['age_eligible_fraction']
        net=q['list_price_per_dose']*(q['q4w_fraction']*q['q4w_doses_per_year']+(1-q['q4w_fraction'])*q['q8w_doses_per_year'])*q['net_fraction']
        return eligible*net*q['initial_penetration']/M,eligible*net*q['peak_penetration']/M
    if 'royalty_calibration' in p:
        q=p['royalty_calibration']
        return q['partner_initial_sales_m']*q['royalty_rate'],q['partner_peak_sales_m']*q['royalty_rate']
    return p['initial_revenue_m'],p['peak_revenue_m']

def equity_waterfall(operating_ev,cash,basic,awards,notes):
    """Solve treasury-stock and simplified economically optimal conversion together.
    No future grant or financing modeled; conversion is a claim-value scenario,
    not a prediction of cash/share settlement at maturity.
    """
    assets=operating_ev+cash
    def claims(price):
        option=awards['options_m']*max(0,price-awards['weighted_strike'])
        common=(basic+awards['rsus_m']+awards['prsus_m'])*price+option
        senior=sum(max(n['principal_m'],n['principal_m']/n['conversion_price']*price) for n in notes)
        return common+senior
    lo,hi=0,max(0,assets)/basic+1
    for _ in range(100):
        mid=(lo+hi)/2
        if claims(mid)<assets: lo=mid
        else: hi=mid
    price=(lo+hi)/2 if assets>claims(0) else 0.
    shares=basic+awards['rsus_m']+awards['prsus_m']
    if price>0: shares+=awards['options_m']*max(0,1-awards['weighted_strike']/price)
    converted=[n for n in notes if price>n['conversion_price']]
    shares+=sum(n['principal_m']/n['conversion_price'] for n in converted)
    debt=sum(n['principal_m'] for n in notes if n not in converted)
    return price,shares,debt,[n['year'] for n in converted]

def ten_year_pilot(inputs,end):
    """Run the original indication models for exactly the explicit horizon."""
    short=copy.deepcopy(inputs)
    short['valuation']['terminal_year']=end
    short['scenarios']['forecast_end_year']=end
    return valuation_rows(short)

def residual_value(terminal_rows,c,policy,end,rate,tax,multiplier=1.):
    """Conservative finite runoff of year-10 recurring cash flows, no growth.
    Terminal asset CFs are already risk-weighted. No second approval discount.
    Corporate support scales with recurring contribution as assets run off.
    """
    comps={p['id']:p for p in c['components']}
    details={}
    base={}
    platform=0.
    for r in terminal_rows:
        id=r['component']
        if id=='unallocated_platform_cost':
            platform+=r['explicit_cash_cost_m'];continue
        if id in ('current_year_tax_reconciliation','other_collaboration_cash_proxy') or id in {x['id'] for x in c['milestones']}:
            continue
        p=comps.get(id)
        # Early options lack defensible outyear steady-state revenue.
        if p is not None and p['approval_pos']<.30: continue
        cf=r['owner_cashflow_m']+r['cash_tax_m']
        base[id]=base.get(id,0)+cf
    positive=sum(max(0,v) for v in base.values())
    # Scale overhead to terminal recurring profitable contributions, not to a zero-cost asset sum.
    support_ratio=platform/positive if positive>0 else 1.
    net=0.; gross=0.; support=0.
    for id,cf in base.items():
        p=comps.get(id,{})
        protected=p.get('protected_through',c['residual_protection'].get(id.removeprefix('ex_us_')))
        disclosed_protection=protected
        if protected is None:
            protected=end
            horizon=policy['unverified_protection_years']
        else:
            horizon=min(policy['max_years'],max(0,protected-end)+policy['post_erosion_years'])
            # Assets already past disclosed protection get only remaining runoff years.
            if protected<end: horizon=max(0,policy['post_erosion_years']-(end-protected))
        decline=max(policy['minimum_annual_decline'],p.get('annual_erosion',0))
        factor=sum((1-decline)**max(0,end+k-max(end,protected))/(1+rate)**k for k in range(1,horizon+1))
        component=cf*factor
        allocated_overhead=max(0,component)*support_ratio
        # Negative legacy contributions are retained, not silently dropped.
        pre=component-allocated_overhead
        value=pre*(1-tax) if pre>0 else pre
        details[id]={'year10_pretax_cf_m':cf,'protected_through':disclosed_protection,'runoff_years':horizon,
                     'gross_residual_at_year10_m':component,'allocated_support_at_year10_m':allocated_overhead,'net_residual_at_year10_m':value*multiplier}
        gross+=component;support+=allocated_overhead;net+=value
    return net*multiplier,details,gross,support

def funding_plan(annual,opening_cash,notes,policy,rate,end,residual_terminal):
    """Cash buffer and financing friction. No double-count of principal or future operating deficits.
    At each year end, hypothetical new equity is priced at a discount to future
    intrinsic pre-money value (remaining risk-adjusted CF + current cash - debt).
    If nonpositive, equity terms indeterminate rather than borrowing a market quote.
    """
    cash=opening_cash; raises=[]; friction=0.; ownership=1.; feasible=True
    fee=policy['issuance_fee_fraction']; haircut=policy['discount_to_intrinsic']
    first=min(annual)
    for year,cf in annual.items():
        principal=sum(n['principal_m'] for n in notes if n['year']==year)
        coupon=sum(n['principal_m']*n['coupon'] for n in notes if year<=n['year'])
        cash+=cf-principal-coupon
        if cash>=policy['minimum_cash_buffer_m']: continue
        net=policy['minimum_cash_buffer_m']-cash
        gross=net/(1-fee)
        future=sum(annual[y]/(1+rate)**(y-year) for y in annual if y>year)+residual_terminal/(1+rate)**(end-year)
        debt=sum(n['principal_m'] for n in notes if n['year']>year)
        premoney=future+cash-debt
        if premoney<=0: feasible=False; fraction=None;loss=None
        else:
            fraction=(premoney*(1-haircut))/(premoney*(1-haircut)+gross)
            loss=premoney-(premoney+net)*fraction
            # Expected transfer from legacy holders, not the raise proceeds as a fresh deduction.
            friction+=ownership*loss/(1+rate)**(year-first+1)
            ownership*=fraction
        raises.append({'year':year,'net_cash_required_m':net,'gross_raise_m':gross,'pre_money_intrinsic_m':premoney,
                       'prior_holder_fraction':fraction,'legacy_value_loss_m':loss})
        cash+=net
    return {'raises':raises,'gross_raise_m':sum(r['gross_raise_m'] for r in raises),'funding_feasible_in_model':feasible,
            'financing_friction_pv_m':friction if feasible else None,'legacy_ownership_fraction':ownership if feasible else None,
            'ending_cash_after_raises_m':cash}

def calculate(directory=DATA, *, rate=None, platform_multiplier=1., collaboration_multiplier=1., residual_multiplier=1., pilot_rows=None):
    inputs, coverage, cfg=load_sotp(directory)
    rate=inputs['valuation']['discount_rate'] if rate is None else rate
    if not math.isfinite(rate) or not 0<=rate<=1 or not math.isfinite(platform_multiplier) or platform_multiplier<0 or not math.isfinite(collaboration_multiplier) or collaboration_multiplier<0 or not math.isfinite(residual_multiplier) or residual_multiplier<0:
        raise ValueError('Invalid sensitivity')
    tax=inputs['valuation']['cash_tax_rate']
    start=inputs['scenarios']['forecast_start_year']
    end=cfg['forecast_end_year']
    pilot=ten_year_pilot(inputs,end) if pilot_rows is None else pilot_rows
    # Same clinical base for central scenarios; clinical/commercial extremes isolated.
    definitions=[(s,s,'base') for s in CASES]+[('stress_low','bear','low'),('stress_high','bull','high')]
    all_rows=[]; summaries=[]
    for ticker,c in cfg['companies'].items():
        bs=coverage['companies'][ticker]['balance_sheet']
        for label,commercial,clinical in definitions:
            mult=cfg['commercial_peak_multipliers'][commercial]
            compiled=defaultdict(list)
            def add(year,id,cf,cost=0,revenue=0,**details):
                row=dict(ticker=ticker,case=label,year=year,component=id,owner_cashflow_m=cf,
                         explicit_cash_cost_m=cost,owner_or_attributable_revenue_m=revenue,
                         pv_m=cf/(1+rate)**(year-start+1),cash_tax_m=details.pop('cash_tax_m',0),**details)
                compiled[year].append(row)
            rows=[r for r in pilot if r['ticker']==ticker and r['commercial_case']==commercial and r['clinical_case']==clinical and start<=r['year']<=end]
            for r in rows:
                weight=r['clinical_weight']; share=r['commercial_share']
                cost=((r['conditional_cogs_usd']+r['conditional_sga_usd']+r['conditional_ongoing_rd_usd'])*weight*share+r['expected_owner_development_cost_usd'])/M
                add(r['year'],r['program_id'],r['expected_owner_cashflow_usd']/M,cost,r['risk_weighted_product_sales_usd']*share/M,cash_tax_m=r['expected_owner_commercial_tax_usd']/M,conditional_global_product_sales_m=r['conditional_product_sales_usd']/M)
            if 'ex_us_cll' in c:
                e=c['ex_us_cll']
                geo=(e['major_market_2l_plus_starts']-e['us_2l_plus_starts'])/e['us_2l_plus_starts']
                for r in rows:
                    y=r['year']+e['lag_years']
                    if y>end: continue
                    # Lagged US proxy: region-specific patent and erosion dates are not yet verified.
                    ratio=e['ex_us_relative_net_price']*e['access_capture_factor']*geo
                    sales=r['risk_weighted_product_sales_usd']/M*ratio
                    royalty=sales*e['royalty_rate']
                    add(y,'ex_us_'+r['program_id'],royalty*(1-tax),0,royalty,cash_tax_m=royalty*tax,conditional_global_product_sales_m=r['conditional_product_sales_usd']/M*ratio)
            if 'spinraza' in c:
                p=c['spinraza']; paid=p['prior_payments_m']
                for y in range(start,end+1):
                    sales=p['product_sales_2027_m']*(1+(mult-1)*min(1,(y-start)/3))*(1-p['annual_erosion'])**max(0,y-p['erosion_start']+1)
                    gross=sales*p['royalty_rate']
                    due=min(sales,p['royalty_sale_eligible_sales_cap_m'])*p['royalty_rate']*(p['royalty_sale_share_2027'] if y==2027 else p['royalty_sale_share_later'])
                    payment=min(due,max(0,p['cumulative_payment_cap_m']-paid)); paid+=payment
                    license_fee=sales*p['licensor_rate']
                    retained=gross-license_fee-payment
                    # No book liability subtraction; this is net cash, with tax on positive retained royalty as an approximation.
                    add(y,'spinraza',retained-max(0,retained)*tax,license_fee,gross,royalty_sale_payment_m=payment,cash_tax_m=max(0,retained)*tax)
            for p in c['components']:
                pos=p['approval_pos']
                if clinical!='base' and pos<1: pos=min(1,pos*(.65 if clinical=='low' else 1.35))
                initial,peak=commercial_anchors(p)
                ex_initial=p['initial_revenue_m']*p['ex_us_peak_sales_m']/p['peak_revenue_m'] if p['peak_revenue_m'] else 0
                ex_peak=p['ex_us_peak_sales_m']
                if 'combo_calibration' in p: _,_,ex_initial,ex_peak=combo_anchors(p)
                for y in range(start,end+1):
                    sale=curve(y,p['launch_year'],initial,p['peak_year'],peak*mult,p['erosion_start'],p['annual_erosion'])
                    ex=curve(y,p['launch_year'],ex_initial,p['peak_year'],ex_peak*mult,p['erosion_start'],p['annual_erosion'])
                    share=.5 if p['basis']=='partner' else 1
                    dev_share=.4 if p['basis']=='partner' else 1
                    # First 25% of budget incurred regardless of final success; later costs depend on stage reach.
                    dev=0.
                    if start<=y<p['launch_year']:
                        dev=p['development_budget_m']*dev_share*(.25 if y==start else 0)
                        dev+=p['development_budget_m']*dev_share*.75*p['remaining_stage_reach']/max(1,p['launch_year']-start)
                    operating=(sale*p['owner_margin']*share+ex*.15)*pos
                    expense=sale*(1-p['owner_margin'])*share*pos+dev
                    add(y,p['id'],operating-max(0,operating)*tax-dev,expense,(sale*share+ex*.15)*pos,cash_tax_m=max(0,operating)*tax,conditional_global_product_sales_m=sale+ex if p['basis']=='partner' else 0.)
            for event in c['milestones']:
                if not start<=event['year']<=end: continue
                probability=event['probability']
                if clinical!='base': probability=min(1,probability*(.65 if clinical=='low' else 1.35))
                revenue=event['amount_m']*probability
                add(event['year'],event['id'],revenue*(1-tax),0,revenue,cash_tax_m=revenue*tax)
            for y,receipt in c['other_collaboration_receipts'].items():
                if not start<=int(y)<=end: continue
                revenue=receipt*collaboration_multiplier
                add(int(y),'other_collaboration_cash_proxy',revenue*(1-tax),0,revenue,cash_tax_m=revenue*tax)
            for y in range(start,end+1):
                explicit=sum(x['explicit_cash_cost_m'] for x in compiled[y])
                target=c['near_term_total_cash_cost_m'].get(str(y))
                residual=max(0,target-explicit) if target is not None else interpolate(y,c['residual_platform_cost_m'])
                add(y,'unallocated_platform_cost',-residual*platform_multiplier,residual*platform_multiplier)
                # Current-year consolidated taxable-income proxy, no NOL carryforwards:
                # aggregate risk-weighted cash flows, reverse only previously charged asset taxes.
                tax_paid=sum(r['cash_tax_m'] for r in compiled[y])
                pretax=sum(r['owner_cashflow_m'] for r in compiled[y])+tax_paid
                cash_tax=min(tax_paid,max(0,pretax)*tax)
                add(y,'current_year_tax_reconciliation',tax_paid-cash_tax,cash_tax_m=cash_tax-tax_paid)
            flat=[r for year in range(start,end+1) for r in compiled[year]]
            by=defaultdict(float)
            for r in flat: by[r['component']]+=r['pv_m']
            explicit_pv=sum(by.values())
            terminal,tail,gross_tail,support_tail=residual_value(compiled[end],c,cfg['residual_policy'],end,rate,tax,residual_multiplier)
            residual_pv=terminal/(1+rate)**(end-start+1)
            by['finite_residual_value']=residual_pv
            ev=explicit_pv+residual_pv
            cash=c['cash_at_valuation_m']
            price,shares,debt,converted=equity_waterfall(ev,cash,(bs['basic_shares']+bs['prefunded_warrants'])/M,c['equity_awards'],c['debt_schedule'])
            equity=ev+cash-debt
            reported_debt=bs['debt_principal_usd']/M
            if abs(sum(n['principal_m'] for n in c['debt_schedule'])-reported_debt)>1e-6:
                raise ValueError('Debt schedule does not reconcile to filing')
            cumulative=cash; minimum=cash; debt_cash=cash; minimum_after_principal=cash; first_funding_year=None
            for y in range(start,end+1):
                annual_cf=sum(r['owner_cashflow_m'] for r in compiled[y])
                cumulative+=annual_cf;minimum=min(minimum,cumulative)
                # Conservative cash settlement at maturity (even if economic conversion scenario).
                principal=sum(n['principal_m'] for n in c['debt_schedule'] if y==n['year'])
                interest=sum(n['principal_m']*n['coupon'] for n in c['debt_schedule'] if y<=n['year'])
                debt_cash+=annual_cf-principal-interest
                minimum_after_principal=min(minimum_after_principal,debt_cash)
                if debt_cash<0 and first_funding_year is None: first_funding_year=y
            annual={y:sum(r['owner_cashflow_m'] for r in compiled[y]) for y in range(start,end+1)}
            funding=funding_plan(annual,cash,c['debt_schedule'],c['funding_policy'],rate,end,terminal)
            friction=funding['financing_friction_pv_m']
            adjusted=equity_waterfall(ev-friction,cash,(bs['basic_shares']+bs['prefunded_warrants'])/M,c['equity_awards'],c['debt_schedule'])[0] if friction is not None else None
            summaries.append(dict(ticker=ticker,case=label,operating_sotp_m=ev,explicit_period_pv_m=explicit_pv,
                residual_pv_m=residual_pv,residual_value_at_year10_m=terminal,residual_components=tail,residual_gross_at_year10_m=gross_tail,residual_support_at_year10_m=support_tail,
                forecast_end_year=end,financing_adjusted_per_share=adjusted,financing_plan=funding,cash_m=cash,debt_principal_m=debt,
                modeled_shares_m=shares,raw_equity_m=equity,indicative_per_share=price,converted_note_years=converted,reported_debt_principal_m=reported_debt,
                minimum_cash_before_financing_or_debt_service_m=minimum,financing_gap_before_debt_service_m=max(0,-minimum),
                financing_gap_after_principal_and_coupon_m=max(0,-minimum_after_principal),
                first_funding_year=first_funding_year,components_pv_m=dict(by),publication_ready=False,per_share_fair_value=None,unquantified=c['unquantified'],
                classification=cfg['classification'],balance_note=c['balance_note']))
            all_rows.extend(flat)
    return summaries,all_rows

def sensitivity(directory=DATA):
    """Independent base-case cost and required-return sensitivity, no scenario compression."""
    inputs,_,_=load_sotp(directory)
    _,_,cfg=load_sotp(directory)
    pilot=ten_year_pilot(inputs,cfg['forecast_end_year'])
    result=[]
    for factor,values in (('rate',(.08,.10,.12)),('platform_multiplier',(.8,1.,1.2)),('collaboration_multiplier',(0.,1.,2.)),('residual_multiplier',(0.,1.,1.5))):
        for value in values:
            summary,_=calculate(directory,pilot_rows=pilot,**{factor:value})
            result.extend(dict(ticker=x['ticker'],factor=factor,value=value,
                               indicative_per_share=x['indicative_per_share'],financing_adjusted_per_share=x['financing_adjusted_per_share']) for x in summary if x['case']=='base')
    return result

def audit(directory=DATA):
    """Reproducible calibration diagnostics, distinct from a validated fair-value recommendation."""
    _,_,cfg=load_sotp(directory)
    summary,rows=calculate(directory)
    out={}
    for ticker,c in cfg['companies'].items():
        r=next(x for x in summary if x['ticker']==ticker and x['case']=='base')
        items={}
        for p in c['components']:
            initial,peak=commercial_anchors(p)
            items[p['id']]={'initial_revenue_m':initial,'conditional_peak_revenue_m':peak,
                'classification':'derived_from_partly_sourced_inputs' if any(k in p for k in ('patient_calibration','royalty_calibration','combo_calibration')) else 'analyst_scenario',
                'source_ids':p['source_ids'],'assumption_note':p['assumption_note']}
        benchmark={}
        if ticker=='NRIX':
            cll_ids={'frontline','btki_naive_relapsed_combo'}
            cll_sales={y:sum(x.get('conditional_global_product_sales_m',0) for x in rows if x['ticker']==ticker and x['case']=='base' and x['year']==y and ('US_CLL' in x['component'] or x['component'] in cll_ids)) for y in range(2027,cfg['forecast_end_year']+1)}
            benchmark={**c['comparables'],'modeled_conditional_cll_2036_sales_m':cll_sales[2036],
                       'model_vs_sponsor_minimum_ratio':cll_sales[2036]/c['comparables']['roche_cll_conditional_peak_sales_potential_m']}
        checks={'earliest_cash_shortfall_year':r['first_funding_year']}
        if ticker=='IONS':
            cf28=sum(x['owner_cashflow_m'] for x in rows if x['ticker']==ticker and x['case']=='base' and x['year']==2028)
            checks.update(prior_2028_cash_breakeven_objective=True,modeled_2028_cf_m=cf28,
                          note='Earlier Q2 presentation objective, before Q3 TRYNGOLZA reduction; not reaffirmed as firm current guidance.')
        else:
            checks.update(management_runway='H2 2029',note='Annual balances cannot verify intra-year funding date; opening cash is estimated.')
        out[ticker]={'reconciliation_checks':checks,'comparables':benchmark,'cost_anchor':c['historical_cost_anchor'],'equity_awards':c['equity_awards'],
            'commercial_anchors':items,'milestones':c['milestones'],'funding_gap_m':r['financing_gap_after_principal_and_coupon_m'],
            'first_funding_year':r['first_funding_year'],'residual_pv_m':r['residual_pv_m'],'financing_plan':r['financing_plan'],'unquantified':c['unquantified'],
            'publication_ready':False,'fair_value':None}
    return out

def reverse_dcf(ticker,price,directory=DATA,*,incremental_start_year=2029):
    '''Additional constant annual after-tax cash flow required to justify a user-supplied price.
    Increment is a diagnostic only (no future growth, new program cost, or financing terms implied).
    '''
    inputs,coverage,cfg=load_sotp(directory)
    if ticker not in cfg['companies'] or not math.isfinite(price) or price<0: raise ValueError('Invalid ticker or price')
    end=cfg['forecast_end_year']; start=inputs['scenarios']['forecast_start_year']
    if not start<=incremental_start_year<=end: raise ValueError('Invalid incremental cashflow start')
    rate=inputs['valuation']['discount_rate'];c=cfg['companies'][ticker];b=coverage['companies'][ticker]['balance_sheet']
    summary,_=calculate(directory)
    r=next(x for x in summary if x['ticker']==ticker and x['case']=='base')
    basic=(b['basic_shares']+b['prefunded_warrants'])/M;a=c['equity_awards']
    claims=(basic+a['rsus_m']+a['prsus_m'])*price+a['options_m']*max(0,price-a['weighted_strike'])
    claims+=sum(max(n['principal_m'],n['principal_m']/n['conversion_price']*price) for n in c['debt_schedule'])
    shortfall=claims-c['cash_at_valuation_m']-r['operating_sotp_m']
    annuity=sum(1/(1+rate)**(y-start+1) for y in range(incremental_start_year,end+1))
    return {'ticker':ticker,'hypothetical_price':price,'additional_operating_pv_m':shortfall,
            'additional_constant_annual_after_tax_cf_m':shortfall/annuity,
            'incremental_start_year':incremental_start_year,'incremental_end_year':end,'classification':'diagnostic, not forecast or price target'}

def annual_statements(directory=DATA):
    """Risk-weighted attributable economics, not GAAP financial statements."""
    summaries,rows=calculate(directory)
    result=[]
    for r in summaries:
        cash=r['cash_m']
        for y in range(2027,r['forecast_end_year']+1):
            sel=[x for x in rows if x['ticker']==r['ticker'] and x['case']==r['case'] and x['year']==y]
            cf=sum(x['owner_cashflow_m'] for x in sel);cash+=cf
            result.append(dict(ticker=r['ticker'],case=r['case'],year=y,
                attributable_revenue_m=sum(x['owner_or_attributable_revenue_m'] for x in sel),
                explicit_program_cost_m=sum(x['explicit_cash_cost_m'] for x in sel if x['component']!='unallocated_platform_cost'),
                unallocated_cost_m=sum(x['explicit_cash_cost_m'] for x in sel if x['component']=='unallocated_platform_cost'),
                tax_proxy_m=sum(x['cash_tax_m'] for x in sel),operating_cash_flow_m=cf,
                cumulative_cash_before_financing_debt_service_m=cash))
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json',type=Path)
    parser.add_argument('--sensitivity',action='store_true')
    parser.add_argument('--audit',type=Path,help='Write traceable evidence calibration report')
    parser.add_argument('--annual-csv',type=Path)
    parser.add_argument('--statements',type=Path)
    parser.add_argument('--reverse-dcf',nargs=2,metavar=('TICKER','HYPOTHETICAL_PRICE'))
    args=parser.parse_args()
    summary,rows=calculate()
    for r in summary:
        adjusted=r["financing_adjusted_per_share"]
        print(r["ticker"],r["case"],f"unfinanced known-asset indication ${r['indicative_per_share']:.2f}/share", "financing-adjusted: not estimable" if adjusted is None else f"financing-adjusted ${adjusted:.2f}/share", f"gross illustrative raises ${r['financing_plan']['gross_raise_m']:.0f}m", "NOT PUBLICATION-READY")
    if args.sensitivity: print(json.dumps(sensitivity(),indent=2))
    if args.audit: args.audit.write_text(json.dumps(audit(),indent=2)+'\n')
    if args.reverse_dcf: print(json.dumps(reverse_dcf(args.reverse_dcf[0],float(args.reverse_dcf[1])),indent=2))
    if args.statements: args.statements.write_text(json.dumps(annual_statements(),indent=2)+'\n')
    if args.json: args.json.write_text(json.dumps(summary,indent=2)+'\n')
    if args.annual_csv:
        import csv
        fields=sorted({k for r in rows for k in r})
        with args.annual_csv.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

if __name__=='__main__': main()

