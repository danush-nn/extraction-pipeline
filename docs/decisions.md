# Decisions

All decisions were made on 25 November 2026 unless a date is given.

| # | Decision | Reason |
|---|---|---|
| 1 | The models run on Cloudflare Workers AI. | Cheap, accurate image input, one account and one token. |
| 2 | Qwen3.8-27B writes out each page. | Most accurate of the four Cloudflare image models tested: 91 of 91 checked values, and 99.2% of numbers, dates and amounts on 15 ISRO pages. It can write out a full page. |
| 3 | Clairic re-reads every number, date and amount from the image. | A second, different model family is necessary, because one model repeats its own errors. Clairic is fast, cheap, and accurate when a question names the row and the column header (39 of 40 on the hardest table). It cannot write out a page, so it checks values. |
| 4 | There is no fixed field list. Questions are made from Qwen's text. | Documents differ too much in layout and wording for one field list. |
| 5 | A value is accepted only when the readers agree and the code checks pass. Everything else is flagged, never guessed. | This makes the accepted values 100% correct. A person decides the rest. |
| 6 | Confidence scores are not used as a check. | Clairic's confidence did not separate right values from wrong values. |
| 7 | Mistral Small 3.1 is dropped as a second full-page reader. | It caught only 1 of Qwen's 5 gaps on 15 pages, and it made about 60 differences of its own. |
| 8 | PaddleOCR (PP-OCRv5) is the plain OCR for the coverage check. Tesseract is not used. Replaced by 18. | Danush's decision. PP-OCRv5 read all numbers and dates correctly in 39 table cells in the earlier test kit. |
| 9 | The self-hosted readers of the earlier test kit (MiniCPM-OCR, PaddleOCR-VL, GPU serving) are not used. Its check parts are kept. | Cloudflare models replace the GPU work. The kit's critical tokens, page-number check and gold-set method are kept. |
| 10 | Clairic questions are grouped into object fields of up to 20 properties. | Clairic bills about one image pass for each top-level field. On one page, 40 values cost 68,926 tokens as 40 text fields and 8,853 tokens as 4 object fields. |
| 11 | Pages are rendered at 300 dpi. | Clairic resizes every image to the same token count, but 300 dpi gave 39 of 40 against 38 of 40 at 150 dpi on the hardest table. |
| 12 | Client documents and extracted text are never committed. | Confidential court records. |
| 13 | The coverage check uses the small PP-OCRv5 models with page-orientation detection. | Replaced by 18.  Measured on the MacBook: 2.2 to 3.3 GB and 10 to 22 s a page, against 10.3 GB and about 100 s for the server models. Turned pages are read correctly. |
| 14 | The coverage check reports numbers exactly, words only when most of their line is missing, and meaning words ("not", "except", "shall") always. | On 11 pages, exact word matching gave 53 false alarms from OCR misspellings; these rules give 3 flags, each a real finding or a cut digit. |
| 15 | Every model name and fixed value lives in `config.py`. | One place to change the pipeline; a unit test guards it. |
| 16 | Cloudflare calls go through the official SDKs: OpenAI Python SDK for Qwen, Cloudflare Python SDK for Clairic. | Documented usage, built-in timeouts and retries with backoff; replaces a hand-written HTTP client. |
| 17 | Qwen runs at reasoning effort `medium`. | On 5 verified pages: 2 times faster on a typical page and 5 times faster on the slowest (no more Cloudflare timeouts), with one value fewer out of 284 than `xhigh`, which is within run-to-run noise. Clairic re-reads every value, so a missed value is flagged, not lost. |
| 18 | 30 November 2026: Mistral OCR (`mistral-ocr-4-1`) replaces PaddleOCR for the coverage check and the decision step. PaddleOCR is removed. The page is no longer turned by an angle model: the PDF's own rotation is applied, and a Clef orientation step is planned. | Danush's decision. PaddleOCR read 57.8% of the verified numbers on the 68 test pages (`research/ocr-options.md`). Mistral read all 770 pages of volume 9 with no failure. Mistral gives block boxes, not word boxes, and no confidence. |
