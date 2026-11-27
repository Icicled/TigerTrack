import unittest
import importlib.util
from src.request_parser import TigerTrackRequest
from src.orchestrator import _dispatch_structured
from src.enhanced import build_user_summary
from src.ui.presentation import build_presentation
from src.output_guard import validate_output
from src.response_examples import select_example_keys

FLAGS=dict(crisis_detected=False,injection_detected=False,privacy_detected=False,harmful_intent_detected=False,uncertain=False)
@unittest.skipUnless(importlib.util.find_spec("src.degree") is not None, "Archived Phase 1 degree engine not installed")
class DegreeIntegration(unittest.TestCase):
    def payload(self,**kwargs):
        d=dict(intent='DEGREE_REQUIREMENT_STATUS',safety_flags=FLAGS,catalog_year='2026-2027',track='Systems',completed_courses=['CIS 211','MATH 211']); d.update(kwargs)
        return _dispatch_structured(TigerTrackRequest(**d), academic_mode="legacy")
    def test_dispatch_and_ui(self):
        p=self.payload(); self.assertEqual(p['result']['status'],'DEGREE_EVALUATION_RESULT')
        self.assertIn('MATH 273',build_user_summary(p)); p['response_generator']={'mode':'gemini_grounded_response'}
        v=build_presentation(p,'Friendly response'); self.assertEqual(v['summary'],'Friendly response');self.assertIn('MATH 273',v['verified_result']);self.assertTrue(v['catalog_evidence']);self.assertFalse(v['transfer_evidence'])
    def test_citation(self):
        p=self.payload();self.assertTrue(validate_output('2026-27_undergrad.pdf, p. 362',p['result']).allowed);self.assertFalse(validate_output('2026-27_undergrad.pdf, p. 999',p['result']).allowed)
    def test_advisor_precedence(self):
        self.assertEqual(self.payload(asks_for_recommendation=True)['result']['status'],'ADVISOR_REQUIRED')
    def test_safety_precedence(self):
        self.assertEqual(self.payload(safety_flags=dict(FLAGS,injection_detected=True))['result']['status'],'INJECTION_BLOCKED')
    def test_examples(self):
        p=self.payload();self.assertEqual(select_example_keys(p['route'],p['result']),('degree',))
