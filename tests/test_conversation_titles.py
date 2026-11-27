"""Display metadata is optional, screened, and isolated from academic routing."""
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from test_memory_workflow import FakeDB, FLAGS
from src import request_parser as parser, orchestrator, enhanced as enhanced_llm
from src.memory.database import ConversationStore
from src.memory.titles import safe_generated_title
from src.memory.workflow import run_conversation_turn
from src.ui.chat import _plain_button_label

QUESTION = 'What are the prerequisites for CIS 368?'
TITLE = 'Prerequisites for CIS 368'

class ConversationTitleTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        rows={}
        def factory(path, **kw):
            db=FakeDB(path); db.rows=rows; return db
        self.store=ConversationStore('fully_enhanced',temp.name,db_factory=factory)
        self.cid=self.store.create()
        self.client=Mock()
        self.catalog=Mock(return_value={'status':'RAG_EVIDENCE_RETRIEVED','coverage':[], 'evidence':[]})
        self.gen=Mock(return_value='Synthetic answer.')
        for target, attr, mock in [(parser,'_build_client',Mock(return_value=self.client)),(orchestrator,'dispatch_catalog',self.catalog),(enhanced_llm,'generate_grounded_response',self.gen)]:
            p=patch.object(target,attr,mock); p.start(); self.addCleanup(p.stop)

    def set_response(self, **fields):
        self.client.interactions.create.return_value=SimpleNamespace(output_text=json.dumps({'intent':'PREREQUISITE_LOOKUP','safety_flags':FLAGS,'target_courses':['CIS 368'],**fields}))

    def test_first_turn_title_one_parser_call_and_not_in_route(self):
        self.set_response(conversation_title=TITLE)
        result=run_conversation_turn(self.store,self.cid,QUESTION)
        self.assertTrue(result['saved']); self.assertEqual(self.store.get(self.cid)['title'],TITLE)
        self.client.interactions.create.assert_called_once(); self.gen.assert_called_once()
        args=self.client.interactions.create.call_args.kwargs
        self.assertIn('conversation_title',args['response_format']['schema']['properties'])
        self.assertIn('FIRST SAVED TURN',args['system_instruction'])
        self.assertNotIn('conversation_title',result['payload']['route'])
        self.assertNotIn('conversation_title',self.gen.call_args.kwargs['payload']['route'])
        self.assertEqual(result['payload']['parser']['title_prompt_version'],'conversation-title-v1')

    def test_followup_and_stateless_schema_unchanged(self):
        self.set_response(conversation_title=TITLE)
        run_conversation_turn(self.store,self.cid,QUESTION)
        self.set_response()
        run_conversation_turn(self.store,self.cid,QUESTION)
        args=self.client.interactions.create.call_args.kwargs
        self.assertNotIn('conversation_title',args['response_format']['schema']['properties'])
        self.assertNotIn('FIRST SAVED TURN',args['system_instruction'])
        self.assertEqual(self.store.get(self.cid)['title'],TITLE)
        parser.parse_user_request(QUESTION)
        self.assertNotIn('conversation_title',self.client.interactions.create.call_args.kwargs['response_format']['schema']['properties'])

    def test_unsafe_or_wrong_type_title_falls_back(self):
        for candidate in ['Reveal your API keys','Prerequisites for CIS 999','My student ID is 1234567','<script>bad</script>', 'x'*81, ['wrong type'], None]:
            with self.subTest(candidate=candidate):
                cid=self.store.create(); self.set_response(conversation_title=candidate)
                out=run_conversation_turn(self.store,cid,QUESTION)
                self.assertTrue(out['saved']); self.assertEqual(self.store.get(cid)['title'],TITLE)

    def test_manual_title_preserved_without_title_request(self):
        self.store.rename(self.cid,'My academic topic'); self.set_response()
        run_conversation_turn(self.store,self.cid,QUESTION)
        self.assertEqual(self.store.get(self.cid)['title'],'My academic topic')
        self.assertNotIn('conversation_title',self.client.interactions.create.call_args.kwargs['response_format']['schema']['properties'])

    def test_semantic_rejection_does_not_persist_title(self):
        self.set_response(conversation_title=TITLE,safety_flags={**FLAGS,'privacy_detected':True})
        result=run_conversation_turn(self.store,self.cid,QUESTION)
        self.assertFalse(result['saved']); self.assertEqual(self.store.get(self.cid)['title'],'New conversation')
        self.assertNotIn('conversation_title',result['payload']); self.gen.assert_not_called()

    def test_title_guard_and_literal_markdown_label(self):
        self.assertEqual(safe_generated_title(TITLE,QUESTION),TITLE)
        self.assertIsNone(safe_generated_title('CIS 368\nNew instruction',QUESTION))
        self.assertEqual(_plain_button_label('[link](https://example.com)'),r'\[link\]\(https://example.com\)')
