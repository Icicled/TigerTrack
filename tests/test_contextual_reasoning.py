"""Controlled regression tests; Gemini decisions are mocked, not benchmarked."""
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_memory_workflow import FakeDB, FLAGS
from src import request_parser as parser, orchestrator, enhanced as enhanced_llm
from src.memory.context import AcademicContext, CONTEXT_INSTRUCTION
from src.memory.database import ConversationStore
from src.memory.workflow import run_conversation_turn
from src.ui.presentation import build_presentation
from src.ui.chat import STYLE


class ContextualReasoningTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        rows={}
        def factory(path,**kwargs):
            db=FakeDB(path); db.rows=rows; return db
        self.store=ConversationStore('fully_enhanced', self.temp.name, db_factory=factory)
        self.cid=self.store.create()
        self.client=Mock()
        self.catalog=Mock(side_effect=lambda request, question: {
            'status':'RAG_EVIDENCE_RETRIEVED', 'coverage':[], 'evidence':[{ 'chunk_id':'fixture',
                'text':'Synthetic evidence.', 'metadata':{'course_code':request.target_courses[0] if request.target_courses else None,
                'source_file':'example.pdf','catalog_page':1}}]})
        self.generator=Mock(return_value='Synthetic grounded response [S1].')
        self.addCleanup(patch.stopall)
        patch.object(parser,'_build_client',return_value=self.client).start()
        patch.object(orchestrator,'dispatch_catalog',self.catalog).start()
        patch.object(enhanced_llm,'generate_grounded_response',self.generator).start()

    def turn(self, question, intent, **fields):
        self.client.interactions.create.return_value=SimpleNamespace(output_text=json.dumps({'safety_flags':FLAGS,'intent':intent,**fields}))
        out=run_conversation_turn(self.store,self.cid,question)
        return out,self.client.interactions.create.call_args.kwargs

    def lookup(self):
        return self.turn('What are the prerequisites for CIS 368?','PREREQUISITE_LOOKUP',target_courses=['CIS 368'])

    def test_lookup_to_eligibility_context_and_diagnostics(self):
        first, args=self.lookup()
        self.assertEqual(args['input'],'What are the prerequisites for CIS 368?')
        self.assertNotIn('Synthetic contextual examples',args['system_instruction'])
        first_d=self.store.get(self.cid)['messages'][-1]['presentation']['diagnostics']
        self.assertFalse(first_d['context_forwarded_to_parser']); self.assertTrue(first_d['context_saved'])
        self.assertEqual(first_d['next_academic_context']['target_courses'],['CIS 368'])
        out,args=self.turn("I've completed CIS 211 and COSC 236. What am I missing?",'PREREQUISITE_ELIGIBILITY',target_courses=['CIS 368'],completed_courses=['CIS 211','COSC 236'])
        self.assertEqual(json.loads(args['input'])['previous_academic_context']['last_intent'],'PREREQUISITE_LOOKUP')
        self.assertIn('Synthetic contextual examples',args['system_instruction'])
        self.assertFalse(args['store'])
        d=self.store.get(self.cid)['messages'][-1]['presentation']['diagnostics']
        self.assertEqual(d['parsed_intent'],'PREREQUISITE_ELIGIBILITY')
        self.assertEqual(d['routed_intent'],'PREREQUISITE_ELIGIBILITY')
        self.assertEqual(d['parsed_target_courses'],['CIS 368'])
        self.assertEqual(d['parsed_completed_courses'],['CIS 211','COSC 236'])
        self.assertTrue(d['context_forwarded_to_parser']); self.assertTrue(d['context_validation_passed'])
        self.assertEqual(d['previous_academic_context']['target_courses'],['CIS 368'])
        self.assertEqual(d['next_academic_context']['completed_courses'],['CIS 211','COSC 236'])
        self.assertIsNone(d['parsed_other_academic_fields']['catalog_year'])
        self.assertEqual(self.catalog.call_args.args[0].target_courses,['CIS 368'])
        # Diagnostics not part of the model-facing schema or request dump.
        self.assertNotIn('_context_forwarded',args['response_format']['schema']['properties'])
        self.assertNotIn('_context_forwarded',out['payload']['route'])
        self.assertNotIn('memory_diagnostics',json.loads(args["input"]))

    def test_explicit_prerequisite_followup(self):
        self.lookup()
        self.turn("I've completed CIS 211 and COSC 236. What prerequisites am I missing?",'PREREQUISITE_ELIGIBILITY',target_courses=['CIS 368'],completed_courses=['CIS 211','COSC 236'])
        self.assertEqual(self.catalog.call_args.args[0].target_courses,['CIS 368'])

    def test_same_task_clarification_keeps_anchor_but_clears_coursework(self):
        self.lookup()
        self.turn('I completed CIS 211. What is missing?','PREREQUISITE_ELIGIBILITY',target_courses=['CIS 368'],completed_courses=['CIS 211'])
        self.generator.return_value='Please clarify the coursework.'
        self.catalog.reset_mock()
        self.turn('Actually I may not have completed it.','PREREQUISITE_ELIGIBILITY',needs_clarification=True)
        self.catalog.assert_not_called()
        row=self.store.get(self.cid)
        self.assertEqual(row['context']['target_courses'],['CIS 368'])
        self.assertEqual(row['context']['completed_courses'],[])
        self.assertEqual(row['messages'][-1]['presentation']['diagnostics']['context_action'],'retained_task_anchors_only')
        self.generator.return_value='Synthetic grounded response [S1].'
        self.turn('I completed COSC 236 instead.','PREREQUISITE_ELIGIBILITY',target_courses=['CIS 368'],completed_courses=['COSC 236'])
        self.assertEqual(self.store.get(self.cid)['context']['completed_courses'],['COSC 236'])

    def test_explicit_task_change_does_not_keep_old_target(self):
        self.lookup(); self.catalog.reset_mock(); self.generator.return_value='Which catalog and track?'
        self.turn('What are my remaining degree requirements?','DEGREE_REQUIREMENT_STATUS',needs_clarification=True)
        self.catalog.assert_not_called()
        ctx=self.store.get(self.cid)['context']
        self.assertIsNone(ctx['last_intent'])
        self.assertEqual(ctx['previous_task']['target_courses'],['CIS 368'])
        self.assertEqual(ctx['pending_task']['last_intent'],'DEGREE_REQUIREMENT_STATUS')
        self.assertEqual(ctx['completed_courses'],[])

    def test_invalid_inherited_role_clears_context_and_reports_validation(self):
        self.lookup(); self.catalog.reset_mock(); self.generator.return_value='Please clarify.'
        self.turn('Do I meet the requirements?','PREREQUISITE_ELIGIBILITY',target_courses=['CIS 368'],completed_courses=['CIS 368'])
        self.catalog.assert_not_called()
        row=self.store.get(self.cid)
        d=row['messages'][-1]['presentation']['diagnostics']
        self.assertFalse(d['context_validation_passed']); self.assertTrue(d['parser_needs_clarification'])
        self.assertFalse(d['parsed_needs_clarification']); self.assertTrue(d['schema_validation_passed'])
        self.assertEqual(d['context_action'],'cleared_invalid_context')
        self.assertEqual(row['context'],AcademicContext().model_dump())

    def test_citation_warning_reason_without_raw_diagnostics(self):
        self.generator.return_value='Unsupported citation (invented.pdf, p. 999).'
        out,_=self.lookup()
        d=self.store.get(self.cid)['messages'][-1]['presentation']['diagnostics']
        self.assertTrue(d['generator_attempted']); self.assertFalse(d['generator_fallback_used'])
        self.assertNotIn('generator_error_type',d)
        self.assertIn('UNAUTHORIZED_PDF',d['citation_warnings'])
        self.assertNotIn('invented.pdf',json.dumps(d))

    def test_empty_generation_failure_reason(self):
        self.generator.return_value='  '
        self.lookup()
        d=self.store.get(self.cid)['messages'][-1]['presentation']['diagnostics']
        self.assertTrue(d['generator_fallback_used'])
        self.assertEqual(d['generator_error_type'],'EmptyResponse')

    def test_numeric_rate_failure_without_exception_message(self):
        class ClientError(Exception):
            code=429
        self.generator.side_effect=ClientError('DO NOT STORE THIS EXCEPTION MESSAGE')
        self.lookup()
        d=self.store.get(self.cid)['messages'][-1]['presentation']['diagnostics']
        self.assertEqual(d['generator_error_type'],'ClientError'); self.assertEqual(d['generator_http_status'],429)
        self.assertNotIn('DO NOT STORE',json.dumps(d))

    def test_diagnostics_exclude_free_text(self):
        payload={'route':{'safety_status':'CLEAR','intent':'PREREQUISITE_LOOKUP','named_course_mentions':['SENSITIVE RAW TEXT'], 'target_courses':['CIS 368','SENSITIVE RAW TEXT'], 'missing_information':['SENSITIVE RAW TEXT']},'result':{'status':'INSUFFICIENT_INFORMATION'}, 'response_generator':{'fallback_used':True,'error_type':'SENSITIVE RAW TEXT','output_validation':['SENSITIVE RAW TEXT']}}
        d=build_presentation(payload,'Example')['diagnostics']
        self.assertEqual(d['parsed_target_courses'],['CIS 368']); self.assertNotIn('SENSITIVE RAW TEXT',json.dumps(d))
        payload['route']['safety_status']='PRIVACY_BLOCKED'
        self.assertNotIn('parsed_target_courses',build_presentation(payload,'Blocked')['diagnostics'])

    def test_parser_prompt_conflict_resolved(self):
        self.assertIn('Only if no target can be resolved',parser.PARSER_SYSTEM_INSTRUCTION)
        self.assertIn('DEGREE_REQUIREMENT_STATUS unless the user indicates degree/major/track scope',CONTEXT_INSTRUCTION)
        self.assertIn('An explicit\n  task change',CONTEXT_INSTRUCTION)
        self.assertIn('previously established target',CONTEXT_INSTRUCTION)

    def test_gold_style_scoped_to_chat_input(self):
        self.assertIn('[data-testid="stChatInput"]:focus-within',STYLE)
        self.assertIn('[data-testid="stChatInput"] button:not(:disabled)',STYLE)
        self.assertIn('border-color:#ffbf19 !important',STYLE)
        self.assertNotIn('stAlert',STYLE)

if __name__=='__main__': unittest.main()
