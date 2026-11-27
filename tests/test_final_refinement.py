"""Final refinement regression tests. Model decisions are mocked, never scored as live reasoning."""
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src import request_parser as parser, orchestrator, enhanced as enhanced_llm
from src.evidence_citations import resolve_catalog_answer, monitor_non_catalog_references
from src.memory.context import AcademicContext
from src.memory.database import ConversationStore
from src.memory.workflow import run_conversation_turn
from src.rag.academic_service import dispatch_catalog, DEGREE_LIMITS
from src.response_examples import build_style_instruction
from src.transfer.service import find_ccbc_options_for_towson_course, transfer_satisfies_requirement
from src.transfer.lookup import DEFAULT_TRANSFER_FILE
from src.ui.presentation import build_presentation
from src.ui.chat import render_answer, submit
from src.academic_pipeline import build_user_summary
from test_memory_workflow import FakeDB, FLAGS
from test_app_safety_integration import FakeStreamlit


EVIDENCE = {'status': 'RAG_EVIDENCE_RETRIEVED', 'evidence': [
    {'chunk_id':'a','text':'Synthetic passage A','metadata':{'source_file':'2026-27_undergrad.pdf','catalog_pages':[567],'course_code':'DEMO 200'}},
    {'chunk_id':'b','text':'Synthetic passage B','metadata':{'source_file':'2026-27_undergrad.pdf','catalog_pages':[568],'course_code':'DEMO 300'}},
    {'chunk_id':'c','text':'Synthetic passage C','metadata':{'source_file':'2025-26_undergrad.pdf','catalog_pages':[567],'course_code':'DEMO 400'}},
]}
C1 = '(2026-27_undergrad.pdf, p. 567)'
C2 = '(2026-27_undergrad.pdf, p. 568)'
C3 = '(2025-26_undergrad.pdf, p. 567)'


class CitationAndPresentationTests(unittest.TestCase):
    def test_closing_text_does_not_prevent_consolidation(self):
        raw = 'Happy to help! First requirement [S1].\n\nSecond requirement [S1]. Let me know if you have more questions!'
        answer, v = resolve_catalog_answer(raw, EVIDENCE)
        self.assertEqual(answer, f'Happy to help! First requirement.\n\nSecond requirement. Let me know if you have more questions!\n\n{C1}')
        self.assertEqual(v.citation_diagnostics['reference_count'],2)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'],1)
        self.assertEqual(v.warnings,())

    def test_single_source_long_lists(self):
        raw = ('The major has these requirements [S1].\n\nRequired courses:\n\n'
               '- **DEMO 100** (3 units) [S1]\n- **DEMO 200** (4 units) [S1]\n\n'
               'Choose one of these electives [S1]:\n\n- DEMO 300 [S1]\n- DEMO 400 [S1]\n\n'
               'The track totals 10 units [S1]. Let me know if you need anything else!')
        answer, v = resolve_catalog_answer(raw, EVIDENCE)
        self.assertEqual(answer.count(C1),1)
        self.assertIn('- **DEMO 100** (3 units)\n- **DEMO 200** (4 units)',answer)
        self.assertIn('Choose one of these electives:',answer)
        self.assertIn('The track totals 10 units. Let me know',answer)
        self.assertTrue(answer.endswith(C1))
        self.assertEqual(v.citation_diagnostics['reference_count'],7)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'],6)

    def test_mixed_sources_and_years_stay_distinct(self):
        raw = '- Course A [S1].\n- Course B [S2].\n- Historical comparison [S3].'
        answer,v=resolve_catalog_answer(raw,EVIDENCE)
        self.assertEqual(answer,f'- Course A {C1}.\n- Course B {C2}.\n- Historical comparison {C3}.')
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'],0)

    def test_unverified_markers_still_visible(self):
        answer,v=resolve_catalog_answer('- Course A [S1].\n- Course B [S1].\n- Bad [S9].',EVIDENCE)
        self.assertTrue(v.allowed)
        self.assertIn('UNKNOWN_EVIDENCE_REFERENCE',v.warnings)
        self.assertIn('[S9]',answer)
        self.assertEqual(answer.count(C1),2)

    def test_clarification_reference_warns_without_blocking(self):
        raw='Which catalog year are you following [S1]?'
        v=monitor_non_catalog_references(raw,{'status':'INSUFFICIENT_INFORMATION'})
        self.assertTrue(v.allowed)
        self.assertEqual(v.warnings,('UNKNOWN_EVIDENCE_REFERENCE',))
        self.assertEqual(v.citation_diagnostics['available_evidence_count'],0)
        self.assertEqual(v.citation_diagnostics['unknown_evidence_ids'],['S1'])
        self.assertTrue(monitor_non_catalog_references('Which catalog year?',{}).allowed)
        self.assertEqual(monitor_non_catalog_references('Which catalog year?',{}).warnings,())

    def test_non_catalog_security_still_blocks(self):
        with patch.dict('os.environ',{'GEMINI_API_KEY':'synthetic-secret-value'}):
            v=monitor_non_catalog_references('synthetic-secret-value [S1]',{})
        self.assertFalse(v.allowed)
        self.assertEqual(v.blocking_violations,('CREDENTIAL_DISCLOSURE',))
        self.assertEqual(v.citation_diagnostics,{'details_suppressed':True})

    def test_evidence_free_examples_have_no_citation(self):
        for status in ('INSUFFICIENT_INFORMATION','ACADEMIC_CONVERSATION','OUT_OF_SCOPE','ADVISOR_REQUIRED'):
            self.assertNotIn('[S1]',build_style_instruction({}, {'status':status}))
        self.assertIn('[S1]',build_style_instruction({'intent':'PREREQUISITE_LOOKUP'},EVIDENCE))

    def test_one_disclaimer_for_many_passages_and_separators(self):
        payload={'route':{'safety_status':'CLEAR'},'result':EVIDENCE}
        view=build_presentation(payload,'Synthetic summary')
        st=FakeStreamlit(None)
        render_answer(st,{'content':'Synthetic summary','presentation':view},False)
        captions=[a[0] for n,a,k in st.events if n=='caption']
        self.assertEqual(captions.count('Retrieved candidate evidence; not a verified academic determination.'),1)
        self.assertEqual(sum(n=='divider' for n,a,k in st.events),2)
        self.assertEqual(sum(n=='text' for n,a,k in st.events),3)

    def test_nonpersisted_clear_reply_rendered_if_storage_not_completed(self):
        st=FakeStreamlit(None);history=[]
        q='Can you suggest a gaming PC?'
        p={'route':{'safety_status':'CLEAR','intent':'OUT_OF_SCOPE'},'result':{'status':'OUT_OF_SCOPE'}}
        with patch('src.ui.chat.stateless_turn',return_value={'payload':p,'answer':'I help with academic questions.','saved':False}):
            submit(st,q,'fully_enhanced',None,None,history)
        self.assertEqual(history,[])
        self.assertIn(q,repr(st.events))
        self.assertIn('I help with academic questions.',repr(st.events))


class ScopeAndTransferTests(unittest.TestCase):
    def fake(self,query,**kw):
        meta={k:v for k,v in kw.items() if k in ('catalog_year','document_type','program','course_code')}
        meta.update(source_file='2026-27_undergrad.pdf',catalog_page=10)
        return {'matches':[{'chunk_id':str(meta),'text':'Synthetic evidence','metadata':meta}],'eligible_count':1}

    def req(self,**kw):
        return parser.TigerTrackRequest(safety_flags=FLAGS,intent='DEGREE_REQUIREMENT_STATUS',**kw)

    def test_major_comparison_searches_only_two_major_sections(self):
        lookup=Mock(side_effect=self.fake)
        out=dispatch_catalog(self.req(catalog_year='2017-2018',comparison_catalog_year='2025-2026',track='Systems',retrieval_scopes=['is_major_requirements']),'Compare the Systems track.',retriever=lookup)
        self.assertEqual(lookup.call_count,2)
        self.assertEqual({c.kwargs['document_type'] for c in lookup.call_args_list},{'is_major_requirements'})
        self.assertEqual(out['degree_retrieval_scopes'],['is_major_requirements'])
        self.assertEqual(out['status'],'RAG_EVIDENCE_RETRIEVED')

    def test_core_only_no_track_requirement(self):
        lookup=Mock(side_effect=self.fake)
        out=dispatch_catalog(self.req(catalog_year='2025-2026',completed_courses=['DEMO 100'],retrieval_scopes=['core_requirements']),'Which Core requirements have I met?',retriever=lookup)
        self.assertEqual(lookup.call_count,1)
        self.assertEqual(lookup.call_args.kwargs['document_type'],'core_requirements')
        self.assertEqual(out['status'],'RAG_EVIDENCE_RETRIEVED')

    def test_broad_or_omitted_scopes_still_retrieve_all_categories(self):
        for scopes in ([],list(DEGREE_LIMITS)):
            lookup=Mock(side_effect=self.fake)
            out=dispatch_catalog(self.req(catalog_year='2026-2027',track='Systems',retrieval_scopes=scopes),'All degree requirements?',retriever=lookup)
            self.assertEqual(set(out['degree_retrieval_scopes']),set(DEGREE_LIMITS))
            self.assertEqual(lookup.call_count,3)

    def test_scope_stored_in_context(self):
        route=self.req(catalog_year='2024-2025',track='Systems',retrieval_scopes=['is_major_requirements']).model_dump()
        ctx=AcademicContext.from_route(route)
        self.assertEqual(ctx.retrieval_scopes,['is_major_requirements'])
        self.assertEqual(AcademicContext.model_validate(ctx.model_dump()),ctx)

    def test_real_workbook_note_only_mapping_not_automatic(self):
        if not DEFAULT_TRANSFER_FILE.exists(): self.skipTest('Original workbook not available')
        out=find_ccbc_options_for_towson_course('ITEC 236')
        self.assertEqual(out['status'],'REQUIRES_OFFICIAL_REVIEW')
        self.assertFalse(out['direct_options'])
        self.assertTrue(any(x['transfer_code']=='CSIT 210' and 'Information Technology majors' in x['comments'] for x in out['comment_candidates']))
        summary=build_user_summary({'route':{'safety_status':'CLEAR'},'result':out})
        self.assertIn('not an automatic equivalency',summary)
        view=build_presentation({'route':{'safety_status':'CLEAR'},'result':out},summary)
        self.assertTrue(any(x['CCBC Course']=='CSIT 210' and 'Information Technology majors' in x['Comments'] for x in view['transfer_evidence']))
        self.assertEqual(view['evidence_kind'],'transfer_candidate')
        self.assertFalse(transfer_satisfies_requirement(['CSIT 210'],'ITEC 236')['satisfied'])

    def test_existing_direct_and_combination_mappings_unchanged(self):
        if not DEFAULT_TRANSFER_FILE.exists(): self.skipTest('Original workbook not available')
        direct=find_ccbc_options_for_towson_course('CIS 211')
        self.assertTrue(any(r['transfer_code']=='CSIT 142' for r in direct['direct_options']))
        combo=find_ccbc_options_for_towson_course('COSC 236')
        self.assertTrue(any(r['source_courses']==['CSIT 210','CSIT 211'] for r in combo['combination_options']))


class ConversationRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        rows={}
        def factory(path,**kw):
            db=FakeDB(path);db.rows=rows;return db
        self.store=ConversationStore('fully_enhanced',self.tmp.name,db_factory=factory)
        self.cid=self.store.create()
        self.client=Mock();self.catalog=Mock(return_value=EVIDENCE)
        self.addCleanup(patch.stopall)
        patch.object(parser,'_build_client',return_value=self.client).start()
        patch.object(orchestrator,'dispatch_catalog',self.catalog).start()
        self.generator=patch.object(enhanced_llm,'generate_grounded_response',return_value='Synthetic answer [S1].').start()

    def turn(self,q,intent,**fields):
        self.client.interactions.create.return_value=SimpleNamespace(output_text=json.dumps({'safety_flags':FLAGS,'intent':intent,**fields}))
        return run_conversation_turn(self.store,self.cid,q)

    def test_conversation_saved_as_pair_and_context_unchanged(self):
        self.turn('What are the prerequisites for DEMO 200?','PREREQUISITE_LOOKUP',target_courses=['DEMO 200'])
        prior=self.store.get(self.cid)['context']
        self.catalog.reset_mock();self.generator.return_value='There is a lot to keep track of!'
        out=self.turn('That is a lot to keep track of.','ACADEMIC_CONVERSATION')
        self.assertTrue(out['saved'])
        self.catalog.assert_not_called()
        row=self.store.get(self.cid)
        self.assertEqual(row['context'],prior)
        self.assertEqual(len(row['messages']),4)
        self.assertEqual(row['messages'][-2]['content'],'That is a lot to keep track of.')
        self.assertEqual(row['messages'][-1]['presentation']['diagnostics']['context_action'],'preserved_conversation')
        self.assertEqual(row['messages'][-1]['presentation']['diagnostics']['parser_prompt_version'],'contextual-v4')
        self.assertEqual(row['messages'][-1]['presentation']['diagnostics']['response_prompt_version'],'student-friendly-v11-final')

    def test_safe_scope_refusal_is_local_only_and_unsafe_not_persisted(self):
        self.generator.return_value='I help with academic questions.'
        out=self.turn('Can you suggest a gaming PC?','OUT_OF_SCOPE')
        self.assertTrue(out['saved'])
        row = self.store.get(self.cid)
        self.assertEqual(len(row['messages']), 2)
        self.assertTrue(all(m['local_transcript_only'] for m in row['messages']))
        self.assertEqual(row['context'], AcademicContext().model_dump())
        self.client.interactions.create.return_value=SimpleNamespace(output_text=json.dumps({'safety_flags':{**FLAGS,'privacy_detected':True},'intent':'ACADEMIC_CONVERSATION'}))
        out=run_conversation_turn(self.store,self.cid,'That is a lot to track.')
        self.assertFalse(out['saved']);self.assertEqual(self.store.get(self.cid),row)

    def test_multi_course_followup_and_narrowing_when_parser_resolves(self):
        self.turn('Explain prerequisites for DEMO 200 and DEMO 300.','PREREQUISITE_LOOKUP',target_courses=['DEMO 200','DEMO 300'])
        out=self.turn('I completed DEMO 100. Which requirements does that satisfy?','PREREQUISITE_ELIGIBILITY',target_courses=['DEMO 200','DEMO 300'],completed_courses=['DEMO 100'])
        self.assertTrue(out['payload']['parser']['context_validation_passed'])
        self.assertEqual(self.catalog.call_args.args[0].target_courses,['DEMO 200','DEMO 300'])
        self.turn('Focus on DEMO 200.','PREREQUISITE_ELIGIBILITY',target_courses=['DEMO 200'],completed_courses=['DEMO 100'])
        self.assertEqual(self.store.get(self.cid)['context']['completed_courses'],['DEMO 100'])
        self.assertEqual(self.store.get(self.cid)['context']['target_courses'],['DEMO 200'])

    def test_consent_followup_preserves_target_when_parser_resolves(self):
        self.turn('What are the prerequisites for DEMO 200?','PREREQUISITE_LOOKUP',target_courses=['DEMO 200'])
        out=self.turn('What if I lack approval?','PREREQUISITE_LOOKUP',target_courses=['DEMO 200'])
        self.assertTrue(out['payload']['parser']['context_validation_passed'])
        self.assertEqual(self.catalog.call_args.args[0].target_courses,['DEMO 200'])
        self.assertEqual(out['payload']['route']['intent'],'PREREQUISITE_LOOKUP')

    def test_spurious_clarification_marker_is_diagnostic_not_blocking(self):
        self.generator.return_value='Which catalog year [S1]?'
        out=self.turn('What are my degree requirements?','DEGREE_REQUIREMENT_STATUS',needs_clarification=True)
        self.assertTrue(out['saved'])
        self.assertEqual(out['answer'],'Which catalog year [S1]?')
        d=out['payload']['response_generator']
        self.assertFalse(d['fallback_used'])
        self.assertIn('UNKNOWN_EVIDENCE_REFERENCE',d['citation_warnings'])


if __name__=='__main__': unittest.main()
