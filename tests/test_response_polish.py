import unittest
from contextlib import nullcontext
from src.ui.chat import render_answer
from src.ui.presentation import build_presentation
from src.response_examples import build_style_instruction

class Display:
    def __init__(self): self.panels=[]; self.content=[]
    def expander(self,label): self.panels.append(label); return nullcontext()
    def markdown(self,text): self.content.append(text)
    caption=markdown
    text=markdown
    def dataframe(self,rows,**kwargs): self.content.append(rows)

class PolishTests(unittest.TestCase):
    def test_no_source_no_panel_even_for_old_history(self):
        st=Display(); render_answer(st,{'presentation':{'version':1,'summary':'Not found','verified_result':'No exact course description found.'}},False)
        self.assertEqual(st.panels,[]); self.assertEqual(st.content,['Not found'])
    def test_combined_panel(self):
        st=Display(); render_answer(st,{'presentation':{'version':1,'summary':'Answer','verified_result':'Verified','catalog_evidence':[{'course':'DEMO 100','citation':'Catalog p. 1','text':'Evidence'}]}},False)
        self.assertEqual(st.panels,['Verified academic result and evidence']); self.assertIn('Verified',st.content); self.assertIn('Evidence',st.content)
    def test_missing_lookup_does_not_create_verified_result(self):
        payload={'result':{'status':'RAG_NO_EVIDENCE','evidence':[]},'response_generator':{'mode':'gemini_grounded_response'}}
        view=build_presentation(payload,'Not found'); self.assertNotIn('verified_result',view); self.assertEqual(view['summary'],'Not found')
    def test_lookup_style_has_optional_followup_and_example(self):
        prompt=build_style_instruction({'intent':'PREREQUISITE_LOOKUP'}, {'status':'RAG_EVIDENCE_RETRIEVED','evidence':[]})
        self.assertIn('no obligatory invitation',prompt); self.assertIn('three prerequisite requirements',prompt); self.assertIn('one course from each alternative group',prompt)
    def test_transfer_panel(self):
        st=Display(); render_answer(st,{'presentation':{'version':1,'summary':'Answer','transfer_evidence':[{'Row':1}]}},False)
        self.assertEqual(len(st.panels),1); self.assertIn([{'Row':1}],st.content)
