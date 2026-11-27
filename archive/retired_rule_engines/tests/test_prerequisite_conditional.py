"""Grade assumptions are separate from verified course-condition verdicts."""
import unittest
from pathlib import Path
from src.rag.prerequisite_engine import (
    PrerequisiteEngine, validate_rule, evaluate_rule, MET, NOT_MET, UNKNOWN, CONDITIONAL,
)
from src.rag.prerequisite_service import format_prerequisite_result

FIXTURE = Path(__file__).parent / 'fixtures' / 'prerequisite_course_records.json'

class ConditionalGradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = PrerequisiteEngine(FIXTURE)

    def evaluate(self, code, completed=(), concurrent=(), **kwargs):
        return self.engine.evaluate(code, completed_courses=completed, concurrent_courses=concurrent, **kwargs)

    def render(self, result):
        return format_prerequisite_result({'status':'PREREQUISITE_EVALUATION_RESULT','courses':[result]})

    def test_grade_condition_for_each_alternative(self):
        for target, alternatives in [('ACCT202',['ACCT201','ACCT211']),('ACCT341',['ACCT202','ACCT212'])]:
            for completed in alternatives:
                with self.subTest(target=target, completed=completed):
                    r = self.evaluate(target,[completed])
                    self.assertEqual(r['status'], UNKNOWN)
                    self.assertEqual(r['conditional_status'], CONDITIONAL)
                    self.assertEqual(r['grade_conditions'], [{'courses':[completed[:4]+' '+completed[4:]],'minimum_grade':2.0}])
                    self.assertIn('Assuming you completed', self.render(r))
                    self.assertIn('2.00 or higher', self.render(r))
                    self.assertNotIn('Prerequisite satisfaction cannot be determined', self.render(r))

    def test_both_alternatives_need_only_one_grade(self):
        r = self.evaluate('ACCT202',['ACCT201','ACCT211'])
        self.assertIn('at least one of ACCT 201, ACCT 211', self.render(r))

    def test_missing_course_not_conditional(self):
        r = self.evaluate('ACCT202',['CIS211'])
        self.assertEqual(r['status'],NOT_MET)
        self.assertNotIn('conditional_status',r)
        self.assertNotIn('Assuming you completed',self.render(r))

    def test_concurrent_not_completed(self):
        r = self.evaluate('ACCT202',concurrent=['ACCT201'])
        self.assertEqual(r['status'],NOT_MET)
        self.assertNotIn('conditional_status',r)

    def test_other_unknowns_not_assumed(self):
        for code, completed in [('CIS397',['CIS334']),('COSC236',['COSC175']),('COSC418',['ENGL317','COSC237'])]:
            r = self.evaluate(code,completed)
            self.assertEqual(r['status'],UNKNOWN)
            self.assertNotIn('conditional_status',r)

    def test_grade_and_consent_remains_unknown(self):
        rule = {'all_of':[{'minimum_grade':{'courses':['ACCT 201'],'value':2.0}}, {'unknown_condition':'Consent required'}]}
        validate_rule(rule)
        self.assertEqual(evaluate_rule(rule,{'ACCT 201'},set(),assume_minimum_grades=True)['status'],UNKNOWN)

    def test_plain_prerequisite_unchanged(self):
        r = self.evaluate('COSC237',['COSC236','MATH273'])
        self.assertEqual(r['status'],MET)
        self.assertNotIn('conditional_status',r)

    def test_historical_coverage_unchanged(self):
        r = self.evaluate('ACCT202',['ACCT201'],catalog_year='2022-2023')
        self.assertEqual(r['rule_status'],'NO_CATALOG_COVERAGE')
        self.assertNotIn('conditional_status',r)

    def test_bad_grade_nodes(self):
        for value in (True,'2.0',-1,5,float('nan')):
            with self.subTest(value=value),self.assertRaises(ValueError):
                validate_rule({'minimum_grade':{'courses':['ACCT 201'],'value':value}})

if __name__ == '__main__': unittest.main()
