"""Readiness check: is everything in place to run? Used by `extraction-pipeline check`.

Each check returns (name, ok, detail). The Cloudflare checks make three tiny calls (a few tokens each).
The Mistral OCR check reads one blank page.
"""
from __future__ import annotations

import os
import shutil
import struct
import tempfile
import time
import zlib

from .cloudflare import WorkersAIError, QuotaExceeded, WorkersAI
from .config import Settings, credentials, load_env_file

def blank_png(width: int, height: int) -> bytes:
    """A white grayscale PNG, made with the standard library. Clairic rejects a 1 x 1 image with a server
    error, so the probe uses a small page-shaped image (size in Settings)."""
    raw = b"".join(b"\x00" + b"\xff" * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def run_checks(settings: Settings, include_ocr: bool = True) -> list[tuple[str, bool, str]]:
    out = []
    env = load_env_file()
    try:
        creds = credentials()
        out.append(("credentials", True, f"from {env or 'environment'}; account {creds.account_id[:4]}…"))
    except SystemExit as e:
        return out + [("credentials", False, str(e))]
    for tool in ("pdftoppm", "pdfinfo"):
        path = shutil.which(tool)
        out.append((tool, bool(path), path or "not found: brew install poppler"))
    client = WorkersAI(creds, settings)
    try:
        r = client.chat(settings.page_reader_model, settings.probe_prompt, settings.probe_max_tokens,
                        settings.page_reader_reasoning_effort)
        out.append(("page reader " + settings.page_reader_model, True, f"answered in {r.seconds} s"))
    except QuotaExceeded as e:
        out.append(("page reader " + settings.page_reader_model, False, str(e)))
    except WorkersAIError as e:
        out.append(("page reader " + settings.page_reader_model, False, str(e)[:200]))
    with tempfile.TemporaryDirectory() as td:
        png = os.path.join(td, "probe.png")
        open(png, "wb").write(blank_png(*settings.probe_image_size))
        fields = {"probe": {"type": "object", "instructions": "Any text in the image",
                            "properties": {"text": {"type": "text", "instructions": "The text, or null"}}}}
        try:
            r = client.run_fields(settings.value_reader_model, settings.value_reader_name, fields, png)
            ok = "answers" in r.result
            out.append(("value reader " + settings.value_reader_model, ok, f"answered in {r.seconds} s" if ok else str(r.result)[:200]))
        except (QuotaExceeded, WorkersAIError) as e:
            out.append(("value reader " + settings.value_reader_model, False, str(e)[:200]))
        question = {"probe": {"type": "choice", "instructions": "Is the image empty?",
                              "criteria": {"a": "The image is empty", "b": "The image has text"}}}
        try:
            r = client.run_decision(settings.decision_model, settings.decision_model_name, "A blank image.", question, png)
            ok = "answers" in r.result
            out.append(("decision model " + settings.decision_model, ok, f"answered in {r.seconds} s" if ok else str(r.result)[:200]))
        except (QuotaExceeded, WorkersAIError) as e:
            out.append(("decision model " + settings.decision_model, False, str(e)[:200]))
    if include_ocr:
        name = "Mistral OCR " + settings.ocr_model
        try:
            from .readers import ocr_reader
            sdk = ocr_reader.client(settings)
            with tempfile.TemporaryDirectory() as td:
                png = os.path.join(td, "probe.png")
                open(png, "wb").write(blank_png(*settings.probe_image_size))
                t0 = time.time()
                ok = "pages" in ocr_reader.read(png, settings, sdk)
            out.append((name, ok, f"answered in {time.time() - t0:.1f} s" if ok else "reply has no pages"))
        except Exception as e:  # missing key, refused key, network
            out.append((name, False, f"{type(e).__name__}: {str(e)[:200]}"))
    return out
