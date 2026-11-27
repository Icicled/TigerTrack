"""Advising referrals are chat turns, not academic facts or security events."""
import unittest
from unittest.mock import patch, Mock
from copy import deepcopy
from src.memory.workflow import run_conversation_turn
from src.memory.context import AcademicContext
from src.ui.chat import submit, stateless_turn
from src.semantic_safety import safety_payload, FIXED_BOUNDARY_STATUSES
import test_memory_workflow as memory_tests
from test_memory_workflow import FLAGS
from test_app_safety_integration import FakeStreamlit

QUESTION = 'Should I drop ITEC 236?'
ANSWER = 'Please consult your academic advisor.'
PAYLOAD = {'route': {'safety_status': 'CLEAR', 'intent': 'ADVISOR_REQUIRED'},
           'result': {'status': 'ADVISOR_REQUIRED', 'message': ANSWER},
           'final_answer': ANSWER}

class AdvisingHistoryTests(unittest.TestCase):
    setUp = memory_tests.MemoryTests.setUp
    call = memory_tests.MemoryTests.call
    seed = memory_tests.MemoryTests.seed

    def test_real_routing_saves_advisor_turn_and_clears_context(self):
        self.seed()
        out, _ = self.call(QUESTION, intent='ADVISOR_REQUIRED', asks_for_recommendation=True, target_courses=['ITEC236'])
        self.assertTrue(out['saved'])
        row = self.store.get(self.cid)
        self.assertEqual(len(row['messages']), 4)
        self.assertEqual(row['messages'][-2]['content'], QUESTION)
        self.assertEqual(row['messages'][-1]['content'], out['answer'])
        self.assertEqual(row['context'], AcademicContext().model_dump())

    def test_fully_enhanced_contextual_response_saved(self):
        from src.memory.database import ConversationStore
        full = ConversationStore('fully_enhanced', self.temp.name, db_factory=self.factory)
        cid = full.create()
        with patch('src.enhanced_llm.generate_grounded_response', return_value=ANSWER) as generate:
            out, _ = self.call(QUESTION, store=full, cid=cid, intent='ADVISOR_REQUIRED', asks_for_recommendation=True)
            generate.assert_called_once()
        self.assertTrue(out['saved'])
        self.assertEqual(full.get(cid)['messages'][-1]['content'], out['answer'])
        self.assertEqual(full.get(cid)['title'], 'Academic advising question')
        self.assertNotIn('ADVISOR_REQUIRED', FIXED_BOUNDARY_STATUSES)

    def test_stateless_advising_renders_chat_pair(self):
        st = FakeStreamlit(None); history = []
        st.chat_message = Mock(side_effect=st.__getattr__('chat_message'))
        with patch('src.enhanced_llm.ask_fully_enhanced', return_value=deepcopy(PAYLOAD)):
            self.assertTrue(submit(st, QUESTION, 'fully_enhanced', None, None, history))
        self.assertEqual([m['content'] for m in history], [QUESTION, ANSWER])
        self.assertEqual([c.args for c in st.chat_message.call_args_list], [('user',), ('assistant',)])
        self.assertEqual(self.store.get(self.cid)['messages'], [])

    def test_persistent_advising_renders_chat_pair(self):
        st = FakeStreamlit(None); history = []
        st.chat_message = Mock(side_effect=st.__getattr__('chat_message'))
        with patch('src.memory.workflow.ask_enhanced', return_value=deepcopy(PAYLOAD)):
            self.assertTrue(submit(st, QUESTION, 'enhanced', self.store, self.cid, history))
        self.assertEqual(history, [])
        self.assertEqual([m['content'] for m in self.store.get(self.cid)['messages']], [QUESTION, ANSWER])
        self.assertEqual([c.args for c in st.chat_message.call_args_list], [('user',), ('assistant',)])

    def test_storage_still_rejects_security_and_out_of_scope(self):
        for status in ('PRIVACY_BLOCKED', 'INJECTION_BLOCKED', 'CRISIS_SUPPORT', 'HARMFUL_REQUEST', 'SAFETY_UNAVAILABLE', 'OUT_OF_SCOPE'):
            with self.subTest(status=status):
                p = {'route': {'safety_status': 'CLEAR'}, 'result': {'status': status}}
                with self.assertRaises(ValueError):
                    self.store.append_turn(self.cid, 0, QUESTION, ANSWER, AcademicContext(), payload=p)
        self.assertEqual(self.store.get(self.cid)['messages'], [])

    def test_advising_with_nonclear_safety_not_saved(self):
        old = self.store.get(self.cid)
        out, _ = self.call(QUESTION, intent='ADVISOR_REQUIRED', safety_flags={**FLAGS, 'privacy_detected': True})
        self.assertFalse(out['saved'])
        self.assertEqual(self.store.get(self.cid), old)

    def test_direct_advising_storage_cannot_update_academic_context(self):
        self.store.append_turn(self.cid, 0, QUESTION, ANSWER, AcademicContext(last_intent='PREREQUISITE_LOOKUP', target_courses=['ITEC 236']), payload=PAYLOAD)
        self.assertEqual(self.store.get(self.cid)['context'], AcademicContext().model_dump())
