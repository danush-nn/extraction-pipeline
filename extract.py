#!/usr/bin/env python3
"""Extract a PDF with one command:

    python3 extract.py FILE.pdf                     every page; continues an earlier run of the same file
    python3 extract.py FILE.pdf --pages 1-5         some pages (1-5, 5,9,12)
    python3 extract.py FILE.pdf --truth DIR         also score accuracy and data loss against verified pages
    python3 extract.py FILE.pdf --fresh             start again

Results go to runs/<file name>/. The project's virtual environment (.venv) is used automatically.
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(ROOT, ".venv")
VENV_PYTHON = os.path.join(VENV, "bin", "python")

sys.path.insert(0, os.path.join(ROOT, "src"))

if __name__ == "__main__":      # the OCR worker processes import this file; only the first start runs the command
    if os.path.realpath(sys.prefix) != os.path.realpath(VENV):
        if not os.path.exists(VENV_PYTHON):
            sys.exit("The .venv folder is missing: do the set-up in docs/usage.md, step 1.")
        os.execv(VENV_PYTHON, [VENV_PYTHON, os.path.abspath(__file__), *sys.argv[1:]])
    from extraction_pipeline.cli import main

    sys.exit(main(["extract", *sys.argv[1:]]))
