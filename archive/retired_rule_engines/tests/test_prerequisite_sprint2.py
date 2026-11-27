"""Source-backed regression scenarios for the expanded rule inventory."""
from itertools import product
from pathlib import Path
import unittest
from src.rag.prerequisite_engine import PrerequisiteEngine, MET, NOT_MET, UNKNOWN

FIXTURE=Path(__file__).parent/'fixtures'/'prerequisite_course_records.json'

class TrackRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.engine=PrerequisiteEngine(FIXTURE)
    def check(self,code,completed=(),concurrent=(),expected=MET):
        self.assertEqual(self.engine.evaluate(code,completed_courses=completed,concurrent_courses=concurrent)['status'],expected)
    def test_cis368_all_32_combinations(self):
        codes=['CIS211','COSC236','ITEC236','MATH231','ECON205']
        for a,b,c,d,e in product([False,True],repeat=5):
            with self.subTest(bits=(a,b,c,d,e)):
                self.check('CIS368',[k for k,v in zip(codes,(a,b,c,d,e)) if v],expected=MET if a and (b or c) and (d or e) else NOT_MET)
        self.check('CIS368',['CIS211','ITEC236','MATH330'])
    def test_cis468_alternatives(self):
        for code in ['CIS334','COSC336','ITEC345']:
            self.check('CIS468',['CIS328',code])
            self.check('CIS468',[code],expected=NOT_MET)
        self.check('CIS468',['CIS328'],expected=NOT_MET)
    def test_cis328_and_428_consent(self):
        self.check('CIS328',['CIS211','MATH330'])
        self.check('CIS328',['MATH330'],expected=UNKNOWN)
        self.check('CIS428',['CIS328','ITEC345'])
        self.check('CIS428',['CIS328'],expected=UNKNOWN)
    def test_grade_not_inferred(self):
        self.check('ACCT202',['ACCT201'],expected=UNKNOWN)
        self.check('ACCT202',expected=NOT_MET)
        self.check('ACCT341',['ACCT212'],expected=UNKNOWN)
        self.check('ACCT301',['ACCT202'])
    def test_consent_and_non_course(self):
        self.check('CIS397',['COSC336'],expected=UNKNOWN)
        self.check('CIS397',expected=NOT_MET)
        for code in ['CIS433','CIS495','CIS265','ART103','MKTG341','MNGT361']:
            self.check(code,expected=UNKNOWN)
        for code in ['ITEC423','ITEC427']:
            self.check(code,['ITEC231']); self.check(code,expected=UNKNOWN)
    def test_art_conditions(self):
        self.check('ART217',['ART101','ART103'])
        self.check('ART217',['ART101'],expected=UNKNOWN)
        self.check('ART365',['ART219'],expected=UNKNOWN)
        self.check('ART365',expected=NOT_MET)
    def test_it_corequisite(self):
        self.check('ITEC336',['CIS211'],['ITEC236'])
        self.check('ITEC336',['CIS211','COSC236'])
        self.check('ITEC336',[],['CIS211','ITEC236'],NOT_MET)
    def test_business_major_standing_unknown(self):
        self.check('EBTM365',['EBTM251','EBTM300','MATH233'],expected=UNKNOWN)
        self.check('EBTM365',['EBTM251','MATH233'],expected=NOT_MET)
        self.check('EBTM419',['EBTM365'],expected=UNKNOWN)
        self.check('EBTM454',['MNGT337','MNGT365'],expected=UNKNOWN)
        self.check('HCMN305',['HLTH207'],expected=UNKNOWN)
        self.check('MNGT395',['MNGT361'],expected=UNKNOWN)
    def test_simple_track_rules(self):
        for code in ['COSC412','COSC436','COSC484']:
            self.check(code,['COSC336']);self.check(code,expected=NOT_MET)
        for code in ['CIS426','CIS436','CIS440','CIS445']:
            self.check(code,['ITEC411']);self.check(code,['CIS379']);self.check(code,expected=NOT_MET)
        self.check('CIS425',['CIS379','MATH231']);self.check('CIS425',['CIS379','MATH330'],expected=NOT_MET)
        self.check('CIS455',['CIS435']);self.check('CIS212',['COSC111','COSC175']);self.check('POSC375',['POSC103']);self.check('ITEC433',['ITEC250','CIS377'])
    def test_no_label_and_missing_course(self):
        for code in ['ACCT201','ART102','DFST101','ECON201','HLTH207','POSC103','POSC207']:
            self.check(code,expected=UNKNOWN)
            self.assertEqual(self.engine.evaluate(code)['rule_status'],'NO_EXPLICIT_LABEL_FOUND')
        self.assertEqual(self.engine.evaluate('OCTH211')['rule_status'],'COURSE_NOT_FOUND')
    def test_enrollment_notes_preserved(self):
        for code,phrase in [('CIS212','COBOL'),('ECON201','ECON 203'),('CIS397','6 repeat'),('CIS328','special-topic'),('EBTM419','MNGT 419'),('MNGT395','MNGT 421')]:
            self.assertIn(phrase,' '.join(self.engine.evaluate(code)['notes']))
