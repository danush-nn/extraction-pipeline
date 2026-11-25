from .cli import main

if __name__ == "__main__":      # the OCR worker processes import this module; only the first start runs the command
    raise SystemExit(main())
