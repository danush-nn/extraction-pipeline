"""Unit tests for every stage that does not need the network. Run: python -m unittest discover -s tests"""
import os
import sys
import re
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
        # every value is asked, the serial numbers that name the rows too
        self.assertEqual([q.expected for q in qs], ["1", "61200", "45", "2", "43350", "3", "15"])
        q = qs[1]
        self.assertIn('the words "Unit A"', q.instructions)
        self.assertIn('headed "Quantity (cum/hr)"', q.instructions)
        self.assertEqual([i[2] for i in illegible], ["[illegible]5"])

    def test_no_question_or_field_shows_a_value(self):
        blocks = [TABLE, {"type": "text", "text": "Fax: 080 25084155, Phone: 080 25084178. PAN AAACU2425Q"},
                  {"type": "table", "rows": [["S.No", "Amount", "BSR code"], ["5", "1960309.00", "0510308"]]}]
        groups, _ = questions.make_questions(blocks, S)
        for g in groups:
            shown = re.sub(r"data row \d+ of \d+", "", g.instructions + " ".join(q.instructions for q in g.questions))
            self.assertNotRegex(shown, r"\d", g.name)     # no digit of the page: only a row position

    def test_row_without_words_is_found_by_position(self):
        groups, _ = questions.make_questions([{"type": "table", "rows": [["S.No", "Amount"], ["5", "1960309.00"], ["6", "100.00"]]}], S)
        q = [q for g in groups for q in g.questions if q.expected == "1960309.00"][0]
        self.assertIn("data row 1 of 2", q.instructions)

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
        self.assertEqual([len(g.questions) for g in groups], [10, 3, 10, 3, 10, 3])     # "Row 1" is asked too
        self.assertIn('the words "Row #"', groups[0].instructions)
        self.assertIn("(row 2 with these words)", groups[2].instructions)


class Compare(unittest.TestCase):
    def test_same_value_other_form(self):
        self.assertEqual(compare.compare("₹ 123.00 crores", "₹123.00 Crores"), "accepted")

    def test_digit_differs(self):
        self.assertEqual(compare.compare("58650", "59650"), "different")

    def test_currency_sign_is_taken_from_the_page_reader(self):
        self.assertEqual(compare.compare("₹ 123.00 crores", "123.00 crores"), "accepted")

    def test_same_digits_in_another_format_is_the_same_value(self):
        self.assertEqual(compare.compare("8 03 35 200.00", "8.0335.200.00"), "accepted")
        self.assertEqual(compare.compare("15 days", "15 months"), "different")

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
        miss = coverage.compare_with_page_text(lines, "Estimated cost of work", Settings(ocr_min_confidence=0.85)).missing
        self.assertEqual([w for w, _ in miss], ["performance", "guarantee"])     # the whole line is missing
        regions = coverage.regions(miss, 10, (1000, 1000), 12)
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0][0], (0, 20, 110, 40))

    def test_misspelt_ocr_word_is_not_missing_but_a_number_must_match(self):
        lines = [OcrLine("Performance Guarantee faclity", 0.97, (0, 0, 100, 20)), OcrLine("562", 0.97, (0, 30, 40, 50))]
        miss = coverage.compare_with_page_text(lines, "Performance Guarantee facility 395", Settings(ocr_min_confidence=0.85)).missing
        self.assertEqual([w for w, _ in miss], ["562"])

    def test_one_odd_word_in_a_line_is_ocr_noise(self):
        lines = [OcrLine("the contractor shall wrfing the work", 0.97, (0, 0, 100, 20))]
        self.assertEqual(coverage.compare_with_page_text(lines, "the contractor shall begin the work", Settings(ocr_min_confidence=0.85)).missing, [])

    def test_dropped_not_is_found_even_alone(self):
        lines = [OcrLine("the contractor shall not begin the work", 0.97, (0, 0, 100, 20))]
        miss = coverage.compare_with_page_text(lines, "the contractor shall begin the work. See the notice.", Settings(ocr_min_confidence=0.85)).missing
        self.assertEqual([w for w, _ in miss], ["not"])

    def test_mixed_word_counts_by_its_number(self):
        lines = [OcrLine("75mn", 0.97, (0, 0, 10, 10)), OcrLine("76mn", 0.97, (0, 20, 10, 30))]
        miss = coverage.compare_with_page_text(lines, "size from 75mm to 300mm", Settings(ocr_min_confidence=0.85)).missing
        self.assertEqual([w for w, _ in miss], ["76"])

    def test_each_occurrence_of_a_number_is_counted(self):
        lines = [OcrLine("137", 0.97, (0, 0, 10, 10)), OcrLine("137", 0.97, (0, 20, 10, 30)), OcrLine("137", 0.97, (0, 40, 10, 50))]
        miss = coverage.compare_with_page_text(lines, "velocity 137 and 137", S).missing
        self.assertEqual([(w, l.box[1]) for w, l in miss], [("137", 40)])     # the page text has it two times, the OCR three

    def test_a_number_counts_from_a_lower_confidence_than_a_word(self):
        lines = [OcrLine("total 58650 payable hereunder", 0.85, (0, 0, 100, 20))]
        self.assertEqual([w for w, _ in coverage.compare_with_page_text(lines, "nothing here", S).missing], ["58650"])

    def test_number_with_other_separators_is_present(self):
        lines = [OcrLine("Order Value Ra. 29.663437/- (Rupees Twenty Nine", 0.97, (0, 0, 100, 20))]
        self.assertEqual(coverage.compare_with_page_text(lines, "Order Value Rs. 29,66,34,37/- (Rupees Twenty Nine", S).missing, [])

    def test_no_hard_coded_model_names_outside_config(self):
        """Model names and endpoints may appear as string values only in config.py."""
        import re
        value = re.compile(r"""["'](@cf/|mistral-ocr-|https://api\.cloudflare\.com|https://api\.mistral\.ai)""")
        src = os.path.join(os.path.dirname(__file__), "..", "src", "extraction_pipeline")
        for root, _, files in os.walk(src):
            for f in files:
                if f.endswith(".py") and f != "config.py":
                    with open(os.path.join(root, f)) as fh:
                        self.assertIsNone(value.search(fh.read()), f"model name or endpoint hard-coded in {f}")


class MistralOcr(unittest.TestCase):
    REPLY = {"pages": [{"markdown": "", "dimensions": {"dpi": 200, "width": 1000, "height": 2000}, "blocks": [
        {"type": "title", "content": "# GENERAL **CONDITIONS**", "top_left_x": 100, "top_left_y": 50, "bottom_right_x": 900, "bottom_right_y": 90},
        {"type": "table", "content": "| Item | Rate |\n| --- | --- |\n| Cement | 4,500.00 |", "top_left_x": 100, "top_left_y": 200,
         "bottom_right_x": 900, "bottom_right_y": 400},
        {"type": "text", "content": "See ![img-0.jpeg](img-0.jpeg) <a@b.in></a@b.in>", "top_left_x": 0, "top_left_y": 500,
         "bottom_right_x": 500, "bottom_right_y": 520}]}]}

    def test_reply_becomes_lines_with_the_block_box_on_the_page_image(self):
        from extraction_pipeline.readers import ocr_reader
        got = [(l.text, l.score, l.box) for l in ocr_reader.lines(self.REPLY, (1500, 3000))]     # the page image is 1.5 times larger
        self.assertEqual(got, [("GENERAL CONDITIONS", None, (150, 75, 1350, 135)),
                               ("Item Rate", None, (150, 300, 1350, 600)), ("Cement 4,500.00", None, (150, 300, 1350, 600)),
                               ("See <a@b.in>", None, (0, 750, 750, 780))])

    def test_a_reply_without_blocks_gives_its_text_with_the_whole_page(self):
        from extraction_pipeline.readers import ocr_reader
        reply = {"pages": [{"markdown": "Page No: 1431", "dimensions": {"width": 100, "height": 200}}]}
        self.assertEqual([(l.text, l.box) for l in ocr_reader.lines(reply, (100, 200))], [("Page No: 1431", (0, 0, 100, 200))])

    def test_lines_without_confidence_are_all_checked(self):
        lines = [OcrLine("total 58650 payable", None, (0, 0, 100, 20))]
        self.assertEqual([w for w, _ in coverage.compare_with_page_text(lines, "nothing", S).missing], ["58650", "total", "payable"])
        self.assertEqual(coverage.checked_words(lines, S), 3)

    def test_missing_key_means_coverage_does_not_run(self):
        from unittest import mock
        from extraction_pipeline.readers import ocr_reader
        with mock.patch.dict(os.environ, {"MISTRAL_API_KEY": ""}), mock.patch.object(ocr_reader, "load_env_file"):
            with self.assertRaises(coverage.CoverageUnavailable):
                ocr_reader.api_key()

    def test_the_sdk_is_called_with_the_settings(self):
        import tempfile
        from unittest import mock
        from extraction_pipeline.readers import ocr_reader
        sdk = mock.Mock()
        sdk.ocr.process.return_value.model_dump.return_value = {"pages": []}
        with tempfile.NamedTemporaryFile(suffix=".png") as png:
            self.assertEqual(ocr_reader.read(png.name, S, sdk), {"pages": []})
        kw = sdk.ocr.process.call_args.kwargs
        self.assertEqual((kw["model"], kw["confidence_scores_granularity"], kw["include_image_base64"], kw["document"]["type"]),
                         (S.ocr_model, S.ocr_confidence, False, "image_url"))
        self.assertTrue(kw["document"]["image_url"].startswith("data:image/png;base64,"))

    def test_the_client_retries_and_times_out_as_set(self):
        from unittest import mock
        from extraction_pipeline.readers import ocr_reader
        with mock.patch.dict(os.environ, {"MISTRAL_API_KEY": "key"}), mock.patch.object(ocr_reader, "Mistral") as sdk:
            ocr_reader.client(S)
        kw = sdk.call_args.kwargs
        retry = kw["retry_config"]
        self.assertEqual((kw["api_key"], kw["timeout_ms"], retry.retry_connection_errors, retry.status_codes_override,
                          retry.backoff.initial_interval, retry.backoff.max_elapsed_time),
                         ("key", S.ocr_timeout_s * 1000, True, list(S.ocr_retry_codes), S.ocr_retry_first_s * 1000,
                          S.ocr_retry_for_s * 1000))

    def test_a_block_confidence_becomes_the_line_score(self):
        from extraction_pipeline.readers import ocr_reader
        reply = {"pages": [{"dimensions": {"width": 100, "height": 100}, "blocks": [
            {"content": "Rate 4,500.00", "top_left_x": 0, "top_left_y": 0, "bottom_right_x": 50, "bottom_right_y": 10,
             "confidence_scores": {"average_content_confidence_score": 0.42, "minimum_content_confidence_score": 0.1}}]}]}
        line = ocr_reader.lines(reply, (100, 100))[0]
        self.assertEqual(line.score, 0.42)
        self.assertEqual(coverage.compare_with_page_text([line], "nothing", S).missing, [])     # under the limits: not compared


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
            self.assertEqual((total["numbers_found"], total["truth_numbers"], total["critical_found"]), (1, 2, 1))

    def test_numbers_are_compared_by_digits_and_stamps_are_counted_apart(self):
        import json
        import tempfile
        from extraction_pipeline.score import score
        with tempfile.TemporaryDirectory() as td:
            out, truth = os.path.join(td, "out"), os.path.join(td, "truth")
            os.makedirs(os.path.join(out, "pages")), os.makedirs(truth)
            blocks = [{"type": "mark", "text": "Page No: 1025"}, {"type": "text", "text": "Assets 8.0335.200.00"}]
            json.dump({"page": 1, "status": "read", "blocks": blocks}, open(os.path.join(out, "pages", "0001.json"), "w"))
            json.dump({"blocks": [{"type": "text", "text": "Assets 8 03 35 200.00"}]}, open(os.path.join(truth, "0001.json"), "w"))
            with open(os.path.join(out, "values.jsonl"), "w") as fh:
                for value, where in (("1025", 'text block 0: "Page No: 1025"'), ("8.0335.200.00", 'text block 1: "Assets"')):
                    fh.write(json.dumps({"page": 1, "page_reader": value, "status": "accepted", "where": where}) + "\n")
            total = score(out, truth)
            self.assertEqual((total["numbers_found"], total["truth_numbers"]), (1, 1))
            self.assertEqual((total["accepted_not_in_truth"], total["accepted_marks_not_in_truth"]), (0, 1))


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
            name = png.rsplit("part", 1)[-1][:-len(".png")]
            depth = name.count(".") + 1
            reply = mock.Mock(usage={}, seconds=0, finish_reason="length" if depth < 2 else "stop")
            return ([{"type": "text", "text": name}] if depth == 2 else None), reply
        ctx = pipeline.Context("doc.pdf", "out", "work", S, None)
        r = PageResult(1, "read")
        with mock.patch.object(pipeline.render, "crop_png", side_effect=lambda png, box, out: out), \
                mock.patch.object(pipeline.page_reader, "read", side_effect=read):
            blocks = pipeline._split(ctx, 1, "page.png", (0, 0, 100, 400), "", 1, r)
        self.assertEqual([b["part"] for b in blocks], ["1.1", "1.2", "2.1", "2.2"])     # halves, then quarters

    def test_ocr_output_and_comparison_are_kept(self):
        import concurrent.futures
        from unittest import mock
        from extraction_pipeline import pipeline
        from extraction_pipeline.models import PageResult
        from extraction_pipeline.output import coverage_totals
        lines = concurrent.futures.Future()
        lines.set_result([OcrLine("Estimated cost of work", 0.98, (0, 0, 100, 20)), OcrLine("562", 0.97, (0, 30, 40, 50))])
        ctx = pipeline.Context("doc.pdf", "out", "work", S, None)
        r = PageResult(1, "read", blocks=[{"type": "text", "text": "Estimated cost of work 395"}])
        reread = ([{"type": "text", "text": "562"}], mock.Mock(usage={}, seconds=0, finish_reason="stop"))
        with mock.patch.object(pipeline.render, "image_size", return_value=(1000, 1000)), \
                mock.patch.object(pipeline.render, "crop_png", return_value="crop.png"), \
                mock.patch.object(pipeline.page_reader, "read", return_value=reread):
            pipeline._coverage(ctx, 1, 300, "page.png", lines, r)
        c = r.coverage
        self.assertEqual((c["words_checked"], c["missing_before_reread"], c["recovered"], c["still_missing"]),
                         (4, ["562"], ["562"], []))      # "of" is under ocr_min_word_length
        self.assertEqual(len(c["lines"]), 2)
        self.assertEqual(coverage_totals([r])["found_in_page_text"], 3)
        self.assertEqual(r.blocks[-1]["type"], "recovered")

    def test_ocr_failure_keeps_the_page_text(self):
        import concurrent.futures
        from extraction_pipeline import pipeline
        from extraction_pipeline.models import PageResult
        lines = concurrent.futures.Future()
        lines.set_exception(MemoryError("out of memory"))
        r = PageResult(1, "read", blocks=[{"type": "text", "text": "kept"}])
        pipeline._coverage(pipeline.Context("doc.pdf", "out", "work", S, None), 1, 300, "page.png", lines, r)
        self.assertEqual(([f.kind for f in r.findings], r.blocks[0]["text"]), (["coverage_check_failed"], "kept"))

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
            with mock.patch.object(pipeline.render, "image_size", return_value=(2480, 3508)):
                pipeline._values(ctx, 1, png.name, r)
        self.assertEqual(r.status, "read")
        self.assertEqual([v.status for v in r.values], ["no_answer"])
        self.assertEqual([f.kind for f in r.findings], ["value_check_failed"])


class Decide(unittest.TestCase):
    """The decision step with a fake decision model that is sure of one reading."""

    def setUp(self):
        from unittest import mock
        from extraction_pipeline import decide
        self.decide, self.mock = decide, mock
        self.patches = [mock.patch.object(decide.render, "image_size", return_value=(2000, 3000)),
                        mock.patch.object(decide.render, "crop_png", side_effect=lambda png, box, out: out),
                        mock.patch.object(decide.render, "scale_png", side_effect=lambda png, scale, out: out)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def client(self, sure_of, probability=0.9):
        from extraction_pipeline.cloudflare import Reply

        class Client:
            calls = 0

            def run_decision(self, model, name, state, questions, image):
                Client.calls += 1
                criteria = questions["reading"]["criteria"]
                probs = {k: (probability if text.endswith(" " + sure_of) else 0.02) for k, text in criteria.items()}
                return Reply(result={"answers": {"reading": {"probabilities": probs}}}, usage={"input_tokens": 100})
        return Client()

    def page(self, status, page_reader, value_reader, where='table 1, row "Fax number", column "2"'):
        from extraction_pipeline.models import PageResult, ValueResult
        return PageResult(1, "read", values=[ValueResult(1, "b1.r1.c1", "cell", where, page_reader, value_reader, status)])

    def run_page(self, r, lines, client, differing=()):
        from extraction_pipeline.coverage import Comparison
        self.decide.decide_page(client, S, 1, "page.png", "work", lines, Comparison([], list(differing)), r)
        return r.values[0]

    def test_replace_digits_keeps_the_separators(self):
        self.assertEqual(self.decide.replace_digits("01-11-2015", "01112015", "06112015"), "06-11-2015")
        self.assertEqual(self.decide.replace_digits("Fax: 080 26084155", "26084155", "25084155"), "Fax: 080 25084155")

    def test_no_answer_and_ocr_agrees_is_decided_by_rule(self):
        client = self.client("unused")
        v = self.run_page(self.page("no_answer", "58650", None), [OcrLine("Fax number 58650", 0.95, (0, 0, 100, 20))], client)
        self.assertEqual((v.status, v.value, client.calls), ("decided", "58650", 0))

    def test_model_decides_a_difference(self):
        lines = [OcrLine("Fax number", 0.95, (0, 0, 100, 20)), OcrLine("59650", 0.95, (120, 0, 200, 20))]
        v = self.run_page(self.page("different", "50650", "59650"), lines, self.client("59650"))
        self.assertEqual((v.status, v.value, v.decision["chosen"]), ("decided", "59650", "59650"))

    def test_low_probability_is_not_a_decision(self):
        lines = [OcrLine("Fax number 59650", 0.95, (0, 0, 100, 20))]
        v = self.run_page(self.page("different", "50650", "59650"), lines, self.client("59650", probability=0.6))
        self.assertEqual((v.status, v.value, v.decision["chosen"]), ("different", "50650", None))

    def test_readers_agree_but_ocr_reads_other_digits(self):
        line = OcrLine("Date 06-11-2015", 0.95, (0, 0, 100, 20))
        r = self.page("accepted", "01-11-2015", "01-11-2015")
        v = self.run_page(r, [line], self.client("06-11-2015"), differing=[("06112015", "01112015", line)])
        self.assertEqual((v.status, v.value), ("decided", "06-11-2015"))
        r = self.page("accepted", "01-11-2015", "01-11-2015")
        v = self.run_page(r, [line], self.client("01-11-2015"), differing=[("06112015", "01112015", line)])
        self.assertEqual((v.status, v.value), ("accepted", "01-11-2015"))        # the model confirms the readers

    def test_value_not_found_on_the_page_stays_flagged(self):
        v = self.run_page(self.page("different", "50650", "59650"), [OcrLine("other text 111", 0.95, (0, 0, 100, 20))], self.client("59650"))
        self.assertEqual(v.status, "different")
        self.assertIn("did not find the value on the page", v.decision["method"])

    def test_ocr_reading_is_found_inside_a_joined_number(self):
        line = OcrLine("(Fax: 080 26084155)", 0.95, (0, 0, 100, 20))            # the OCR joins "080 26084155" into one run
        r = self.page("accepted", "25084155", "25084155", where='text block 1: "Fax: 080 25084155"')
        v = self.run_page(r, [line], self.client("26084155"))
        self.assertEqual((v.ocr, v.status, v.value), ("26084155", "decided", "26084155"))

    def test_crop_is_not_taken_from_another_cell(self):
        # the value reader gave the number of another row; the page reader's number is not seen by the OCR
        lines = [OcrLine("Trade payables", 0.95, (0, 0, 100, 20)), OcrLine("77777", 0.95, (300, 0, 380, 20)),
                 OcrLine("Fax number", 0.95, (0, 100, 100, 120))]
        v = self.run_page(self.page("different", "50650", "77777"), lines, self.client("77777"))
        self.assertEqual((v.status, v.value), ("different", "50650"))             # no decision from the other row

    def repeated(self, client, box=(0, 0, 100, 20)):
        from extraction_pipeline.models import PageResult, ValueResult
        pages = [PageResult(p, "read", values=[ValueResult(p, "v", "text", "w", "Fax: 080 25084155", "x", "accepted")]) for p in (1, 2, 3)]
        pages.append(PageResult(4, "read", values=[ValueResult(4, "v", "text", "w", "Fax: 080 26084155", "x", "accepted",
                                                               box=list(box) if box else None)]))
        checked = self.decide.repeated_values(client, S, pages, {4: "page4.png"}, "work")
        return checked, pages[3].values[0]

    def test_repeated_value_is_changed_only_when_the_model_reads_the_common_value(self):
        checked, v = self.repeated(self.client("Fax: 080 25084155"))
        self.assertEqual((checked, v.status, v.value), (1, "decided", "Fax: 080 25084155"))

    def test_repeated_value_stays_when_the_model_confirms_it(self):
        checked, v = self.repeated(self.client("Fax: 080 26084155"))
        self.assertEqual((checked, v.status, v.value), (1, "accepted", "Fax: 080 26084155"))

    def test_repeated_value_is_flagged_when_nothing_decides(self):
        _, v = self.repeated(self.client("Fax: 080 26084155", probability=0.5))
        self.assertEqual(v.status, "different")
        _, v = self.repeated(self.client("unused"), box=None)
        self.assertEqual((v.status, v.value), ("different", "Fax: 080 26084155"))      # no crop: flagged, never rewritten


class Cli(unittest.TestCase):
    def test_default_output_folder_comes_from_the_file_name(self):
        from extraction_pipeline.cli import default_out
        out = default_out("/x/ISRO AITF - Contract (Combined).pdf", S)
        self.assertTrue(out.endswith(os.path.join("runs", "ISRO-AITF-Contract-Combined")), out)

    def test_report_names_failures_and_the_output(self):
        from extraction_pipeline.cli import report
        summary = {"pages": 3, "pages_by_status": {"read": 2, "blank": 0, "failed": 1}, "values": 10,
                   "values_by_status": {"accepted": 8, "different": 2}, "values_accepted": 8, "values_decided": 0, "values_flagged": 2,
                   "findings": 1, "findings_by_kind": {"text_not_in_output": 1}, "cost_usd_estimate": 0.03,
                   "stages": {"coverage": "run"}, "coverage": {"pages_checked": 2, "pages_ocr_failed": 0,
                   "words_checked": 120, "found_in_page_text": 118, "recovered": 1, "still_missing": 1}}
        text = report(summary, "runs/x")
        self.assertIn("2 read, 0 blank, 1 failed", text)
        self.assertIn("8 accepted, 0 decided, 2 flagged (different 2)", text)
        self.assertIn("run the same command again", text)
        self.assertIn("120 words checked on 2 pages: 118 in the page text, 1 recovered, 1 still missing", text)

    def test_pages(self):
        self.assertEqual(parse_pages("1-3,7,2"), [1, 2, 3, 7])
        self.assertIsNone(parse_pages(None))


if __name__ == "__main__":
    unittest.main()
