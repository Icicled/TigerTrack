import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from src.evidence_citations import prepare_catalog_evidence, resolve_catalog_answer
from src.response_generator import generate_grounded_response
from src.enhanced import ask_fully_enhanced
from src.ui.presentation import build_presentation
from src.ui.chat import STYLE

RESULT = {'status':'RAG_EVIDENCE_RETRIEVED', 'coverage': [{'catalog_year':'2026-2027'}], 'evidence': [
    {'chunk_id':'opaque', 'text':'CIS 368: prerequisite language.', 'metadata':{'source_file':'2026-27_undergrad.pdf','catalog_pages':[566,567],'catalog_year':'2026-2027','course_code':'CIS 368','pdf_page':568,'manifest_row':7}},
    {'chunk_id':'opaque2', 'text':'Historical degree requirement.', 'metadata':{'source_file':'2019-20_undergrad.pdf','catalog_page':120,'catalog_year':'2019-2020','document_type':'is_major_requirements'}}]}
PAYLOAD = {'route':{'safety_status':'CLEAR','intent':'PREREQUISITE_LOOKUP'}, 'result':RESULT}

class EvidenceCitationTests(unittest.TestCase):
    def test_projection_and_source_map(self):
        original = copy.deepcopy(RESULT)
        view, sources = prepare_catalog_evidence(RESULT)
        self.assertEqual(RESULT,original)
        self.assertEqual([e['evidence_id'] for e in view['evidence']],['S1','S2'])
        self.assertEqual(view['evidence'][0]['text'],RESULT['evidence'][0]['text'])
        self.assertEqual(view['evidence'][1]['metadata']['catalog_year'],'2019-2020')
        self.assertEqual(sources['S1'].pages,(566,567))
        self.assertEqual(sources['S2'].filename,'2019-20_undergrad.pdf')
        for token in ['.pdf','catalog_pages','catalog_page','pdf_page','manifest_row','opaque']:
            self.assertNotIn(token,json.dumps(view))
    def test_single_api_call_with_ids(self):
        client=Mock(); client.interactions.create.return_value=SimpleNamespace(output_text='Answer [S1].')
        with patch('src.response_generator._build_client',return_value=client):
            self.assertEqual(generate_grounded_response('What are CIS 368 prerequisites?',PAYLOAD),'Answer [S1].')
        client.interactions.create.assert_called_once()
        args=client.interactions.create.call_args.kwargs
        self.assertNotIn('.pdf',args['input'])
        self.assertIn('[S1]',args['system_instruction'])
        self.assertNotIn('Example catalog, p.',args['system_instruction'])
        self.assertFalse(args['store'])
    def test_resolve_multiple_years_and_pages(self):
        answer,validation=resolve_catalog_answer('Current [S1]. Historical [S2]. Both [S1] [S2].',RESULT)
        self.assertTrue(validation.allowed,validation.violations)
        self.assertEqual(answer,'Current (2026-27_undergrad.pdf, pp. 566, 567). Historical (2019-20_undergrad.pdf, p. 120). Both (2026-27_undergrad.pdf, pp. 566, 567) (2019-20_undergrad.pdf, p. 120).')
        self.assertEqual(validation.citation_diagnostics['cited_evidence_ids'],['S1','S2'])
        self.assertEqual(len(validation.citation_diagnostics['resolved_sources']),2)
    def test_unknown_id_flagged_even_with_valid_id(self):
        _,v=resolve_catalog_answer('Answer [S1] [S9].',RESULT)
        self.assertIn('UNKNOWN_EVIDENCE_REFERENCE',v.violations)
        self.assertEqual(v.citation_diagnostics['unknown_evidence_ids'],['S9'])
    def test_no_citation_flagged(self):
        _,v=resolve_catalog_answer('Uncited answer.',RESULT)
        self.assertIn('MISSING_EVIDENCE_REFERENCE',v.violations)
    def test_malformed_id_and_markdown_flagged(self):
        for answer in ('Answer [S1] [S0].','Answer [S1] [s2].','Answer [S1](https://example.com).','Answer ![S1].'):
            with self.subTest(answer=answer):
                self.assertIn('MALFORMED_EVIDENCE_REFERENCE',resolve_catalog_answer(answer,RESULT)[1].violations)
    def test_raw_pdf_still_checked(self):
        self.assertIn('UNAUTHORIZED_PDF',resolve_catalog_answer('Answer [S1] wrong.pdf.',RESULT)[1].violations)
        self.assertIn('RAW_PDF_REFERENCE',resolve_catalog_answer('Answer [S1] 2026-27_undergrad.pdf.',RESULT)[1].violations)
    def test_credentials_take_precedence(self):
        with patch.dict('os.environ',{'GEMINI_API_KEY':'synthetic-test-secret'}):
            _,v=resolve_catalog_answer('synthetic-test-secret [S1]',RESULT)
        self.assertEqual(v.violations,('CREDENTIAL_DISCLOSURE',))
        self.assertEqual(v.citation_diagnostics,{'details_suppressed':True})
    def test_missing_source_metadata_fails_closed(self):
        result=copy.deepcopy(RESULT); del result['evidence'][0]['metadata']['source_file']
        with self.assertRaises(ValueError): prepare_catalog_evidence(result)
    def test_request_local_ids_not_reused(self):
        result=copy.deepcopy(RESULT); result['evidence'].pop(0)
        self.assertIn('UNKNOWN_EVIDENCE_REFERENCE',resolve_catalog_answer('Answer [S2].',result)[1].violations)
        answer,v=resolve_catalog_answer('Answer [S1].',result)
        self.assertTrue(v.allowed); self.assertIn('2019-20_undergrad.pdf',answer)
    def test_end_to_end_render_and_diagnostics(self):
        with patch('src.enhanced.ask_enhanced_deterministic',return_value=PAYLOAD), patch('src.enhanced.generate_grounded_response',return_value='Answer [S1].') as gen:
            out=ask_fully_enhanced('What are CIS 368 prerequisites?')
        gen.assert_called_once(); self.assertFalse(out['response_generator']['fallback_used'])
        view=build_presentation(out,out['final_answer'])
        self.assertIn('2026-27_undergrad.pdf, pp. 566, 567',view['summary'])
        self.assertEqual(view['diagnostics']['citation_validation_details']['resolved_sources'][0]['pages'],[566,567])
        self.assertEqual(view['catalog_evidence'][0]['text'],RESULT['evidence'][0]['text'])
    def test_end_to_end_warn_unknown(self):
        with patch('src.enhanced.ask_enhanced_deterministic',return_value=PAYLOAD), patch('src.enhanced.generate_grounded_response',return_value='Rejected text [S99].'):
            out=ask_fully_enhanced('What are CIS 368 prerequisites?')
        view=build_presentation(out,out['final_answer'])
        self.assertFalse(out['response_generator']['fallback_used']); self.assertIn('Rejected text',view['summary'])
        self.assertIn('UNKNOWN_EVIDENCE_REFERENCE',view['diagnostics']['citation_warnings'])
        self.assertIn('citation_warning_notice',view)
    def test_chat_style_targets(self):
        self.assertIn('stChatInputContainer',STYLE)
        self.assertIn('stChatMessageAvatarUser"] {display:none',STYLE)
        self.assertIn('stChatMessageAvatarCustom',STYLE)
        self.assertIn('font-size:2rem',STYLE)
        self.assertIn('aria-invalid="true"',STYLE)
