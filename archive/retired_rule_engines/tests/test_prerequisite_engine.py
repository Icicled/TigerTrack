import json
import tempfile
import unittest
from itertools import product
from pathlib import Path
from src.rag.prerequisite_engine import PrerequisiteEngine, MET, NOT_MET, UNKNOWN, validate_rule

FIXTURE = Path(__file__).parent / 'fixtures' / 'prerequisite_course_records.json'

class PrerequisiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = PrerequisiteEngine(FIXTURE)
    def check(self, code, completed=(), concurrent=(), status=MET):
        self.assertEqual(self.engine.evaluate(code, completed_courses=completed, concurrent_courses=concurrent)['status'], status)
    def test_all_69_source_links(self):
        self.assertEqual(len(self.engine.rules),69)
        for code in self.engine.rules:
            with self.subTest(code=code):
                self.assertIn(self.engine.evaluate(code)['rule_status'], {'ENCODED_RULE','NO_EXPLICIT_LABEL_FOUND'})
    def test_cosc237_truth_table(self):
        codes=['COSC 236','MATH 211','MATH 273']
        for a,b,c in product([False,True],repeat=3):
            with self.subTest(a=a,b=b,c=c):
                self.check('COSC237',[code for code,on in zip(codes,[a,b,c]) if on],status=MET if a and (b or c) else NOT_MET)
    def test_cis350_nested_alternatives(self):
        codes=['CIS 239','CIS 334','COSC 336','ITEC 315','ITEC 325']
        for a,b,c,d,e in product([False,True],repeat=5):
            with self.subTest(flags=(a,b,c,d,e)):
                self.check('CIS350',[code for code,on in zip(codes,[a,b,c,d,e]) if on],status=MET if (a and (b or c)) or (d and e) else NOT_MET)
    def test_concurrent_explicit(self):
        self.check('CIS379',['CIS211','COSC237'],['MATH263'])
        self.check('CIS379',['CIS211'],['COSC237','MATH263'],NOT_MET)
        self.check('CIS458',['MATH263'],['COSC336'])
        self.check('CIS458',['CIS334'],['MATH263'],NOT_MET)
    def test_corequisite(self):
        self.check('CIS475',['CIS379','CIS458'],['CIS435'])
        self.check('CIS475',['ITEC411','CIS458','CIS435'])
        self.check('CIS475',['CIS379','CIS458'],status=NOT_MET)
    def test_placement_unknown(self):
        self.check('COSC236',['COSC175'],status=UNKNOWN)
        self.check('COSC236',['COSC175','ECON205'])
        self.check('COSC236',['MATH115'],status=NOT_MET)
        self.check('MATH273',status=UNKNOWN)
        self.check('MATH273',['MATH117'])
    def test_standing_unknown(self):
        self.check('CIS377',status=UNKNOWN)
        self.check('COSC418',['ENGL317','COSC237'],status=UNKNOWN)
    def test_equivalent_and_higher_unknown(self):
        self.check('ENGL317',status=UNKNOWN)
        self.check('ENGL317',['ENGL190'])
        self.check('MATH231',['MATH330'],status=UNKNOWN)
    def test_no_label_not_automatic_eligibility(self):
        for code in ['CIS211','COSC175']:
            self.assertEqual(self.engine.evaluate(code)['rule_status'],'NO_EXPLICIT_LABEL_FOUND')
            self.check(code,status=UNKNOWN)
    def test_unencoded_and_missing(self):
        self.assertEqual(self.engine.evaluate('ENGL102')['rule_status'],'RULE_NOT_AVAILABLE')
        self.assertEqual(self.engine.evaluate('ZZZZ999')['rule_status'],'COURSE_NOT_FOUND')
    def test_historical_coverage(self):
        self.assertEqual(self.engine.evaluate('COSC237',catalog_year='2022-2023')['rule_status'],'NO_CATALOG_COVERAGE')
    def test_credit_restriction_notes_retained(self):
        r=self.engine.evaluate('CIS334',completed_courses=['COSC237','COSC336'])
        self.assertEqual(r['status'],MET)
        self.assertIn('Not open',r['notes'][0])
        self.assertIn('Course-condition check only',r['notice'])
    def test_source_change_fails_closed(self):
        data=json.loads(FIXTURE.read_text()); next(x for x in data['chunks'] if x['metadata']['course_code']=='COSC 237')['text']+=' Changed.'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'chunks.json';p.write_text(json.dumps(data))
            r=PrerequisiteEngine(p).evaluate('COSC237',completed_courses=['COSC236','MATH211'])
            self.assertEqual((r['rule_status'],r['status']),('SOURCE_MISMATCH',UNKNOWN))
    def test_malformed_rules(self):
        for node in [{'all_of':[]},{'course':'CIS 211','concurrent_allowed':'false'},{'unknown_condition':''},{'bad':True}]:
            with self.subTest(node=node),self.assertRaises(ValueError):validate_rule(node)
    def test_normalization_and_duplicate_codes(self):
        self.check('cosc237',['cosc236','math211','MATH 211'])
    def test_invalid_code(self):
        with self.assertRaises(ValueError):self.engine.evaluate('not a code')

if __name__=='__main__': unittest.main()
