"""Extraction pipeline for scanned documents.

Qwen writes out each page, Mistral OCR checks that no text is lost, Clairic reads every number,
date and amount again from the image, and plain code compares and checks. A value is accepted
only when the readings agree and the checks pass; anything else is flagged, never guessed.
"""

__version__ = "0.1.0"
