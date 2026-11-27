"""Final application maintenance regressions; no live model calls."""
import unittest
from contextlib import nullcontext
from copy import deepcopy
from unittest.mock import patch

from src.evidence_citations import resolve_catalog_answer
from src.memory.context import AcademicContext
from src.memory.workflow import run_conversation_turn
from src.semantic_safety import SAFETY_TERMINAL_STATUSES, safety_payload
from src.ui.chat import STARTER_PROMPTS, stateless_turn
import test_shared_chat_ui as ui_tests
import test_memory_workflow as memory_tests


class FinalStarterTests(unittest.TestCase):
    setUp = ui_tests.SidebarTests.setUp
    launch = ui_tests.SidebarTests.launch

    def test_typed_and_clicked_starters_clear_before_submission(self):
        def empty(st):
            class Slot:
                def container(self): return nullcontext()
                def empty(self): st.events.append(('placeholder_cleared', (), {}))
            return Slot()
        for options, question in [({'question': 'What are the prerequisites for CIS 435?'}, 'What are the prerequisites for CIS 435?'), ({'action': STARTER_PROMPTS[0]}, STARTER_PROMPTS[0])]:
            with self.subTest(options=options):
                def submit(st, submitted, mode, store, cid, history):
                    self.assertEqual(submitted, question)
                    self.assertIn(('placeholder_cleared', (), {}), st.events)
                    self.assertEqual(history, [])
                    return False  # show the blocked/failed turn; no automatic rerun
                with patch.object(ui_tests.SidebarStreamlit, 'empty', empty), patch('src.ui.chat.submit', side_effect=submit) as run:
                    self.launch(**options)
                    run.assert_called_once()
                    st,_ = self.launch()
                    self.assertTrue(any(n=='button' and k.get('key','').startswith('tt_enhanced_starter_prompt_') for n,a,k in st.events))
                    self.assertFalse(any(n=='placeholder_cleared' for n,a,k in st.events))


class FinalHistoryTests(unittest.TestCase):
    setUp = memory_tests.MemoryTests.setUp
    seed = memory_tests.MemoryTests.seed
    call = memory_tests.MemoryTests.call

    @staticmethod
    def scope_payload():
        return {'route':{'safety_status':'CLEAR','intent':'OUT_OF_SCOPE'}, 'result':{'status':'OUT_OF_SCOPE'}, 'final_answer':'I can show current rules but cannot substitute them for historical ones.'}

    def test_scope_turn_preserved_after_next_turn_and_never_forwarded(self):
        from src.memory.database import ConversationStore
        store = ConversationStore('fully_enhanced', self.temp.name, db_factory=self.factory)
        cid = store.create()
        prior = AcademicContext(last_intent='PREREQUISITE_LOOKUP', target_courses=['CIS 435'])
        academic = {'route':{'safety_status':'CLEAR','intent':'PREREQUISITE_LOOKUP','target_courses':['CIS 435']},'result':{'status':'RAG_NO_EVIDENCE'}}
        store.append_turn(cid,0,'What were the prerequisites for CIS 435?','Historical descriptions unavailable.',prior,payload=academic)
        original=store.get(cid)
        question='Could you use the current prerequisites as a substitute for the historical ones?'
        with patch('src.memory.workflow.ask_fully_enhanced', return_value=self.scope_payload()):
            result=run_conversation_turn(store,cid,question)
        self.assertTrue(result['saved'])
        middle=store.get(cid)
        self.assertEqual(middle['context'],original['context'])
        self.assertEqual(middle['messages'][-2]['content'],question)
        self.assertTrue(all(m['local_transcript_only'] for m in middle['messages'][-2:]))
        self.assertEqual(middle['messages'][-1]['presentation']['diagnostics']['context_action'],'preserved_scope_refusal')
        # The next ordinary academic reply must retain the refusal on disk, but
        # the scope turn must not be forwarded as recent context to the model.
        answer={**academic,'final_answer':'Current description unavailable.'}
        with patch('src.memory.workflow.ask_fully_enhanced',return_value=answer) as ask:
            self.assertTrue(run_conversation_turn(store,cid,'Okay, what does the current catalog say?')['saved'])
        self.assertEqual(ask.call_args.kwargs['recent_messages'],original['messages'])
        self.assertEqual(ask.call_args.kwargs['context'],prior)
        after=store.get(cid)
        self.assertEqual(len(after['messages']),6)
        self.assertEqual(after['messages'][:4],middle['messages'])

    def test_storage_enforces_scope_context_isolation(self):
        self.seed(); before=self.store.get(self.cid)
        self.store.append_turn(self.cid,before['revision'],'Is the library open?','Outside my scope.',AcademicContext(),payload=self.scope_payload())
        row=self.store.get(self.cid)
        self.assertEqual(row['context'],before['context'])
        self.assertTrue(all(m['local_transcript_only'] for m in row['messages'][-2:]))

    def test_scope_rejection_cannot_bypass_safety(self):
        for status in SAFETY_TERMINAL_STATUSES:
            with self.subTest(status=status):
                payload=self.scope_payload();payload['route']['safety_status']=status
                with self.assertRaises(ValueError):
                    self.store.append_turn(self.cid,0,'What about the course?','Safe refusal.',AcademicContext(),payload=payload)
                payload=safety_payload(status,'test')
                with self.assertRaises(ValueError):
                    self.store.append_turn(self.cid,0,'What about the course?','Safe refusal.',AcademicContext(),payload=payload)
        self.assertEqual(self.store.get(self.cid)['messages'],[])

    def test_stateless_scope_refusal_can_remain_on_screen(self):
        with patch('src.enhanced.ask_fully_enhanced',return_value=self.scope_payload()):
            out=stateless_turn('Could you use current rules?','fully_enhanced')
        self.assertTrue(out['saved'])  # temporary display only, no database access


class MixedPageCitationTests(unittest.TestCase):
    RESULT={'status':'RAG_EVIDENCE_RETRIEVED','evidence':[
        {'text':'Example','metadata':{'source_file':filename,'catalog_pages':[page]}}
        for filename,page in [('2018-19_undergrad.pdf',348),('2018-19_undergrad.pdf',349),('2025-26_undergrad.pdf',372),('2018-19_undergrad.pdf',351)]]}

    def test_repeated_pages_in_one_list(self):
        raw='Required courses:\n\n- A [S1]\n- B [S1]\n- C [S1]\n- D [S2]\n- E [S2]\n\nElectives:\n\n- F [S2]\n- G [S2]'
        answer,v=resolve_catalog_answer(raw,self.RESULT)
        self.assertIn('- A\n- B\n- C\n- D\n- E',answer)
        self.assertIn('- F\n- G',answer)
        self.assertEqual(v.citation_diagnostics['reference_count'],7)
        self.assertTrue(answer.endswith('(2018-19_undergrad.pdf, pp. 348–349)'))
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'],6)
        self.assertEqual(v.warnings,())

    def test_nonconsecutive_pages_and_distinct_catalogs(self):
        raw='- A [S1].\n- B [S1].\n- C [S4].\n- D [S3].\n- E [S3].'
        answer,v=resolve_catalog_answer(raw,self.RESULT)
        self.assertEqual(answer,'- A (2018-19_undergrad.pdf, p. 348).\n- B (2018-19_undergrad.pdf, p. 348).\n- C (2018-19_undergrad.pdf, p. 351).\n- D (2025-26_undergrad.pdf, p. 372).\n- E (2025-26_undergrad.pdf, p. 372).')
        self.assertEqual(v.warnings,())
        self.assertEqual(v.citation_diagnostics['reference_count'],5)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'],0)

    def test_mixed_page_list_with_uncited_or_nested_item_preserved(self):
        for line in ('- Uncited item', '  - Nested [S1]','- Inline [S1] comparison [S2]'):
            with self.subTest(line=line):
                raw=f'- A [S1]\n{line}\n- B [S1]\n- C [S2]'
                answer,v=resolve_catalog_answer(raw,self.RESULT)
                self.assertTrue(answer.endswith('(2018-19_undergrad.pdf, pp. 348–349)'))
                self.assertNotIn('[S',answer)
                self.assertEqual(v.warnings,())

    def test_invalid_citation_prevents_consolidation_not_answer(self):
        answer,v=resolve_catalog_answer('- A [S1]\n- B [S1]\n- C [S2]\n- D [S999]',self.RESULT)
        self.assertTrue(v.allowed)
        self.assertIn('UNKNOWN_EVIDENCE_REFERENCE',v.warnings)
        self.assertIn('[S999]',answer)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'],0)


if __name__=='__main__': unittest.main()
