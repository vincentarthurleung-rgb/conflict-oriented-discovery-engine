"""Scenario estimates from measured reference bodies; never spend authorization."""
from decimal import Decimal
from math import ceil
from pathlib import Path
import json
from .storage import atomic,file_hash


def estimate(reference,output):
    reference=Path(reference).resolve();output=Path(output).resolve();output.mkdir(exist_ok=True,parents=True)
    inventory=json.loads((reference/'summary.json').read_text())
    access=json.loads((reference/'access_diagnostics.json').read_text())
    if not access['metadata_and_access_inventory_complete']:raise ValueError('finish_reference_dispositions_before_budget_proposal')
    n=inventory['download_success'];windows=inventory['verified_source_windows']
    eligible_windows=inventory.get('v3_dispatch_eligible_windows',windows)
    def price(tokens_in,tokens_out):return (Decimal(tokens_in)*Decimal('.30')+Decimal(tokens_out)*Decimal('1.20'))/Decimal(1000000)
    scenarios=[]
    # These are explicit workload assumptions, never extracted findings or a
    # promise of model output/qualification. High alignment can be quadratic.
    for label,per_paper,fraction,conflict_fraction in (
        ('low_admission',2,Decimal('.10'),Decimal('.01')),
        ('moderate_admission',5,Decimal('.25'),Decimal('.05')),
        ('all_aligned_upper_workload',10,Decimal('1'),Decimal('1'))):
        native=n*per_paper;qualified=int(Decimal(native)*fraction)
        pairs=qualified*(qualified-1)//2  # conservative: does not subtract same-paper pairs
        opposed=min(pairs,ceil(Decimal(pairs)*conflict_fraction))
        requests={'planner':2,'builder':windows,'quality_at_most':windows,'V3_at_most':eligible_windows,
            'core_context_review_at_most':4*native,'B3_at_most':native,
            'B4_batches_at_most':ceil(pairs/20),'pair_review_at_most':2*opposed}
        total=(2*price(1500,2000)+windows*(price(6000,2000)+price(10000,2000))+eligible_windows*price(15000,6000)+
            native*(4*price(4500,2000)+price(4500,2000))+ceil(pairs/20)*price(12000,6000)+2*opposed*price(7000,3500))
        logical=sum(requests.values())
        scenarios.append({'name':label,'assumed_native_records_per_ready_paper':per_paper,'assumed_native_records':native,
            'assumed_admitted_records':qualified,'candidate_pairs_upper_for_this_assumption':pairs,
            'assumed_pairs_reaching_L4':opposed,'logical_requests':logical,'requests_by_stage':requests,
            'scenario_tokens_cost_usd':str(total.quantize(Decimal('.01'))),
            'configured_token_reservation_ceiling_usd_no_retries':str((Decimal(logical)*price(131072,32768)).quantize(Decimal('.01')))})
    result={'schema_version':'exhaustive_reference_cost_estimate_v1','reference_summary_sha256':file_hash(reference/'summary.json'),
        'reference_candidates':inventory['retrieved_candidates'],'reference_processing_ready_fulltexts':n,
        'reference_processing_ready_windows':windows,
        'reference_v3_preflight_blocked_windows':inventory.get('v3_preflight_blocked_windows'),
        'reference_window_routing_domain':inventory.get('reference_window_routing_domain'),
        'reference_v3_dispatch_eligible_windows':eligible_windows,'reference_ready_body_chars':inventory['body_chars'],
        'reference_is_not_autonomous_search_input':True,'autonomous_workload_may_differ':True,
        'logical_request_formula':'P + W + Q + E + 5R + ceil(K / batch_size) + 2C; Q <= W, E <= V3-preflight-eligible windows; Core/Context/L4 calls are conditional',
        'variables':{'P':'planner requests','W':'source windows','Q':'Quality requests after Builder candidates','E':'V3 requests after original preflight/Quality gates','R':'retained native records','K':'qualified cross-paper proposition candidates','C':'candidates actually reaching pair review'},
        'peak_cache_miss_input_usd_per_million':'0.30','peak_output_usd_per_million':'1.20',
        'pricing_url':'https://api-docs.deepseek.com/quick_start/pricing/',
        'max_request_reserved_usd':str(price(131072,32768)),
        'scenarios':scenarios,'recommended_initial_task_cap_usd':'200','alternative_initial_task_cap_usd':'100',
        'budget_exhaustion':'Pause with durable remaining queue; no automatic cap increase or new budget ledger',
        'retries':'At most two attempts for a logical request; unknown send blocks automatic resend; retry cost is additional within the same cap',
        'assumptions':'Scenario token sizes and observation/admission rates are hypothetical. No paid extraction has run. Pair alignment can make full-task cost much larger.',
        'scientific_acceptance':'NOT_EXECUTED','model_calls':0,'approved':False}
    atomic(output/'estimate.json',result)
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--reference',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();print(json.dumps(estimate(a.reference,a.output),ensure_ascii=False))
