"""Unit tests for every stage that does not need the network. Run: python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from extraction_pipeline import checks, compare, coverage, pagecheck, questions  # noqa: E402
from extraction_pipeline.cli import parse_pages  # noqa: E402
from extraction_pipeline.coverage import OcrLine  # noqa: E402
from extraction_pipeline.readers.page_reader import parse_blocks  # noqa: E402
from extraction_pipeline.readers.value_reader import build_fields  # noqa: E402
from extraction_pipeline.tokens import critical_tokens  # noqa: E402

TABLE = {"type": "table", "rows": [
    ["S. No", "Item", "Quantity (cum/hr)", "Motor (HP)"],
    ["1", "Unit A", "61200", "45"],
    ["2", "Unit B", "43350", "[illegible]5"],
    ["3", "Unit C", "", "15"],
]}


class Tokens(unittest.TestCase):
    def test_amount_tokens(self):
        self.assertEqual(critical_tokens("₹ 133.00 Lakhs"), [("cur", "INR"), ("num", "133"), ("scale", "lakh")])

    def test_formatting_does_not_matter(self):
        self.assertEqual(critical_tokens("Rs. 13,64,59,033/-"), critical_tokens("Rs 136459033"))


class ParseBlocks(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse_blocks('{"blocks": [{"type": "text", "text": "a"}]}'), [{"type": "text", "text": "a"}])

    def test_missing_final_brace_is_closed(self):
        self.assertEqual(parse_blocks('{"blocks": [{"type": "text", "text": "a"}]'), [{"type": "text", "text": "a"}])

    def test_code_fence(self):
        self.assertEqual(parse_blocks('```json\n{"blocks": []}\n```'), [])

    def test_not_json(self):
        self.assertIsNone(parse_blocks("I cannot read this page"))


class Questions(unittest.TestCase):
    def test_table_questions_name_row_and_header_and_hide_the_value(self):
        groups, illegible = questions.make_questions([TABLE])
        qs = [q for g in groups for q in g.questions]
        self.assertEqual([q.expected for q in qs], ["61200", "45", "43350", "15"])
        q = qs[0]
        self.assertIn('starts with "1 | Unit A"', q.instructions)
        self.assertIn('headed "Quantity (cum/hr)"', q.instructions)
        self.assertNotIn("61200", q.instructions)
        self.assertEqual([i[2] for i in illegible], ["[illegible]5"])

    def test_text_question_masks_the_value(self):
        groups, _ = questions.make_questions([{"type": "text", "text": "Maintenance Period (ITT clause 1.3) of Twelve months"}])
        q = groups[0].questions[0]
        self.assertEqual(q.expected, "1.3")
        self.assertIn("clause ___)", q.instructions)
        self.assertNotIn("1.3", q.instructions)

    def test_lone_number_uses_the_text_before_it(self):
        blocks = [{"type": "text", "text": "Copy to: GM / Finance"}, {"type": "mark", "text": "1110"}]
        groups, _ = questions.make_questions(blocks)
        q = [q for g in groups for q in g.questions if q.expected == "1110"][0]
        self.assertIn('after the text "Copy to: GM / Finance"', q.instructions)
        self.assertNotIn("1110", q.instructions)

    def test_fields_are_objects_only(self):
        groups, _ = questions.make_questions([TABLE])
        f = build_fields(groups)
        for spec in f.values():
            self.assertEqual(spec["type"], "object")
            self.assertTrue(all(p["type"] == "text" for p in spec["properties"].values()))

    def test_groups_are_split(self):
        rows = [["Name", "Value"]] + [[f"Row {i}", str(1000 + i)] for i in range(45)]
        groups, _ = questions.make_questions([{"type": "table", "rows": rows}], max_per_field=20)
        self.assertEqual([len(g.questions) for g in groups], [20, 20, 5])


class Compare(unittest.TestCase):
    def test_same_value_other_form(self):
        self.assertEqual(compare.compare("₹ 123.00 crores", "₹123.00 Crores"), "accepted")

    def test_digit_differs(self):
        self.assertEqual(compare.compare("58650", "59650"), "different")

    def test_currency_sign_missing_is_flagged(self):
        self.assertEqual(compare.compare("₹ 123.00 crores", "123.00 crores"), "different")

    def test_no_answer(self):
        self.assertEqual(compare.compare("45", None), "no_answer")


class Checks(unittest.TestCase):
    def test_indian_words(self):
        self.assertEqual(checks.words_to_amount("Thirteen Crore Sixty Four lakh Fifty Nine thousand and Thirty three only"), 136459033)
        self.assertEqual(checks.words_to_amount("One hundred and five"), 105)
        self.assertEqual(checks.words_to_amount("Twelve and fifty paise"), 12.5)
        self.assertIsNone(checks.words_to_amount("Thirteen bananas"))

    def test_amount_match_and_mismatch(self):
        ok = "equivalent to Rs. 13,64,59,033/- (Rupees Thirteen Crore Sixty Four lakh Fifty Nine thousand and Thirty three only)"
        bad = "equivalent to Rs. 13,64,59,038/- (Rupees Thirteen Crore Sixty Four lakh Fifty Nine thousand and Thirty three only)"
        self.assertEqual(checks.run_checks(1, ok)[0], [])
        findings, digits = checks.run_checks(1, bad)
        self.assertEqual([f.kind for f in findings], ["amount_words_mismatch"])
        self.assertEqual(digits, {"136459038"})

    def test_pan_tan(self):
        self.assertEqual(checks.code_format_checks(1, "PAN: ABCDE1234F TAN: ABCD12345E"), [])
        kinds = [f.kind for f in checks.code_format_checks(1, "PAN: ABCD11234F TAN: ABCDE2345E")]
        self.assertEqual(kinds, ["pan_format", "tan_format"])

    def test_dates(self):
        self.assertEqual(checks.date_checks(1, "on 21.8.2017 and 29/02/2016"), [])
        self.assertEqual([f.span for f in checks.date_checks(1, "on 31.02.2017")], ["31.02.2017"])
        self.assertEqual(checks.date_checks(1, "clause 25.13.10"), [])     # two-digit year with dots: not a date


class PageCheck(unittest.TestCase):
    def test_label(self):
        self.assertEqual(pagecheck.page_label([{"type": "mark", "text": "Page No: 1025"}], r"Page\s*No\.?\s*[:.]?\s*(\d{1,5})"), 1025)

    def test_gap(self):
        f = pagecheck.gaps({10: 1030, 11: 1031, 12: 1034, 14: 1036})
        self.assertEqual([x.kind for x in f], ["pages_not_in_pdf"])
        self.assertIn("2 printed page(s)", f[0].detail)


class Coverage(unittest.TestCase):
    def test_missing_words(self):
        lines = [OcrLine("Estimated cost of work", 0.98, (0, 0, 100, 20)),
                 OcrLine("Performance Guarantee", 0.97, (0, 30, 100, 50)),
                 OcrLine("smudge", 0.40, (0, 60, 100, 80))]
        miss = coverage.missing_words(lines, "Estimated cost of work", 3, 0.85)
        self.assertEqual([w for w, _ in miss], ["performance", "guarantee"])
        regions = coverage.regions(miss, 10, (1000, 1000))
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0][0], (0, 20, 110, 40))

    def test_misspelt_ocr_word_is_not_missing_but_a_number_must_match(self):
        lines = [OcrLine("Performance Guarantee faclity", 0.97, (0, 0, 100, 20)), OcrLine("562", 0.97, (0, 30, 40, 50))]
        miss = coverage.missing_words(lines, "Performance Guarantee facility 395", 3, 0.85, 0.8)
        self.assertEqual([w for w, _ in miss], ["562"])

    def test_dropped_not_is_found(self):
        lines = [OcrLine("shall not be accepted", 0.97, (0, 0, 100, 20))]
        miss = coverage.missing_words(lines, "shall be accepted. See the notice.", 3, 0.85, 0.8)
        self.assertEqual([w for w, _ in miss], ["not"])

    def test_unrotate(self):
        # page 2480 x 3507; a box near the top edge of the upright image read at 270 degrees
        self.assertEqual(coverage.unrotate((3291, 1118, 3355, 1436), 270, (2480, 3507)), (1118, 152, 1436, 216))
        self.assertEqual(coverage.unrotate((10, 20, 30, 40), None, (100, 200)), (10, 20, 30, 40))


class Cli(unittest.TestCase):
    def test_pages(self):
        self.assertEqual(parse_pages("1-3,7,2"), [1, 2, 3, 7])
        self.assertIsNone(parse_pages(None))


if __name__ == "__main__":
    unittest.main()
