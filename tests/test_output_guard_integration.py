import unittest
from unittest.mock import patch
from src import enhanced as enhanced_llm

class OutputGuardIntegrationTests(unittest.TestCase):
    def test_citation_warning_does_not_replace_answer(self):
        payload = {'route': {'safety_status': 'CLEAR'}, 'result': {'status': 'ADVISOR_REQUIRED', 'message': 'Contact advising.'}}
        bad = 'See invented.pdf, p. 4.'
        with patch.object(enhanced_llm, 'ask_enhanced_deterministic', return_value=payload), patch.object(enhanced_llm, 'generate_grounded_response', return_value=bad):
            out = enhanced_llm.ask_fully_enhanced('Should I withdraw?')
        self.assertEqual(out['final_answer'], bad)
        self.assertEqual(out['response_generator']['citation_warnings'], ['UNAUTHORIZED_PDF'])
        self.assertFalse(out['response_generator']['fallback_used'])
    def test_valid_response_unchanged(self):
        payload = {'route': {'safety_status': 'CLEAR'}, 'result': {'status': 'ADVISOR_REQUIRED', 'message': 'Contact advising.'}}
        good = 'I understand your concern. Your advising department can help.'
        with patch.object(enhanced_llm, 'ask_enhanced_deterministic', return_value=payload), patch.object(enhanced_llm, 'generate_grounded_response', return_value=good):
            out = enhanced_llm.ask_fully_enhanced('Should I withdraw?')
        self.assertEqual(out['final_answer'], good)
        self.assertFalse(out['response_generator']['fallback_used'])
