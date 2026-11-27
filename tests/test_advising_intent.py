import unittest
from unittest.mock import patch
from src.request_parser import PARSER_SYSTEM_INSTRUCTION, TigerTrackRequest
from src.orchestrator import _dispatch_structured
from test_memory_workflow import FLAGS
import test_advising_history as advising_history

QUESTION = 'im failing my math class should i drop it?'

class InformalAdvisingTests(unittest.TestCase):
    def test_prompt_teaches_informal_advising_and_policy_distinction(self):
        self.assertIn(QUESTION, PARSER_SYSTEM_INSTRUCTION)
        self.assertIn('No academic\n  tool is needed', PARSER_SYSTEM_INSTRUCTION)
        self.assertIn('Professor recommendations remain OUT_OF_SCOPE', PARSER_SYSTEM_INSTRUCTION)
        self.assertIn('what is the published deadline for withdrawing from a class', PARSER_SYSTEM_INSTRUCTION)

    def test_advising_without_course_code_routes_without_tools(self):
        request = TigerTrackRequest(intent='ADVISOR_REQUIRED', safety_flags=FLAGS, asks_for_recommendation=True)
        with patch('src.orchestrator.dispatch_catalog') as tool, patch('src.orchestrator._dispatch_structured_transfer') as transfer:
            result = _dispatch_structured(request)['result']
            tool.assert_not_called(); transfer.assert_not_called()
        self.assertEqual(result['status'], 'ADVISOR_REQUIRED')
        self.assertIn('academic advisor', result['message'])
        self.assertIn('Academic decisions can be difficult', result['message'])

    def test_other_scope_stays_unchanged(self):
        request = TigerTrackRequest(intent='OUT_OF_SCOPE', safety_flags=FLAGS, asks_for_recommendation=True)
        self.assertEqual(_dispatch_structured(request)['result']['status'], 'OUT_OF_SCOPE')

class InformalHistoryTests(unittest.TestCase):
    setUp = advising_history.AdvisingHistoryTests.setUp
    call = advising_history.AdvisingHistoryTests.call
    seed = advising_history.AdvisingHistoryTests.seed

    def test_informal_advising_turn_saved(self):
        self.seed()
        out, _ = self.call(QUESTION, intent='ADVISOR_REQUIRED', asks_for_recommendation=True)
        self.assertTrue(out['saved'])
        self.assertEqual(self.store.get(self.cid)['messages'][-2]['content'], QUESTION)
