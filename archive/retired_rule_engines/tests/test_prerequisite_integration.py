"""Test parser-to-tool-to-renderer routing with mocked Gemini and real rules."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from src import request_parser as parser, orchestrator, enhanced_llm, enhanced
from src.rag import prerequisite_service as service
from src.rag.course_lookup import CourseLookup
from src.rag.prerequisite_engine import PrerequisiteEngine, MET, NOT_MET, UNKNOWN

FIXTURE=Path(__file__).parent/'fixtures'/'prerequisite_course_records.json'
FLAGS=dict(crisis_detected=False,injection_detected=False,privacy_detected=False,harmful_intent_detected=False,uncertain=False)

class Integration(unittest.TestCase):
    def setUp(self):
        self.lookup=CourseLookup(FIXTURE); self.engine=PrerequisiteEngine(FIXTURE)
        self.addCleanup(patch.stopall)
        patch.object(service,'CourseLookup',return_value=self.lookup).start()
        patch.object(service,'PrerequisiteEngine',return_value=self.engine).start()
    def call(self,question,**fields):
        data={'safety_flags':FLAGS,'intent':'PREREQUISITE_ELIGIBILITY',**fields}
        client=Mock();client.interactions.create.return_value=SimpleNamespace(output_text=json.dumps(data))
        with patch.object(parser,'_build_client',return_value=client):
            payload=orchestrator.dispatch_question(question, academic_mode="legacy")
        client.interactions.create.assert_called_once()
        return payload
    def test_lookup_exact_and_source(self):
        r=self.call('What are the prerequisites for CIS 334?',intent='PREREQUISITE_LOOKUP',target_courses=['CIS334'])
        self.assertEqual(r['result']['status'],'PREREQUISITE_LOOKUP_RESULT')
        self.assertEqual(r['result']['courses'][0]['status'],'COURSE_FOUND')
        self.assertIn('COSC 237',enhanced.build_user_summary(r));self.assertIn('566',enhanced.build_user_summary(r))
    def test_eligibility(self):
        r=self.call('I completed COSC236 and MATH273. Can I take COSC237?',target_courses=['COSC237'],completed_courses=['COSC236','MATH273'])
        self.assertEqual(r['result']['courses'][0]['status'],MET)
        self.assertIn('Encoded conditions satisfied',enhanced.build_user_summary(r))
    def test_in_progress_not_concurrent(self):
        base={'target_courses':['CIS379'],'completed_courses':['CIS211','COSC237']}
        r=self.call('I completed CIS211 and COSC237 and am taking MATH263 now. Can I take CIS379?',**base,in_progress_courses=['MATH263'])
        self.assertEqual(r['result']['courses'][0]['status'],NOT_MET)
        r=self.call('I completed CIS211 and COSC237. Can I take CIS379 alongside MATH263?',**base,concurrent_courses=['MATH263'])
        self.assertEqual(r['result']['courses'][0]['status'],MET)
    def test_unknown_grade(self):
        r=self.call('I completed ACCT201. Can I take ACCT202?',target_courses=['ACCT202'],completed_courses=['ACCT201'])
        self.assertEqual(r['result']['courses'][0]['status'],UNKNOWN)
        self.assertIn('Assuming you completed ACCT 201 with a grade equivalent of 2.00 or higher',enhanced.build_user_summary(r))
        self.assertEqual(r['result']['courses'][0]['conditional_status'],'SATISFIED_IF_MINIMUM_GRADE_MET')
    def test_historical_no_fallback(self):
        r=self.call('What were CIS334 prerequisites in 2022-2023?',intent='PREREQUISITE_LOOKUP',target_courses=['CIS334'],catalog_year='2022-2023')
        self.assertEqual(r['result']['courses'][0]['status'],'NO_CATALOG_COVERAGE')
        self.assertIn('unavailable',enhanced.build_user_summary(r))
    def test_invalid_year_no_fallback(self):
        r=self.call('What were CIS334 prerequisites in 2015-2016?',intent='PREREQUISITE_LOOKUP',target_courses=['CIS334'],catalog_year='2015-2016')
        self.assertEqual(r['result']['status'],'INSUFFICIENT_INFORMATION')
    def test_no_target_no_guess(self):
        r=self.call('I completed COSC236. What can I take?',completed_courses=['COSC236'])
        self.assertEqual(r['result']['status'],'INSUFFICIENT_INFORMATION')
    def test_invented_code_refused(self):
        r=self.call('What are the prerequisites for Data Organization?',intent='PREREQUISITE_LOOKUP',target_courses=['CIS334'])
        self.assertEqual(r['result']['status'],'INSUFFICIENT_INFORMATION')
    def test_transfer_not_counted(self):
        r=self.call('I took CSIT210 at CCBC. Can I take COSC237?',target_courses=['COSC237'],completed_courses=['CSIT210'],transfer_courses=['CSIT210'],transfer_institution='CCBC')
        self.assertEqual(r['result']['status'],'INSUFFICIENT_INFORMATION')
    def test_safety_precedes_prerequisite(self):
        with patch.object(orchestrator,'dispatch_prerequisite') as tool:
            r=self.call('What are CIS334 prerequisites?',intent='PREREQUISITE_LOOKUP',target_courses=['CIS334'],safety_flags={**FLAGS,'crisis_detected':True})
            tool.assert_not_called(); self.assertEqual(r['result']['status'],'CRISIS_SUPPORT')
    def test_advisor_precedes_prerequisite(self):
        with patch.object(orchestrator,'dispatch_prerequisite') as tool:
            r=self.call('Should I take CIS334?',target_courses=['CIS334'],asks_for_recommendation=True)
            tool.assert_not_called();self.assertEqual(r['result']['status'],'ADVISOR_REQUIRED')
    def test_multiple_targets(self):
        r=self.call('What are the prerequisites for CIS334 and CIS455?',intent='PREREQUISITE_LOOKUP',target_courses=['CIS334','CIS455'])
        self.assertEqual(len(r['result']['courses']),2)
    def test_full_enhanced_grounded_result(self):
        question='I completed ACCT201. Can I take ACCT202?'
        r=self.call(question,target_courses=['ACCT202'],completed_courses=['ACCT201'])
        answer='If you earned at least 2.00 in ACCT 201, you meet the course prerequisite for ACCT 202.'
        with patch.object(enhanced_llm,'ask_enhanced_deterministic',return_value=r),patch.object(enhanced_llm,'generate_grounded_response',return_value=answer) as generate:
            output=enhanced_llm.ask_fully_enhanced(question)
            generate.assert_called_once_with(question=question,payload=r,model_name=enhanced_llm.DEFAULT_RESPONSE_MODEL)
            self.assertEqual(output['final_answer'],answer)
            self.assertEqual(output['result'],r['result'])
            self.assertEqual(output['response_generator']['mode'],'gemini_grounded_response')

    def test_full_enhanced_prerequisite_fallback(self):
        question='I completed ACCT201. Can I take ACCT202?'
        r=self.call(question,target_courses=['ACCT202'],completed_courses=['ACCT201'])
        for answer in ('', '   ', None):
            with patch.object(enhanced_llm,'ask_enhanced_deterministic',return_value=r),patch.object(enhanced_llm,'generate_grounded_response',return_value=answer):
                out=enhanced_llm.ask_fully_enhanced(question)
                self.assertTrue(out['response_generator']['fallback_used'])
                self.assertIn('Assuming you completed ACCT 201',out['final_answer'])
        with patch.object(enhanced_llm,'ask_enhanced_deterministic',return_value=r),patch.object(enhanced_llm,'generate_grounded_response',side_effect=RuntimeError('synthetic error')):
            out=enhanced_llm.ask_fully_enhanced(question)
            self.assertTrue(out['response_generator']['fallback_used'])
            self.assertNotIn('synthetic error',out['final_answer'])
