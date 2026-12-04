#!/usr/bin/env python3
"""Constants and canonical hashing shared by the GEO contract and preflight code."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any


SOURCE_ORDER = [
    "SF", "RAW", "REN", "PSI", "GSC-SA", "GSC-UI", "GSC-GAI",
    "AH-BL", "AH-RD", "AH-BB", "SX-M", "SX-O", "SX-C", "SX-P",
    "SX-PC", "SX-S", "SX-SENT", "DJ",
]
POLICY_VERSION = "1.0.0"
POLICY_FINGERPRINT = "77da1451409845f6ba53d97f90071c92a4b26cc248f8d6b2bbc5634aaebe89ed"


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def canonical_sha256(value: Any, blank_field: str | None = None) -> str:
    """Hash the canonical JSON form, optionally with one top-level field blanked."""
    normalized = copy.deepcopy(value)
    if blank_field is not None:
        normalized[blank_field] = ""
    return hashlib.sha256(canonical_bytes(normalized)).hexdigest()
