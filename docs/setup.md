# Setup

## Services and accounts

| # | Service | What for | Needed for | Cost |
|---|---|---|---|---|
| 1 | Cloudflare account | Everything below | now | – |
| 2 | **Workers Paid plan** | Removes the free daily limit of 10,000 Neurons. Containers need it too. | now: the free plan covers about 10 pages a day | $5 a month minimum. It still includes 10,000 free Neurons a day; above that, $0.011 for each 1,000 Neurons. |
| 3 | **Workers AI** API token (template "Workers AI") | Qwen and Clairic | now | about $0.01 a page (see below) |
| 4 | Cloudflare Containers | Runs the pipeline image (Python, Poppler, PaddleOCR) on Cloudflare | later, to run without this Mac | see below |
| 5 | Cloudflare R2 | Stores input PDFs and results | later, with Containers | Free each month: 10 GB-month of storage, 1 million Class A and 10 million Class B operations. Then $0.015 for each GB-month. No charge for egress. |
| 6 | A small Cloudflare Worker | Receives a PDF and starts a job in the container | later, with Containers | 10 million requests a month included in Workers Paid |
| 7 | `wrangler` login or a deploy token | Deploys the Worker and the container | later | – |

### Cost of one page (measured)

| | Neurons | US dollars |
|---|---|---|
| Qwen writes out the page | about 800 (median of 17 pages, 411 to 1,035) | about $0.008 |
| Clairic re-reads the values | about 150 to 200 (estimate) | about $0.001 to $0.002 |
| **Total** | **about 1,000** | **about $0.01** |

Workers AI bills in Neurons: $0.011 for each 1,000 Neurons above 10,000 a day (Workers AI pricing page, updated 18 November 2026). The model catalog lists the same prices in tokens on 25 November 2026: Qwen3.8-27B $0.45 for each 1 million input tokens and $3.20 for each 1 million output tokens; Clairic $0.10 for each 1 million input tokens, increasing to $0.24 on 1 December 2026.

| Pages a month | Workers AI | Subscription | Total |
|---|---|---|---|
| 300 (10 a day) | $0 (inside the free 10,000 Neurons a day) | $5 | about $5 |
| 1,000 | about $8 | $5 | about $13 |
| 10,000 | about $107 | $5 | about $112 |

Containers and R2 are not in these totals; R2 stays inside its free tier for these volumes, and container CPU time for PaddleOCR is not measured yet.

### Cloudflare Containers (Cloudflare documentation, limits and pricing pages updated 12 and 13 November 2026)

- Instance types: up to `standard-4` (4 vCPU, 12 GiB memory, 20 GB disk). The documentation says that the limits are defaults and can be increased. GPUs are not mentioned.
- Price on Workers Paid: $0.000020 for each vCPU-second, $0.0000025 for each GiB-second, $0.00000007 for each GB-second of disk. Included each month: 375 vCPU-minutes, 25 GiB-hours of memory, 200 GB-hours of disk.
- Containers are not available on the free plan.
- PaddleOCR memory, measured on a MacBook (M3 Pro, 18 GB): the small PP-OCRv5 models that the pipeline uses peak at 2.2 to 3.3 GB and take 10 to 22 seconds a page. The large server models peaked at 10.3 GB and took about 100 seconds a page, so they are not used. A `standard-2` container (6 GiB) or larger is enough.

### Checked against Cloudflare's documentation (25 November 2026)

| Documentation says | This setup |
|---|---|
| REST calls need a token with "Workers AI - Read" and "Workers AI - Edit" (the "Workers AI" token template) | Token made from that template; `/user/tokens/verify` returns **active** |
| OpenAI-compatible endpoint: `.../accounts/{account_id}/ai/v1/chat/completions` | Qwen is called with the official OpenAI Python SDK, `base_url = .../accounts/{account_id}/ai/v1` (`api_root` + `openai_path` in `config.py`) |
| Model run endpoint: `.../accounts/{account_id}/ai/run/{model}` | Clairic is called with the official Cloudflare Python SDK on that path (`run_path`). The SDK's typed `ai.run()` percent-encodes the slashes in the model ID (version 5.10.0) and Cloudflare answers "No route for that URI", so the SDK's low-level `client.post()` is used. |
| Text Generation rate limit: 300 requests a minute; 20 a minute for models that require Workers Paid | 6 pages in parallel make about 6 to 10 calls a minute |
| Clairic images: PNG, JPEG or WebP, up to 4 images, 4 MiB each, 8 MiB combined, request body up to 16 MiB; up to 65,273 input tokens; preview model, provided "as is" | One PNG for each request; pages over 4 MiB are sent again at 200 dpi (`value_reader_max_image_bytes`) |
| Qwen3.8-27B: context 262,144 tokens; vision; reasoning effort `low`, `medium` or `xhigh` (default); zero data retention | Effort `medium` (`page_reader_reasoning_effort`). Measured on 5 verified pages: xhigh 283 of 284 numbers, dates and amounts, 87 s median and 373 s slowest; medium 282 of 284, 44 s and 70 s; low 280 of 284, 51 s and 72 s. |

Host and credentials come only from `config.py` (`api_root`) and the Workers AI token. The Cloudflare SDK would otherwise read `CLOUDFLARE_BASE_URL` from the environment, and prefer `CLOUDFLARE_EMAIL` / `CLOUDFLARE_API_KEY` / `CLOUDFLARE_API_USER_SERVICE_KEY` over the token; the client ignores them. The SDKs make up to 3 attempts for each call (`retries = 2`). Offline tests in `tests/test_cloudflare_client.py` check the URLs, the token header, the reasoning-effort field, the quota stop, and replies that cannot be used.

**The current API token expires on 25 December 2026.** Before then, create a new token from the "Workers AI" template (My Profile → API Tokens) and put it in `.env`.

## Local install (macOS)

Requirements: Python 3.11 or later, Poppler (`pdftoppm`, `pdfinfo`).

```sh
brew install poppler python@3.11
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e .              # core: the openai and cloudflare SDKs
pip install -e '.[ocr]'       # adds PaddleOCR for the coverage check: about 1 GB installed; about 30 MB of models download on first use
```

Credentials: copy `.env.example` to `.env` and fill it in (`chmod 600 .env`). The command reads `.env` by itself from the current folder or the repository root; real environment variables win. `.env` is ignored by git. Never commit it.

Check that everything is ready (credentials, Poppler, both Cloudflare models, PaddleOCR):

```sh
extraction-pipeline check
```

It prints one line for each item and `READY` at the end. It makes two tiny Cloudflare calls.

## Run

```sh
extraction-pipeline run FILE.pdf --out runs/FILE --pages 1-20
extraction-pipeline run FILE.pdf --out runs/FILE --resume  # read the pages that are not done yet
extraction-pipeline score runs/FILE --truth VERIFIED_PAGES_DIR
```

Options: `--no-coverage` skips PaddleOCR, `--no-values` skips Clairic, `--workers N` sets the number of pages read in parallel (default 6).

Every model name, prompt, endpoint, limit and threshold is in `src/extraction_pipeline/config.py` (`Settings` and `PRICES`). No other module holds such a value: each receives the `Settings` object. A unit test fails if a model name or endpoint appears as a value anywhere else.

## Verification checklist

1. `python -m unittest discover -s tests`: all tests pass.
2. Run two pages, for example a table page and a text page. `summary.json` shows `"pages_by_status": {"read": 2, ...}` and `stages.coverage` is `run`.
3. Open `pages/NNNN.md` beside the scan and check a few values by eye.
4. Open `flagged.jsonl`. Each flagged value has a location and both readings.
5. `summary.json` `cost_usd_estimate` is about $0.01 for each page.

## Operations

- A run writes each page as soon as it is done. After a stop (quota, network), run the same command with `--resume`.
- The command exits with code 1 if a page failed. `summary.json` `failed_pages` gives the reason for each.
- `runs/`, `out/`, `data/` and `*.pdf` are ignored by git. Client documents and their text must never be committed.
