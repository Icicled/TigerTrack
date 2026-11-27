import unittest
from unittest.mock import patch
from src.request_parser import PARSER_SYSTEM_INSTRUCTION
from src import enhanced as enhanced_llm
from src.memory.database import ConversationStore
import test_memory_workflow as memory_tests

QUESTION = "My advisor doesn't reply to my emails. Please help me."

class AdvisingAccessTests(unittest.TestCase):
    setUp = memory_tests.MemoryTests.setUp
    call = memory_tests.MemoryTests.call

    def test_prompt_distinguishes_advising_access(self):
        self.assertIn('User: "' + QUESTION + '"\nMeaning:\n- intent = ADVISOR_REQUIRED', PARSER_SYSTEM_INSTRUCTION)
        self.assertIn('No explicit course decision is necessary', PARSER_SYSTEM_INSTRUCTION)
        self.assertIn('User: "where can I park on campus"\nMeaning:\n- intent = OUT_OF_SCOPE', PARSER_SYSTEM_INSTRUCTION)

    def test_clear_advising_access_persists(self):
        store = ConversationStore('fully_enhanced', self.temp.name, db_factory=self.factory)
        cid = store.create()
        with patch.object(enhanced_llm, 'generate_grounded_response', return_value='Contact your advising department directly.'):
            out, _ = self.call(QUESTION, store=store, cid=cid, intent='ADVISOR_REQUIRED', asks_for_recommendation=True)
        self.assertTrue(out['saved'])
        messages = store.get(cid)['messages']
        self.assertEqual(messages[-2]['content'], QUESTION)
        self.assertEqual(messages[-1]['content'], 'Contact your advising department directly.')
