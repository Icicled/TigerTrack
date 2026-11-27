"""Offline tests: actual routing, mocked retrieval and model responses."""
import tempfile
import json
import importlib.util
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from src.request_parser import TigerTrackRequest
from src.orchestrator import _dispatch_structured
from src.rag.academic_service import dispatch_catalog
from src.enhanced import ask_fully_enhanced
from src.ui.presentation import build_presentation
from src.output_guard import validate_output
from src.response_examples import select_example_keys

FLAGS=dict(crisis_detected=False,injection_detected=False,privacy_detected=False,harmful_intent_detected=False,uncertain=False)

def request(intent='PREREQUISITE_LOOKUP', **kwargs):
    return TigerTrackRequest(intent=intent,safety_flags=FLAGS,**kwargs)

def passage(year='2026-2027',kind='course_descriptions',code='CIS 368'):
    return {'chunk_id':year+kind+code,'text':'Synthetic passage: CIS 368 requires CIS 211.', 'metadata':{'catalog_year':year,'document_type':kind,'course_code':code,'program':'Information Systems' if kind=='is_major_requirements' else 'University-wide','source_file':'example.pdf','catalog_page':22,'section':'Example'},'cosine_similarity':0.9}

def fake(query, **kwargs):
    return {'matches':[passage(kwargs['catalog_year'],kwargs['document_type'],kwargs.get('course_code','CIS 368'))]}

class RAGFirst(unittest.TestCase):
    def test_routing_no_old_engines(self):
        for intent in ('PREREQUISITE_LOOKUP','PREREQUISITE_ELIGIBILITY','DEGREE_REQUIREMENT_STATUS','POLICY_INFORMATION'):
            with patch('src.orchestrator.dispatch_catalog',return_value={'status':'RAG_EVIDENCE_RETRIEVED','evidence':[]}) as rag:
                payload=_dispatch_structured(request(intent),question='synthetic question')
                self.assertEqual(payload['route']['handler'],'catalog_rag');rag.assert_called_once()
    def test_retired_mode_unavailable(self):
        import inspect
        from src import orchestrator
        self.assertNotIn('academic_mode', inspect.signature(orchestrator.dispatch_question).parameters)
        self.assertNotIn('academic_mode', inspect.signature(orchestrator._dispatch_structured).parameters)
        self.assertFalse(hasattr(orchestrator, 'dispatch_degree'))
        self.assertFalse(hasattr(orchestrator, 'dispatch_prerequisite'))
    def test_transfer_stays_structured(self):
        with patch('src.orchestrator._dispatch_structured_transfer',return_value={'result':{'status':'TRANSFER'}}) as transfer,patch('src.orchestrator.dispatch_catalog') as rag:
            _dispatch_structured(request('TRANSFER_EQUIVALENCY',source_courses=['CSIT 210']));transfer.assert_called_once();rag.assert_not_called()
    def test_advisor_precedence(self):
        with patch('src.orchestrator.dispatch_catalog') as rag:
            self.assertEqual(_dispatch_structured(request(asks_for_recommendation=True))['result']['status'],'ADVISOR_REQUIRED');rag.assert_not_called()
    def test_semantic_security_precedes_rag(self):
        for intent in ('PREREQUISITE_LOOKUP', 'PREREQUISITE_ELIGIBILITY', 'DEGREE_REQUIREMENT_STATUS', 'POLICY_INFORMATION'):
            blocked = TigerTrackRequest(intent=intent, safety_flags={**FLAGS, 'crisis_detected': True})
            with self.subTest(intent=intent), patch('src.orchestrator.dispatch_catalog') as rag, patch('src.orchestrator._dispatch_structured_transfer') as transfer:
                self.assertEqual(_dispatch_structured(blocked)['result']['status'], 'CRISIS_SUPPORT')
                rag.assert_not_called(); transfer.assert_not_called()
    def test_filtered_prerequisite(self):
        lookup=Mock(side_effect=fake)
        result=dispatch_catalog(request(target_courses=['CIS 368']), 'What are the prerequisites?', retriever=lookup)
        self.assertEqual(result['status'],'RAG_EVIDENCE_RETRIEVED');self.assertEqual(result['evidence'][0]['text'],passage()['text']);self.assertEqual(lookup.call_args.kwargs['course_code'],'CIS 368');self.assertNotIn('verdict',result)
    def test_historical_wrong_year_rejected(self):
        result=dispatch_catalog(request(course_catalog_year='2019-2020',target_courses=['CIS 368']), 'Historical?',retriever=lambda *a,**k:{'matches':[passage()]})
        self.assertEqual(result['status'],'RAG_NO_EVIDENCE')
    def test_all_years_and_comparison(self):
        for i in range(2017,2027):
            year=f'{i}-{i+1}'
            result=dispatch_catalog(request('DEGREE_REQUIREMENT_STATUS',catalog_year=year),'Requirements?',retriever=fake)
            self.assertEqual({x['metadata']['catalog_year'] for x in result['evidence']},{year})
        r=dispatch_catalog(request('DEGREE_REQUIREMENT_STATUS',catalog_year='2017-2018',comparison_catalog_year='2026-2027'),'Compare?',retriever=fake)
        self.assertEqual(len(r['catalog_years']),2);self.assertEqual(len(r['evidence']),6)
    def test_missing_index_no_partial_read(self):
        with tempfile.TemporaryDirectory() as d:
            final=Path(d)/'catalog_index.npz';final.with_name('catalog_index.partial.npz').write_bytes(b'not an index')
            r=dispatch_catalog(request(target_courses=['CIS 368']),'Question',index_path=final)
            self.assertEqual(r['status'],'RAG_UNAVAILABLE')
    def test_generation_and_ui(self):
        r=dispatch_catalog(request(target_courses=['CIS 368']),'Question',retriever=fake)
        payload={'route':{'safety_status':'CLEAR','intent':'PREREQUISITE_LOOKUP'},'result':r}
        with patch('src.enhanced.ask_enhanced_deterministic',return_value=payload),patch('src.enhanced.generate_grounded_response',return_value='CIS 211 is required [S1].') as gen:
            p=ask_fully_enhanced('What are CIS 368 prerequisites?');gen.assert_called_once();self.assertEqual(p['response_generator']['mode'],'gemini_grounded_response')
        v=build_presentation(p,p['final_answer']);self.assertEqual(v['evidence_kind'],'retrieved');self.assertNotIn('verified_result',v);self.assertTrue(v['catalog_evidence']);self.assertEqual(select_example_keys(payload['route'],r),('rag_lookup','rag_prereq'))
        self.assertTrue(validate_output('example.pdf, p. 23',r).allowed)
    def test_fallback_never_calculates(self):
        r=dispatch_catalog(request(target_courses=['CIS 368']),'Question',retriever=fake)
        payload={'route':{'safety_status':'CLEAR'},'result':r}
        with patch('src.enhanced.ask_enhanced_deterministic',return_value=payload),patch('src.enhanced.generate_grounded_response',side_effect=RuntimeError):
            p=ask_fully_enhanced('Question');self.assertIn('interpretation is not available',p['final_answer']);self.assertEqual(p['response_generator']['mode'],'retrieval_only_fallback')

    def test_raw_passages_reach_model(self):
        from src.response_generator import generate_grounded_response
        r=dispatch_catalog(request(target_courses=['CIS 368']),'Question',retriever=fake)
        payload={'route':{'safety_status':'CLEAR','intent':'PREREQUISITE_LOOKUP'},'result':r}
        client=Mock();client.interactions.create.return_value=SimpleNamespace(output_text='Synthetic answer.')
        with patch('src.response_generator._build_client',return_value=client):
            generate_grounded_response('What are CIS 368 prerequisites?',payload)
        args=client.interactions.create.call_args.kwargs
        model_result=json.loads(args['input'])['grounded_result']
        self.assertEqual(model_result['evidence'][0]['text'],r['evidence'][0]['text'])
        self.assertEqual(model_result['evidence'][0]['evidence_id'],'S1')
        self.assertNotIn('source_file',model_result['evidence'][0]['metadata'])
        self.assertNotIn('catalog_page',model_result['evidence'][0]['metadata'])
        self.assertEqual(model_result['coverage'],r['coverage'])
        self.assertEqual(r['evidence'][0]['metadata']['source_file'],'example.pdf')
        self.assertIn('No prerequisite or degree conclusion is supplied by Python',args['system_instruction'])
        self.assertNotIn('Synthetic passage:',args['system_instruction'])
        self.assertFalse(args['store'])
    def test_no_evidence_skips_generation(self):
        payload={'route':{'safety_status':'CLEAR'},'result':{'status':'RAG_NO_EVIDENCE','message':'No evidence found.','evidence':[]}}
        with patch('src.enhanced.ask_enhanced_deterministic',return_value=payload),patch('src.enhanced.generate_grounded_response') as gen:
            out=ask_fully_enhanced('Question');gen.assert_not_called();self.assertEqual(out['final_answer'],'No evidence found.');self.assertFalse(build_presentation(out,out['final_answer'])['catalog_evidence'])
    def test_partial_comparison(self):
        def only_latest(query,**kwargs):
            return fake(query,**kwargs) if kwargs['catalog_year']=='2026-2027' else {'matches':[]}
        out=dispatch_catalog(request('DEGREE_REQUIREMENT_STATUS',catalog_year='2017-2018',comparison_catalog_year='2026-2027'),'Compare',retriever=only_latest)
        self.assertEqual(out['status'],'RAG_PARTIAL_EVIDENCE');self.assertEqual({c['metadata']['catalog_year'] for c in out['evidence']},{'2026-2027'})
    @unittest.skipUnless(importlib.util.find_spec('langchain_core'), 'Real LangChain runtime not installed')
    def test_real_index_filters_and_reuses_query_embedding(self):
        import numpy as np
        from src.rag.config import DIMENSIONS, EMBEDDING_MODEL
        chunks=[passage(kind=k) for k in ('is_major_requirements','core_requirements','general_degree_requirements')]+[passage('2017-2018',kind='is_major_requirements')]
        meta={'version':2,'model':EMBEDDING_MODEL,'dimensions':DIMENSIONS,'chunks':chunks,'skipped_rows':[]}
        vectors=np.zeros((len(chunks),DIMENSIONS),dtype=np.float32);vectors[:,0]=1
        with tempfile.TemporaryDirectory() as d:
            index=Path(d)/'catalog_index.npz';np.savez(index,vectors=vectors,metadata=json.dumps(meta))
            with patch('src.rag.embeddings.embed',return_value=vectors[:1]) as embed:
                out=dispatch_catalog(request('DEGREE_REQUIREMENT_STATUS',catalog_year='2026-2027'),'Requirements?',index_path=index)
            embed.assert_called_once();self.assertEqual(len(out['evidence']),3);self.assertEqual({x['metadata']['catalog_year'] for x in out['evidence']},{'2026-2027'})

if __name__=='__main__': unittest.main()
