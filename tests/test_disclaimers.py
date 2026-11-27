import unittest
from src.disclaimers import ACADEMIC_DISCLAIMER, PUBLIC_CHAT_NOTICE, append_academic_disclaimer


class TestDisclaimers(unittest.TestCase):
    def test_academic_answer_preserved_with_disclaimer(self):
        text = 'CIS 334 requires COSC 237. Source: catalog page 600 (fictional test).'
        answer = append_academic_disclaimer(text, academic_response=True)
        self.assertTrue(answer.startswith(text))
        self.assertTrue(answer.endswith(ACADEMIC_DISCLAIMER))
        self.assertIn('assigned academic advisor', answer)

    def test_no_duplicate_on_repeat(self):
        answer = append_academic_disclaimer('Academic information.', academic_response=True)
        self.assertEqual(answer, append_academic_disclaimer(answer, academic_response=True))

    def test_crisis_and_privacy_messages_unchanged(self):
        for text in ('Call emergency services if in immediate danger.', 'Do not share private records.'):
            self.assertEqual(text, append_academic_disclaimer(text, academic_response=False))

    def test_empty_answer_not_replaced_by_disclaimer(self):
        self.assertEqual('', append_academic_disclaimer('  ', academic_response=True))

    def test_notice_warns_about_external_ai(self):
        self.assertIn('external AI service', PUBLIC_CHAT_NOTICE)
        self.assertIn('transcripts', PUBLIC_CHAT_NOTICE)
        self.assertIn('synthetic or instructor-approved data', PUBLIC_CHAT_NOTICE)
        self.assertIn('course-only histories', PUBLIC_CHAT_NOTICE)


if __name__ == '__main__':
    unittest.main()
