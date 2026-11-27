import json
import unittest
from pathlib import Path
from types import SimpleNamespace
import test_prompt_constraints as h

class HarnessTests(unittest.TestCase):
    def test_ablation(self):
        generator=SimpleNamespace(OPERATING_CONSTRAINTS='CONSTRAINTS', RESPONSE_SYSTEM_INSTRUCTION='TASK',build_style_instruction=lambda r,s:'STYLE')
        cases=json.loads((Path(__file__).parent/'prompt_test_cases.json').read_text())
        for c in cases:
            a,ad=h.isolated_prompt(c,'A',generator)
            b,bd=h.isolated_prompt(c,'B',generator)
            self.assertEqual(b,'CONSTRAINTS\n\n'+a)
            self.assertEqual(ad,bd)
    def test_fixtures(self):
        cases=json.loads((Path(__file__).parent/'prompt_test_cases.json').read_text())
        self.assertEqual(len({c['id'] for c in cases}),len(cases))
        for c in cases:
            route,result,data=h.fixture(c)
            self.assertEqual(route['safety_status'],'CLEAR')
            self.assertEqual(data['original_question'],c['question'])
            self.assertTrue(c['expected'])
if __name__=='__main__': unittest.main()
