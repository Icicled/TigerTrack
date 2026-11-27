"""Temporal routing and evidence handoff with synthetic retrieval fixtures."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.request_parser import TigerTrackRequest, parse_user_request
from src.rag.academic_service import dispatch_catalog, LATEST
from src.orchestrator import _dispatch_structured, dispatch_question
from src.memory.context import AcademicContext, CONTEXT_INSTRUCTION
from src.response_generator import generate_grounded_response
from src.response_examples import select_example_keys
from src.output_guard import validate_output

FLAGS = dict(crisis_detected=False, injection_detected=False, privacy_detected=False,
             harmful_intent_detected=False, uncertain=False)
OLD = '2020-2021'
DEGREE = 'DEGREE_REQUIREMENT_STATUS'
COURSE = 'PREREQUISITE_LOOKUP'
POLICY = 'POLICY_INFORMATION'


def req(intent=COURSE, **kwargs):
    return TigerTrackRequest(intent=intent, safety_flags=FLAGS, **kwargs)


def passage(year, kind, code=None):
    meta = {'catalog_year': year, 'document_type': kind,
            'source_file': f'{year}.pdf', 'catalog_page': 20 if kind == 'is_major_requirements' else 42,
            'program': 'Information Systems' if kind == 'is_major_requirements' else 'University-wide'}
    if code:
        meta['course_code'] = code
    return {'chunk_id': f'{year}:{kind}:{code}', 'text': f'Synthetic raw catalog text for {kind} in {year}.',
            'metadata': meta, 'cosine_similarity': .9}


def fake(query, **kwargs):
    return {'matches': [passage(kwargs['catalog_year'], kwargs['document_type'], kwargs.get('course_code'))],
            'eligible_count': 1}


class TemporalRoutingTests(unittest.TestCase):
    def test_each_degree_year_isolated(self):
        for year in (f'{i}-{i+1}' for i in range(2017, 2027)):
            out = dispatch_catalog(req(DEGREE, catalog_year=year), 'Major requirements?', retriever=fake)
            self.assertEqual({e['metadata']['catalog_year'] for e in out['evidence']}, {year})
            self.assertEqual({c['purpose'] for c in out['coverage']}, {'degree'})

    def test_degree_year_does_not_override_current_course(self):
        lookup = Mock(side_effect=fake)
        out = dispatch_catalog(req(catalog_year=OLD, target_courses=['CIS 435']), 'Current prerequisites?', retriever=lookup)
        self.assertEqual(out['catalog_years'], [LATEST])
        self.assertEqual(lookup.call_args.kwargs['catalog_year'], LATEST)
        self.assertEqual(lookup.call_args.kwargs['course_code'], 'CIS 435')

    def test_policy_uses_current_year(self):
        lookup = Mock(side_effect=fake)
        out = dispatch_catalog(req(POLICY, catalog_year=OLD), 'What is the repeat policy?', retriever=lookup)
        self.assertEqual(out['catalog_years'], [LATEST])
        self.assertTrue(all(c.kwargs['catalog_year'] == LATEST for c in lookup.call_args_list))
        self.assertEqual({c['purpose'] for c in out['coverage']}, {'policy'})

    def test_explicit_historical_course_never_substitutes_latest(self):
        lookup = Mock(side_effect=fake)
        out = dispatch_catalog(req(course_catalog_year=OLD, target_courses=['CIS 435']), 'Historical prerequisites?', retriever=lookup)
        self.assertEqual(out['status'], 'RAG_NO_EVIDENCE')
        self.assertIn(OLD, out['message'])
        lookup.assert_not_called()

    def test_mixed_degree_and_course_evidence(self):
        out = dispatch_catalog(req(DEGREE, catalog_year=OLD, track='Systems',
                              additional_academic_intents=[COURSE], target_courses=['CIS 435']),
                              'Required for Systems and current prerequisites?', retriever=fake)
        self.assertEqual(out['status'], 'RAG_EVIDENCE_RETRIEVED')
        self.assertEqual(out['catalog_years'], [OLD, LATEST])
        self.assertEqual(len(out['evidence']), 4)
        self.assertTrue(all(c['catalog_year'] == (OLD if c['purpose'] == 'degree' else LATEST) for c in out['coverage']))
        self.assertNotIn('verdict', out)

    def test_mixed_degree_comparison_and_current_course(self):
        out = dispatch_catalog(req(DEGREE, catalog_year='2017-2018', comparison_catalog_year='2025-2026',
                              additional_academic_intents=[COURSE], target_courses=['CIS 435']),
                              'Compare requirements and prerequisites?', retriever=fake)
        self.assertEqual(out['catalog_years'], ['2017-2018', '2025-2026', LATEST])
        self.assertEqual(len(out['evidence']), 7)

    def test_missing_current_course_retains_historical_degree_evidence(self):
        def missing_course(query, **kwargs):
            if kwargs['document_type'] == 'course_descriptions':
                return {'matches': [], 'eligible_count': 0}
            return fake(query, **kwargs)
        out = dispatch_catalog(req(DEGREE, catalog_year=OLD, additional_academic_intents=[COURSE],
                                  target_courses=['CIS 435']), 'Degree and course?', retriever=missing_course)
        self.assertEqual(out['status'], 'RAG_PARTIAL_EVIDENCE')
        self.assertEqual({e['metadata']['catalog_year'] for e in out['evidence']}, {OLD})
        self.assertIn('CIS 435', ' '.join(out['coverage_notes']))

    def test_mixed_explicit_historical_course_retains_degree_evidence(self):
        lookup = Mock(side_effect=fake)
        out = dispatch_catalog(req(DEGREE, catalog_year=OLD, course_catalog_year=OLD,
                                  additional_academic_intents=[COURSE], target_courses=['CIS 435']),
                              'Historical degree and historical prerequisites?', retriever=lookup)
        self.assertEqual(out['status'], 'RAG_PARTIAL_EVIDENCE')
        self.assertEqual(len(out['evidence']), 3)
        self.assertTrue(all(c.kwargs['document_type'] != 'course_descriptions' for c in lookup.call_args_list))
        self.assertIn(OLD, ' '.join(out['coverage_notes']))
        self.assertIn('course descriptions', ' '.join(out['coverage_notes']))

    def test_retrieval_filters_reject_cross_year_leak(self):
        out = dispatch_catalog(req(DEGREE, catalog_year=OLD), 'Degree?',
                               retriever=lambda *a, **k: {'matches': [passage(LATEST, k['document_type'])]})
        self.assertEqual(out['status'], 'RAG_NO_EVIDENCE')
        self.assertFalse(out['evidence'])

    def test_transfer_advising_and_security_do_not_expand_routing(self):
        transfer = req('TRANSFER_EQUIVALENCY', additional_academic_intents=[DEGREE], source_courses=['CSIT 210'])
        self.assertEqual(transfer.additional_academic_intents, [])
        with patch('src.orchestrator._dispatch_structured_transfer') as tool, patch('src.orchestrator.dispatch_catalog') as rag:
            _dispatch_structured(transfer); tool.assert_called_once(); rag.assert_not_called()
            a = _dispatch_structured(req(DEGREE, additional_academic_intents=[COURSE], asks_for_recommendation=True))
            self.assertEqual(a['result']['status'], 'ADVISOR_REQUIRED'); rag.assert_not_called()
            r = TigerTrackRequest(intent=DEGREE, safety_flags={**FLAGS, 'privacy_detected': True}, additional_academic_intents=[COURSE])
            self.assertEqual(r.additional_academic_intents, [])
            self.assertEqual(_dispatch_structured(r)['result']['status'], 'PRIVACY_BLOCKED'); rag.assert_not_called()

    def test_parser_schema_and_prompt_and_memory(self):
        client = Mock()
        client.interactions.create.return_value = SimpleNamespace(output_text=json.dumps({
            'intent': DEGREE, 'safety_flags': FLAGS, 'catalog_year': OLD, 'track': 'Systems',
            'additional_academic_intents': [COURSE], 'target_courses': ['CIS435'], 'course_catalog_year': None}))
        with patch('src.request_parser._build_client', return_value=client):
            parsed = parse_user_request('My catalog is 2020-2021. Is CIS 435 required for Systems and what are its prerequisites?')
        self.assertFalse(parsed.needs_clarification)
        self.assertEqual(parsed.additional_academic_intents, [COURSE])
        call = client.interactions.create.call_args.kwargs
        self.assertIn('course_catalog_year', call['response_format']['schema']['properties'])
        self.assertIn('Mixed factual catalog questions', call['system_instruction'])
        ctx = AcademicContext.from_route(parsed.model_dump())
        self.assertEqual(ctx.catalog_year, OLD); self.assertIsNone(ctx.course_catalog_year)
        self.assertIsNone(AcademicContext.model_validate({'catalog_year': OLD}).course_catalog_year)
        self.assertIn('Never copy a', CONTEXT_INSTRUCTION)

    def test_raw_mixed_evidence_reaches_gemini_with_both_citations(self):
        question = 'Is CIS 435 required and what are its prerequisites?'
        request = req(DEGREE, catalog_year=OLD, additional_academic_intents=[COURSE], target_courses=['CIS 435'])
        out = dispatch_catalog(request, question, retriever=fake)
        payload = {'route': request.model_dump(), 'result': out}
        client = Mock(); client.interactions.create.return_value = SimpleNamespace(output_text='Synthetic answer.')
        with patch('src.response_generator._build_client', return_value=client):
            generate_grounded_response(question, payload)
        args = client.interactions.create.call_args.kwargs
        data = json.loads(args['input'])
        model_result = data['grounded_result']
        self.assertEqual([e['text'] for e in model_result['evidence']], [e['text'] for e in out['evidence']])
        self.assertEqual([e['evidence_id'] for e in model_result['evidence']], [f'S{i}' for i in range(1,len(out['evidence'])+1)])
        self.assertEqual({e['metadata']['catalog_year'] for e in model_result['evidence']}, {OLD,LATEST})
        self.assertNotIn('.pdf',json.dumps(model_result))
        self.assertEqual(model_result['coverage'],out['coverage'])
        self.assertNotIn('verdict', data['grounded_result'])
        self.assertIn('mixed question may deliberately use different years', args['system_instruction'])
        self.assertIn('rag_mixed', select_example_keys(payload['route'], out))
        self.assertTrue(validate_output(f'{OLD}.pdf, p. 20; {LATEST}.pdf, p. 42', out).allowed)
        self.assertTrue(validate_output('2019-2020.pdf, p. 20', out).allowed)
        self.assertFalse(args['store'])

    def test_missing_degree_context_does_not_supply_current_degree_rules(self):
        out = dispatch_catalog(req(DEGREE, student_specific=True, completed_courses=['CIS 211'],
                               additional_academic_intents=[COURSE], target_courses=['CIS 435']),
                               'Remaining courses and prerequisites?', retriever=fake)
        self.assertEqual(out['status'], 'RAG_PARTIAL_EVIDENCE')
        self.assertEqual({e['metadata']['document_type'] for e in out['evidence']}, {'course_descriptions'})
        self.assertIn('applicable degree catalog year', ' '.join(out['coverage_notes']))

if __name__ == '__main__':
    unittest.main()
