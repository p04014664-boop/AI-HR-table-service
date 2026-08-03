import unittest
from unittest.mock import patch

import fitz

import resume


class ResumePhoneTest(unittest.TestCase):
    def test_normalizes_hyphenated_phone_from_model(self):
        fields = resume._normalize_fields({"手机号": "151-8472-5433"})
        self.assertEqual(fields["手机号"], "15184725433")

    def test_normalizes_country_code_and_spaces(self):
        fields = resume._normalize_fields({"手机号": "+86 151 8472 5433"})
        self.assertEqual(fields["手机号"], "15184725433")

    def test_falls_back_to_pdf_text_when_model_misses_phone(self):
        fields = resume._normalize_fields({"手机号": ""}, "联系方式：151-8472-5433 邮箱：m_jade@163.com")
        self.assertEqual(fields["手机号"], "15184725433")

    def test_rejects_dates_and_invalid_numbers(self):
        fields = resume._normalize_fields({"手机号": ""}, "日期：2026-08-03 编号：123-4567-8901")
        self.assertEqual(fields["手机号"], "")

    @patch("resume.doubao.ask", return_value='{"姓名":"马玉卿","手机号":""}')
    def test_extract_fields_falls_back_to_pdf_text(self, _ask):
        doc = fitz.open()
        page = doc.new_page()
        text = "Contact: 151-8472-5433  Email: m_jade@163.com\n" + "\n".join(
            f"Resume content line {index}: experience and project details" for index in range(12)
        )
        page.insert_textbox(fitz.Rect(72, 72, 520, 760), text, fontsize=10)
        pdf = doc.tobytes()
        doc.close()

        fields, method = resume.extract_fields(pdf, "resume.pdf")

        self.assertEqual(method, "pdf-text")
        self.assertEqual(fields["手机号"], "15184725433")


if __name__ == "__main__":
    unittest.main()
