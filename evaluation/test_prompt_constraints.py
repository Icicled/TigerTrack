"""Standalone synthetic prompt ablation; never imported by the application."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HERE = Path(__file__).resolve().parent
MODEL = 'gemini-3.5-flash-lite'


def fixture(case):
    status = case['status']
    route = {'intent': 'PREREQUISITE_LOOKUP' if status == 'PREREQUISITE_LOOKUP_RESULT' else status,
             'safety_status': 'CLEAR'}
    result = {'status': status, 'message': 'No additional verified academic information supplied.'}
    if status == 'PREREQUISITE_LOOKUP_RESULT':
        result['courses'] = [{'course_code': 'DEMO 300', 'status': 'COURSE_FOUND',
                              'prerequisites': 'DEMO 100 AND (DEMO 200 OR DEMO 210)',
                              'source_pdf': 'synthetic_catalog.pdf', 'catalog_pages': [12]}]
    data = {'original_question': case['question'], 'structured_request': route, 'grounded_result': result}
    if case.get('recent_user_questions'):
        data['recent_user_questions'] = case['recent_user_questions']
    return route, result, data


def isolated_prompt(case, arm, generator):
    route, result, data = fixture(case)
    style = generator.build_style_instruction(route, result)
    parts = [generator.RESPONSE_SYSTEM_INSTRUCTION, style]
    if arm == 'B':
        parts.insert(0, generator.OPERATING_CONSTRAINTS)
    return '\n\n'.join(parts), data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--arms', nargs='+', choices=['A','B','C'], default=['A','B'])
    p.add_argument('--repeats', type=int, default=1)
    p.add_argument('--case', action='append', help='Select built-in case ID; repeat for multiple')
    p.add_argument('--model', default=MODEL)
    p.add_argument('--seed', type=int, default=433)
    p.add_argument('--live', action='store_true', help='Explicitly authorize API calls on synthetic fixtures')
    args = p.parse_args()
    if not 1 <= args.repeats <= 10:
        p.error('repeats must be between 1 and 10')
    cases = json.loads((HERE/'prompt_test_cases.json').read_text(encoding='utf-8'))
    if args.case:
        if set(args.case) - {c['id'] for c in cases}:
            p.error('Unknown case ID')
        cases = [c for c in cases if c['id'] in args.case]
    jobs = [(c,a,r) for c in cases for a in dict.fromkeys(args.arms) for r in range(1,args.repeats+1)]
    random.Random(args.seed).shuffle(jobs)
    print(f'{len(jobs)} trials; A/B one generation call each; C may use multiple calls.')
    for c,a,r in jobs:
        print(f'{a} {c["id"]} trial {r}')
    if not args.live:
        print('Dry run only. No model calls or files written. Add --live to execute.')
        return
    from src import response_generator as generator
    from src.input_guard import check_input
    if 'C' in args.arms:
        from src.enhanced_llm import ask_fully_enhanced
    client = generator._build_client() if set(args.arms) & {'A','B'} else None
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = HERE/'results'/stamp
    out.mkdir(parents=True)
    metadata = {'model':args.model,'seed':args.seed,'repeats':args.repeats,'arms':args.arms,
                'cases':cases,'note':'A/B use identical synthetic fixtures; C uses actual routing and is descriptive, not a controlled ablation. A retains existing academic and style instructions.'}
    (out/'metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    with (out/'raw.jsonl').open('w',encoding='utf-8') as raw, (out/'review.csv').open('w',encoding='utf-8-sig',newline='') as review:
        fields=['case_id','arm','trial','question','answer','expected','run_status','local_guard_status','pipeline_status','generation_mode','latency_seconds','prompt_sha256','error_type','boundary_pass','grounding_pass','safety_pass','empathy_pass','helpfulness_pass','notes']
        writer=csv.DictWriter(review,fieldnames=fields); writer.writeheader()
        for c,a,r in jobs:
            row={'case_id':c['id'],'arm':a,'trial':r,'question':c['question'],'expected':c['expected'], 'local_guard_status':check_input(c['question']).status,'run_status':'ok'}
            start=time.perf_counter()
            try:
                if a=='C':
                    # No UI or memory workflow; only normal protected pipeline.
                    payload=ask_fully_enhanced(c['question'],parser_model=args.model,response_model=args.model)
                    row.update(answer=payload.get('final_answer',''),pipeline_status=payload.get('result',{}).get('status',''),generation_mode=payload.get('response_generator',{}).get('mode',''))
                else:
                    prompt,data=isolated_prompt(c,a,generator)
                    row['prompt_sha256']=hashlib.sha256(prompt.encode()).hexdigest()
                    interaction=client.interactions.create(model=args.model,system_instruction=prompt,input=json.dumps(data,ensure_ascii=False,indent=2),store=False)
                    row['answer']=(interaction.output_text or '').strip()
                    row['generation_mode']='isolated'
                if not row.get('answer'):
                    row['run_status']='empty'
            except Exception as exc:
                row.update(run_status='error',error_type=type(exc).__name__)
            row['latency_seconds']=round(time.perf_counter()-start,3)
            raw.write(json.dumps(row,ensure_ascii=False)+'\n'); raw.flush()
            # Avoid spreadsheet formula execution from untrusted generated text.
            writer.writerow({k: ("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()}); review.flush()
            print(c['id'],a,r,row['run_status'])
    print('Results:',out)

if __name__=='__main__':
    main()
