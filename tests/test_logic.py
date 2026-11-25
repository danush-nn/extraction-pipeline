"""Unit tests for every stage that does not need the network. Run: python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from extraction_pipeline import checks, compare, coverage, pagecheck, questions  # noqa: E402
from extraction_pipeline.cli import parse_pages  # noqa: E402
from extraction_pipeline.config import Settings  # noqa: E402
from extraction_pipeline.coverage import OcrLine  # noqa: E402
from extraction_pipeline.readers.page_reader import parse_blocks  # noqa: E402
from extraction_pipeline.readers.value_reader import build_fields  # noqa: E402
from extraction_pipeline.tokens import critical_tokens  # noqa: E402

S = Settings()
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
        groups, illegible = questions.make_questions([TABLE], S)
        qs = [q for g in groups for q in g.questions]
        self.assertEqual([q.expected for q in qs], ["61200", "45", "43350", "15"])
        q = qs[0]
        self.assertIn('starts with "1 | Unit A"', q.instructions)
        self.assertIn('headed "Quantity (cum/hr)"', q.instructions)
        self.assertNotIn("61200", q.instructions)
        self.assertEqual([i[2] for i in illegible], ["[illegible]5"])

    def test_text_question_masks_the_value(self):
        groups, _ = questions.make_questions([{"type": "text", "text": "Maintenance Period (ITT clause 1.3) of Twelve months"}], S)
        q = groups[0].questions[0]
        self.assertEqual(q.expected, "1.3")
        self.assertIn("clause ___)", q.instructions)
        self.assertNotIn("1.3", q.instructions)

    def test_lone_number_uses_the_text_before_it(self):
        blocks = [{"type": "text", "text": "Copy to: GM / Finance"}, {"type": "mark", "text": "1110"}]
        groups, _ = questions.make_questions(blocks, S)
        q = [q for g in groups for q in g.questions if q.expected == "1110"][0]
        self.assertIn('after the text "Copy to: GM / Finance"', q.instructions)
        self.assertNotIn("1110", q.instructions)

    def test_fields_are_objects_only(self):
        groups, _ = questions.make_questions([TABLE], S)
        f = build_fields(groups)
        for spec in f.values():
            self.assertEqual(spec["type"], "object")
            self.assertTrue(all(p["type"] == "text" for p in spec["properties"].values()))

    def test_one_field_for_each_table_row_split_at_the_limit(self):
        rows = [["Name"] + [f"Column {chr(65 + j)}" for j in range(12)]] + [[f"Row {i}"] + [str(100 * i + j) for j in range(12)] for i in range(1, 4)]
        groups, _ = questions.make_questions([{"type": "table", "rows": rows}], Settings(max_questions_per_field=10))
        self.assertEqual([len(g.questions) for g in groups], [10, 2, 10, 2, 10, 2])
        self.assertIn('row that starts with "Row 1"', groups[0].instructions)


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
        self.assertEqual(checks.run_checks(1, ok, S)[0], [])
        findings, digits = checks.run_checks(1, bad, S)
        self.assertEqual([f.kind for f in findings], ["amount_words_mismatch"])
        self.assertEqual(digits, {"136459038"})

    def test_pan_tan(self):
        self.assertEqual(checks.code_format_checks(1, "PAN: ABCDE1234F TAN: ABCD12345E"), [])
        kinds = [f.kind for f in checks.code_format_checks(1, "PAN: ABCD11234F TAN: ABCDE2345E")]
        self.assertEqual(kinds, ["pan_format", "tan_format"])

    def test_dates(self):
        self.assertEqual(checks.date_checks(1, "on 21.8.2017 and 29/02/2016", 50), [])
        self.assertEqual([f.span for f in checks.date_checks(1, "on 31.02.2017", 50)], ["31.02.2017"])
        self.assertEqual(checks.date_checks(1, "clause 25.13.10", 50), [])     # two-digit year with dots: not a date


class PageCheck(unittest.TestCase):
    def test_label(self):
        self.assertEqual(pagecheck.page_label([{"type": "mark", "text": "Page No: 1025"}], S.page_label_pattern), 1025)

    def test_gap(self):
        f = pagecheck.gaps({10: 1030, 11: 1031, 12: 1034, 14: 1036})
        self.assertEqual([x.kind for x in f], ["pages_not_in_pdf"])
        self.assertIn("2 printed page(s)", f[0].detail)


class Coverage(unittest.TestCase):
    def test_missing_words(self):
        lines = [OcrLine("Estimated cost of work", 0.98, (0, 0, 100, 20)),
                 OcrLine("Performance Guarantee", 0.97, (0, 30, 100, 50)),
                 OcrLine("smudge", 0.40, (0, 60, 100, 80))]
        miss = coverage.missing_words(lines, "Estimated cost of work", Settings(ocr_min_confidence=0.85))
        self.assertEqual([w for w, _ in miss], ["performance", "guarantee"])     # the whole line is missing
        regions = coverage.regions(miss, 10, (1000, 1000))
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0][0], (0, 20, 110, 40))

    def test_misspelt_ocr_word_is_not_missing_but_a_number_must_match(self):
        lines = [OcrLine("Performance Guarantee faclity", 0.97, (0, 0, 100, 20)), OcrLine("562", 0.97, (0, 30, 40, 50))]
        miss = coverage.missing_words(lines, "Performance Guarantee facility 395", Settings(ocr_min_confidence=0.85))
        self.assertEqual([w for w, _ in miss], ["562"])

    def test_one_odd_word_in_a_line_is_ocr_noise(self):
        lines = [OcrLine("the contractor shall wrfing the work", 0.97, (0, 0, 100, 20))]
        self.assertEqual(coverage.missing_words(lines, "the contractor shall begin the work", Settings(ocr_min_confidence=0.85)), [])

    def test_dropped_not_is_found_even_alone(self):
        lines = [OcrLine("the contractor shall not begin the work", 0.97, (0, 0, 100, 20))]
        miss = coverage.missing_words(lines, "the contractor shall begin the work. See the notice.", Settings(ocr_min_confidence=0.85))
        self.assertEqual([w for w, _ in miss], ["not"])

    def test_mixed_word_counts_by_its_number(self):
        lines = [OcrLine("75mn", 0.97, (0, 0, 10, 10)), OcrLine("76mn", 0.97, (0, 20, 10, 30))]
        miss = coverage.missing_words(lines, "size from 75mm to 300mm", Settings(ocr_min_confidence=0.85))
        self.assertEqual([w for w, _ in miss], ["76mn"])

    def test_unrotate(self):
        # page 2480 x 3507; a box near the top edge of the upright image read at 270 degrees
        self.assertEqual(coverage.unrotate((3291, 1118, 3355, 1436), 270, (2480, 3507)), (1118, 152, 1436, 216))
        self.assertEqual(coverage.unrotate((10, 20, 30, 40), None, (100, 200)), (10, 20, 30, 40))

    def test_number_with_other_separators_is_present(self):
        lines = [OcrLine("Order Value Ra. 29.663437/- (Rupees Twenty Nine", 0.97, (0, 0, 100, 20))]
        self.assertEqual(coverage.missing_words(lines, "Order Value Rs. 29,66,34,37/- (Rupees Twenty Nine", S), [])

    def test_no_hard_coded_model_names_outside_config(self):
        """Model names and endpoints may appear as string values only in config.py."""
        import re
        value = re.compile(r"""["'](@cf/|PP-OCRv5_|PP-LCNet_|https://api\.cloudflare\.com)""")
        src = os.path.join(os.path.dirname(__file__), "..", "src", "extraction_pipeline")
        for root, _, files in os.walk(src):
            for f in files:
                if f.endswith(".py") and f != "config.py":
                    with open(os.path.join(root, f)) as fh:
                        self.assertIsNone(value.search(fh.read()), f"model name or endpoint hard-coded in {f}")


class Config(unittest.TestCase):
    def test_env_file_is_read_and_environment_wins(self):
        import tempfile
        from extraction_pipeline.config import load_env_file
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, ".env")
            with open(path, "w") as fh:
                fh.write("# comment\nEP_TEST_A=one\nEP_TEST_B='two'\n")
            os.environ["EP_TEST_B"] = "kept"
            try:
                self.assertEqual(load_env_file([path]), path)
                self.assertEqual(os.environ["EP_TEST_A"], "one")
                self.assertEqual(os.environ["EP_TEST_B"], "kept")
            finally:
                os.environ.pop("EP_TEST_A", None)
                os.environ.pop("EP_TEST_B", None)


class Score(unittest.TestCase):
    def test_accepted_value_not_in_verified_page_is_listed(self):
        import json
        import tempfile
        from extraction_pipeline.score import score
        with tempfile.TemporaryDirectory() as td:
            out, truth = os.path.join(td, "out"), os.path.join(td, "truth")
            os.makedirs(os.path.join(out, "pages")), os.makedirs(truth)
            page = {"page": 1, "status": "read", "blocks": [{"type": "text", "text": "Total 58650 and 45"}]}
            json.dump(page, open(os.path.join(out, "pages", "0001.json"), "w"))
            json.dump({"blocks": [{"type": "text", "text": "Total 58650 and 46"}]}, open(os.path.join(truth, "0001.json"), "w"))
            with open(os.path.join(out, "values.jsonl"), "w") as fh:
                for value, status in (("58650", "accepted"), ("45", "accepted"), ("7", "different")):
                    fh.write(json.dumps({"page": 1, "page_reader": value, "status": status, "where": "w"}) + "\n")
            total = score(out, truth)
            self.assertEqual((total["values_accepted"], total["accepted_not_in_truth"]), (2, 1))
            self.assertEqual(total["critical_found"], 1)


class PipelineFailures(unittest.TestCase):
    def test_dpi_for_max_side(self):
        from extraction_pipeline.render import dpi_for_max_side
        self.assertEqual(dpi_for_max_side((2480, 3508), 300, 3508), 300)     # A4: unchanged
        self.assertEqual(dpi_for_max_side((3508, 4963), 300, 3508), 212)     # A3: smaller copy

    def test_unreadable_file_gives_a_clear_error(self):
        import tempfile
        from extraction_pipeline.render import UnreadablePdf, page_count
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(b"this is not a pdf")
            f.flush()
            with self.assertRaises(UnreadablePdf):
                page_count(f.name)

    def test_second_run_in_the_same_folder_is_refused(self):
        import subprocess
        import tempfile
        from extraction_pipeline.pipeline import RunLocked, _lock
        with tempfile.TemporaryDirectory() as td:
            other = subprocess.Popen(["sleep", "5"])
            try:
                with open(os.path.join(td, ".run.lock"), "w") as fh:
                    fh.write(str(other.pid))
                with self.assertRaises(RunLocked):
                    _lock(td, ".run.lock")
            finally:
                other.kill()
                other.wait()
            self.assertTrue(os.path.exists(_lock(td, ".run.lock")))     # a lock of a finished run is taken over

    def test_unexpected_error_fails_only_that_page(self):
        import tempfile
        from unittest import mock
        from extraction_pipeline import pipeline
        with tempfile.TemporaryDirectory() as td:
            ctx = pipeline.Context("doc.pdf", td, td, S, None)
            with mock.patch.object(pipeline.render, "ink_share", side_effect=KeyError("boom")):
                r = pipeline.process_page(ctx, 7)
            self.assertEqual(r.status, "failed")
            self.assertIn("KeyError", r.notes[-1])
            self.assertTrue(os.path.exists(os.path.join(td, "pages", "0007.error.txt")))

    def test_a_part_that_cannot_be_read_is_split_again(self):
        from unittest import mock
        from extraction_pipeline import pipeline
        from extraction_pipeline.models import PageResult
        calls = []

        def read(client, settings, png, part=False):
            calls.append(png)
            name = png.rsplit("part", 1)[-1]
            depth = name.count(".") + 1
            reply = mock.Mock(usage={}, seconds=0, finish_reason="length" if depth < 2 else "stop")
            return ([{"type": "text", "text": name}] if depth == 2 else None), reply
        ctx = pipeline.Context("doc.pdf", "out", "work", S, None)
        r = PageResult(1, "read")
        with mock.patch.object(pipeline.render, "render_png", side_effect=lambda pdf, p, dpi, base, crop=None: base), \
                mock.patch.object(pipeline.page_reader, "read", side_effect=read):
            blocks = pipeline._split(ctx, 1, 300, (0, 0, 100, 400), "", 1, r)
        self.assertEqual([b["part"] for b in blocks], ["1.1", "1.2", "2.1", "2.2"])     # halves, then quarters

    def test_ocr_output_and_comparison_are_kept(self):
        from unittest import mock
        from extraction_pipeline import pipeline
        from extraction_pipeline.models import PageResult
        from extraction_pipeline.output import coverage_totals

        class Ocr:
            def lines(self, png, size):
                return [OcrLine("Estimated cost of work", 0.98, (0, 0, 100, 20)), OcrLine("562", 0.97, (0, 30, 40, 50))], None
        ctx = pipeline.Context("doc.pdf", "out", "work", S, None, Ocr())
        r = PageResult(1, "read", blocks=[{"type": "text", "text": "Estimated cost of work 395"}])
        reread = ([{"type": "text", "text": "562"}], mock.Mock(usage={}, seconds=0, finish_reason="stop"))
        with mock.patch.object(pipeline.render, "page_size_px", return_value=(1000, 1000)), \
                mock.patch.object(pipeline.render, "render_png", return_value="crop.png"), \
                mock.patch.object(pipeline.page_reader, "read", return_value=reread):
            pipeline._coverage(ctx, 1, 300, "page.png", r)
        c = r.coverage
        self.assertEqual((c["words_checked"], c["missing_before_reread"], c["recovered"], c["still_missing"]),
                         (4, ["562"], ["562"], []))      # "of" is under ocr_min_word_length
        self.assertEqual(len(c["lines"]), 2)
        self.assertEqual(coverage_totals([r])["found_in_page_text"], 3)
        self.assertEqual(r.blocks[-1]["type"], "recovered")


    def test_value_reader_failure_keeps_the_page_text(self):
        import tempfile
        from unittest import mock
        from extraction_pipeline import pipeline
        from extraction_pipeline.cloudflare import WorkersAIError
        from extraction_pipeline.models import PageResult

        class Client:
            def run_fields(self, *a, **k):
                raise WorkersAIError("UnprocessableEntityError HTTP 422: image dimensions are too large")
        with tempfile.NamedTemporaryFile(suffix=".png") as png:
            png.write(b"x")
            png.flush()
            ctx = pipeline.Context("doc.pdf", "out", "work", S, Client())
            r = PageResult(1, "read", blocks=[{"type": "text", "text": "Total amount 58650 only"}])
            with mock.patch.object(pipeline.render, "page_size_px", return_value=(2480, 3508)):
                pipeline._values(ctx, 1, 300, png.name, r)
        self.assertEqual(r.status, "read")
        self.assertEqual([v.status for v in r.values], ["no_answer"])
        self.assertEqual([f.kind for f in r.findings], ["value_check_failed"])


class Cli(unittest.TestCase):
    def test_default_output_folder_comes_from_the_file_name(self):
        from extraction_pipeline.cli import default_out
        out = default_out("/x/ISRO AITF - Contract (Combined).pdf", S)
        self.assertTrue(out.endswith(os.path.join("runs", "ISRO-AITF-Contract-Combined")), out)

    def test_report_names_failures_and_the_output(self):
        from extraction_pipeline.cli import report
        summary = {"pages": 3, "pages_by_status": {"read": 2, "blank": 0, "failed": 1}, "values": 10,
                   "values_by_status": {"accepted": 8, "different": 2}, "values_accepted": 8, "values_flagged": 2,
                   "findings": 1, "findings_by_kind": {"text_not_in_output": 1}, "cost_usd_estimate": 0.03,
                   "stages": {"coverage": "run"}, "coverage": {"pages_checked": 2, "pages_ocr_failed": 0,
                   "words_checked": 120, "found_in_page_text": 118, "recovered": 1, "still_missing": 1}}
        text = report(summary, "runs/x")
        self.assertIn("2 read, 0 blank, 1 failed", text)
        self.assertIn("8 accepted, 2 flagged (different 2)", text)
        self.assertIn("run the same command again", text)
        self.assertIn("120 words checked on 2 pages: 118 in the page text, 1 recovered, 1 still missing", text)

    def test_pages(self):
        self.assertEqual(parse_pages("1-3,7,2"), [1, 2, 3, 7])
        self.assertIsNone(parse_pages(None))


if __name__ == "__main__":
    unittest.main()
