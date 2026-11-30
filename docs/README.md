# Documentation

| File | What it is for |
|---|---|
| [`usage.md`](usage.md) | **How to use the pipeline**, step by step: check, run, resume, read and check results, change settings |
| [`architecture.md`](architecture.md) | How the code is organised: one module for each stage, the data between them, the output files, failure handling |
| [`accuracy.md`](accuracy.md) | What "100% accurate" means here, the checks that give it, and how it is proved with a gold set |
| [`setup.md`](setup.md) | Accounts, services, install, run, verification checklist, costs |
| [`decisions.md`](decisions.md) | Each design decision, with its date and reason |
| [`testing-feedback/README.md`](testing-feedback/README.md) | The production acceptance plan: three release criteria, 24 acceptance scenarios (T01 to T24), build order, decisions to close |
| [`testing-feedback/spec-review-2026-11-30.md`](testing-feedback/spec-review-2026-11-30.md) | The README checked against that plan: verdict, nine gaps with failure traces and measurements, and which findings are still open |
| [`research/rca-isro-68.md`](research/rca-isro-68.md) | Root cause analysis of the 68-page test run: wrong values accepted, data lost, causes, proposed actions |
| [`research/rca-isro-68-t2.md`](research/rca-isro-68-t2.md) | Root cause analysis of run isro-68-t2: what the 44 differing values are, the test that proves the main cause, each incorrect value |
| [`research/ocr-options.md`](research/ocr-options.md) | OCR and page-reader options: our measurements on the 68 pages, independent and vendor tests, PaddleOCR, Mistral OCR, LlamaParse (OCRia-1.5), Claude, Unlimited OCR |
| [`research/model-evaluation.md`](research/model-evaluation.md) | Every model tested on Cloudflare, with results |
| [`research/test-kit-check.md`](research/test-kit-check.md) | Check of the earlier Ferrock extraction test kit, and what of it is kept |
| [`research/sarvam-and-document-ai.md`](research/sarvam-and-document-ai.md) | Earlier trials of Sarvam Extract and Google Document AI OCR |
| [`figures/target-map-light.svg`](figures/target-map-light.svg), [`figures/target-map-dark.svg`](figures/target-map-dark.svg) | The pipeline to build, shown in the repository README: one copy for light and one for dark themes, no background |

## Words used here

| Word | Meaning |
|---|---|
| Page reader | The model that writes out the whole page from the image: Qwen3.8-27B on Cloudflare |
| Value reader | The model that reads each number, date and amount again from the image: Clairic on Cloudflare |
| Critical token | A part of a text that carries legal weight: a number, date, year, clause reference, ₹ sign, unit, percentage, or a word such as "not" or "shall". Two readings agree when their critical tokens are equal. |
| Accepted | Both readers give the same critical tokens, and every code check passes |
| Flagged | Anything else. A flagged value is never guessed; a person decides it. |
| Coverage check | Mistral OCR reads the page too; a word or number that the page reader left out is read again, then flagged |
| Gold set | Pages typed by hand by two people, with differences settled by a third. It is the answer key for measuring the pipeline. |
| Neuron | Cloudflare's unit of Workers AI use. The free plan gives 10,000 a day. |
| Workers Paid | Cloudflare's paid plan ($5 a month plus use). It removes the daily limit. |

## Questions people ask

**Is any model 100% accurate on scanned pages?** No. The pipeline makes the *accepted* values 100% correct, because it accepts a value only when two different model families agree and the code checks pass. Everything else is flagged. See `accuracy.md`.

**Why two models and not only Clairic?** Clairic only answers questions that someone writes first. It cannot write out a page, and documents differ too much for one field list. Qwen writes out the page; its text gives the questions for Clairic.

**Why not ask Qwen twice?** A second run of the same model repeats the same error. In the tests, Clairic gave the same wrong digit on two runs. A check must come from a different model family.

**Is there an OCR in the pipeline?** Qwen writes the page text. Mistral OCR reads the same page independently: it finds text that Qwen left out, and gives the box of each block for the decision step.

**Do we need a paid Cloudflare plan?** Yes for real use. One page uses about 1,000 Neurons, so the free plan covers about 10 pages a day. See `setup.md`.

**Where do client documents go?** Page images go to Cloudflare Workers AI and to Mistral OCR. Nothing goes to any other provider. PDFs and results are never committed to this repository (see `.gitignore`).

## Open questions

| # | Question | Who decides | When |
|---|---|---|---|
| 1 | Turn on Workers Paid so that the 20-page test can run | Danush | before the test |
| 2 | Must the app show where on the page each value came from? Mistral gives the box of each block, not of each word. | Danush | before the review screen |
| 3 | Which Cloudflare model is the third vote (step 8)? | test | after the 20-page test |
| 4 | Settle "clause 1.3" (PDF page 470) and "13.1" (PDF page 535) on the scan: the verified transcription has "1,3" and "III.1." | person with the scan | with the gold set |
| 5 | Which 60 pages form the gold set, and who types them | Danush | before the proof run |
