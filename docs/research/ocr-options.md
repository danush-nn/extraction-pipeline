# OCR and page-reader options (25 November 2026)

## 1. Result

1. PaddleOCR with the small models, as the pipeline runs it now, is the weakest part of the pipeline. It reads 57.8% of the verified numbers on the 68 test pages. The page reader (Qwen) reads 93.0%.
2. The page reader is not the best available reader. On an independent test of degraded scans, Qwen3.8-27B is 13th of 17 for exact values.
3. The best reader on both independent and vendor tests is Claude Opus 5.5. The best dedicated OCR service on the independent test is Mistral OCR.
4. No service gives all three things that the checker needs: an independent reading, the position of each word, and a confidence for each word.
   - LlamaParse (OCRia-1.5) gives word positions. It gives no confidence.
   - Mistral OCR 4.1 gives a confidence for each word (blog) but only paragraph positions.
5. No published test uses pages like ours: scans at 150 dpi, stamps, faded digits. A test on the 68 pages against the verified text decides.

## 2. What the checker must do

The pipeline needs a second reader that checks the page reader:

| Need | Why |
|---|---|
| Reads each number without seeing the page reader's value | Agreement is proof only when the two readings are independent |
| Reads at least as well as the page reader | A weak checker cannot find the page reader's errors, and cannot find lost text |
| Gives the position of each number | The reviewer needs a picture of the exact place |
| Gives a confidence for each word | Uncertain digits go to review even when the readers agree |
| Fast and cheap at 910 pages | The run must stay at minutes, not hours |

## 3. Our measurements on the 68 test pages

Scan quality: the PDF holds JPEG images at 150 dpi. A digit is about 15 pixels high. Rendering at 300 or 600 dpi does not add detail.

| Reader | Verified numbers of 4 or more digits read | Verified words read | Time for each page |
|---|---|---|---|
| Qwen3.8-27B (page reader) | 741 of 797 (93.0%) | not measured this way | 79 s |
| PaddleOCR PP-OCRv5 mobile (checker now) | 461 of 797 (57.8%) | 56.6% | 10-22 s |
| PaddleOCR-VL-1.6, original page 469 only | 25 of 28 (Qwen: 27, PaddleOCR mobile: 17) | 77.4% | 186 s and 8.8 GB of memory on the M3 Pro laptop |

Other facts from the run isro-68-t2:

1. 3,361 of 5,957 PaddleOCR lines (56%) have a confidence below 0.90.
2. On the TDS certificate headers, PaddleOCR read "TANDT050" and "PAAAAC" with confidence 0.57 and 0.79.
3. The decision step could not find 184 values on the page with PaddleOCR.
4. The test of PaddleOCR-VL-1.6 on 7 more pages was stopped: the laptop ran at full load with little free memory. A local model of this kind is not usable on this laptop.
5. PaddleOCR-VL-1.6 wrote the Kannada letterhead as Telugu and "660 027" for "560 027" on page 469. It is a language model and it can write text that is not on the page.

## 4. Published evidence

### Independent test: OpenRouter, "Best OCR Model for Scanned Documents, Measured" (October-November 2026)

8 pages with known text, made to look scanned (rotation, blur, noise, JPEG). 88 key values (totals, dates, card digits, serial numbers with 0/O, 1/I, 5/S, 8/B), 3 runs each: 264 checks. OpenRouter sells access to all the models, so it does not favour one vendor. The set is small and synthetic.

| Model | Key values correct | Character error rate | $ for 1,000 pages |
|---|---|---|---|
| Claude Opus 5.5 | 262 of 264 | 0.02% | 16.42 |
| Mistral OCR (version not stated) | 258 of 264 | 0.14% | 2.02 |
| Claude Sonnet 5.5 | 256 of 264 | 1.34% | 7.68 |
| Gemini 3.8 Flash | 254 of 264 | 0.15% | 7.50 |
| Claude Haiku 5.5 | 253 of 264 | 1.19% | 0.46 |
| DeepSeek V4.1 Flash | 248 of 264 | 0.20% | 0.20 |
| Qwen3.8-27B (our page reader) | 246 of 264 | 0.92% | 1.54 |
| Tesseract 5.5 | 46 of 88 | 26.06% | 0 |

Findings of that test that apply to us:

1. 13 of 15 models got at least one look-alike serial number wrong in at least one run.
2. Some models wrote digits that were not on the page (a card number 9026 written as 9027).
3. An instruction to write "[?]" for unclear text did not help: 4 of 7 models did not use it.

### Vendor test: LlamaIndex ParseBench-2 (12 November 2026)

LlamaIndex makes LlamaParse and the benchmark. The test scores text, formatting, tables, charts, layout and forms.

| Configuration | Overall |
|---|---|
| LlamaParse Agentic Plus | 89.8 |
| LlamaParse Agentic | 86.0 |
| Claude Opus 5.5 (direct) | 85.7 |
| LlamaParse Cost Effective | 84.6 |
| Gemini 4 argon (direct) | 84.2 |
| Reducto (agentic) | 83.9 |
| GPT-5.6 terra (direct) | 77.1 |
| Mistral OCR 4.1 (annotation) | 72.5 |
| Azure Document Intelligence | 66.1 |

The two tests do not agree about Mistral OCR: 2nd of 17 on exact values (OpenRouter), 10th on ParseBench-2. ParseBench-2 gives much weight to tables, charts and formatting.

### Vendor claims: Mistral OCR 4 (June 2026)

OlmOCRBench 85.20 and OmniDocBench 93.07, by Mistral. Mistral calls these benchmarks "directional".

### Paddle

PaddleOCR-VL-1.5 scores 94.5 on OmniDocBench v1.5 (paper by the Paddle team). The model is 0.9B and needs an Nvidia GPU for speed. On this Mac it takes 186 s for each page.

### Unlimited OCR (Baidu, June 2026)

Open model, about 3B, built on DeepSeek OCR, made to read long multi-page documents in one pass. Needs an Nvidia GPU (CUDA, vLLM or SGLang). No independent results found.

## 5. Services compared

| | LlamaParse (OCRia-1.5) | Mistral OCR 4.1 | Claude Opus 5.5 | PaddleOCR-VL-1.6 | PaddleOCR mobile (now) |
|---|---|---|---|---|---|
| Kind | Dedicated document model, 4B (Agentic) or 2B (Cost Effective) | Dedicated OCR service | General model | Dedicated document model, 0.9B | Classic OCR |
| Word positions | Yes, words, lines and table cells (separate file `grounded_items`) | No: paragraph blocks | No | No: layout blocks | Yes: lines |
| Confidence for each word | No | Yes for each word (blog); the 4.1 model card says block level | No | No | Yes |
| Independent test, exact values | Not tested | 2nd of 17 | 1st of 17 | Not tested | Not tested |
| Our 68 pages | Not tested (needs a key) | Not tested (needs a key) | Not tested (needs a key) | 1 page: 25 of 28 numbers | 57.8% of numbers |
| $ for 1,000 pages | 12.50 (Agentic), 3.75 (Cost Effective), 31.25 (Agentic Plus), with the Pro credit price | 4 (2 in batch) | 16.42 | Free; needs a GPU | Free |
| Where it runs | LlamaCloud (Global or EU) | Mistral (EU or global); self-hosted for enterprise | Anthropic API | Our machine | Our machine |
| Data | Uploaded files deleted after 48 hours | Not stated in the pages read | Not checked | Stays local | Stays local |

## 6. Recommendation

1. Replace PaddleOCR mobile as the checker. At 57.8% it cannot do the job.
2. Run one test on the 68 pages before a choice. Readers: LlamaParse Agentic, Mistral OCR 4.1, Claude Opus 5.5, and Qwen and PaddleOCR as they are now. Measure on each page against the verified text:
   - verified numbers read exactly, and numbers with a wrong digit;
   - verified words read;
   - text written that is not on the page;
   - time for each page and cost.

   The cost of the test is about $2.20 for the three services.
3. Pass mark for a checker: 90% or more of the verified numbers read exactly, a position for each number (or a way to get it), and less than 10 s for each page.
4. Choose the two readers with the highest exact-number result and different makers, so their errors are independent. Use the third as the reviewer for disputes.

## 7. Open questions

1. Mistral OCR 4.1: does the API give word positions, or only paragraph positions? The API reference page was not available (HTTP 404).
2. Mistral OCR 4.1: is the confidence given for each word or for each block? The blog and the model card do not agree.
3. Data: may client contract pages go to LlamaIndex, Mistral or Anthropic? This is a decision for Nyayanidhi.
4. LlamaParse: which tiers give word positions? The docs confirm character positions only for Agentic Plus.

## 8. Sources

- OpenRouter, Best OCR Model for Scanned Documents, Measured: https://openrouter.ai/blog/insights/best-ocr-model/
- LlamaIndex, OCRia-1.5: https://www.llamaindex.ai/blog/introducing-ocria-1-5
- LlamaIndex, ParseBench-2: https://www.llamaindex.ai/blog/introducing-parsebench-v2
- LlamaParse tiers: https://developers.llamaindex.ai/llamaparse/parse/guides/tiers/
- LlamaParse pricing: https://developers.llamaindex.ai/llamaparse/general/pricing/
- LlamaParse word and line positions: https://developers.llamaindex.ai/llamaparse/parse/examples/parse_granular_bboxes/
- LlamaParse data retention: https://developers.llamaindex.ai/llamaparse/general/data_retention/
- Mistral OCR 4: https://mistral.ai/news/ocr-4
- Mistral OCR 4.1 model card: https://docs.mistral.ai/models/ocr-4-1
- Mistral pricing: https://docs.mistral.ai/inference/pricing
- PaddleOCR-VL-1.5 paper: https://arxiv.org/pdf/2601.21957
- Unlimited OCR model card: https://huggingface.co/baidu/Unlimited-OCR
- Our measurements: `runs/isro-68-t2` (PaddleOCR and Qwen), PaddleOCR-VL-1.6 run on this Mac, 25 November 2026.
