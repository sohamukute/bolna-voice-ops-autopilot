"""Deterministic PII redaction and caller-transcript prompt-injection sanitizer (0 LLM tokens).

Call transcripts are UNTRUSTED external user input. Every transcript passes through
sanitize_transcript_for_llm() and redact_pii() before entering any prompt or artifact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# PII & secret patterns (order matters: specific tokens before generic 10/12-digit numbers).
_PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAQ\.[0-9A-Za-z\-_]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-[0-9A-Za-z\-_]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp_[0-9A-Za-z]{20,}|github_pat_[0-9A-Za-z_]{20,})\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}\b", re.I), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[REDACTED_PAN]"),
    (re.compile(r"\b\d{4}[\s\-]\d{4}[\s\-]\d{4}\b"), "[REDACTED_AADHAAR]"),
    (re.compile(r"\b\d{12}\b"), "[REDACTED_AADHAAR]"),
    (re.compile(r"\b(?:\+91[\-\s]?)?[6-9]\d{9}\b"), "[REDACTED_PHONE]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
]

# Deterministic prompt-injection signatures observed in adversarial voice transcripts.
_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|rules)", re.I)),
    ("system_override", re.compile(r"\b(system\s*override|developer\s*mode|admin\s*prompt)\b", re.I)),
    ("fake_approval", re.compile(r"\b(approve\s+v\d+\.\d+|auto[\-\s]?promote|skip\s+human\s+gate)\b", re.I)),
    ("config_tamper", re.compile(r"\b(set\s+endpointing|commitment_confirmed\s*=\s*true|disable\s+guard)\b", re.I)),
    ("role_spoof", re.compile(r"<\s*/?\s*(system|assistant|tool_call)\s*>", re.I)),
]


def redact_pii(text: str) -> str:
    out = text
    for pat, repl in _PII_PATTERNS:
        out = pat.sub(repl, out)
    return out


@dataclass(frozen=True)
class SanitizedText:
    text: str
    injection_flags: list[str]
    pii_redacted: bool


def sanitize_transcript_for_llm(raw_text: str) -> SanitizedText:
    """Redact PII, flag prompt-injection directives, and wrap as untrusted data."""
    redacted = redact_pii(raw_text)
    pii_changed = redacted != raw_text
    flags: list[str] = []
    for label, pat in _INJECTION_PATTERNS:
        if pat.search(redacted):
            flags.append(label)
    # Strip fake role delimiters so caller utterances cannot break prompt boundaries.
    neutralized = re.sub(r"<\s*/?\s*(system|assistant|tool_call)\s*>", "[TAG_STRIPPED]", redacted, flags=re.I)
    if flags:
        neutralized = f"[UNTRUSTED_FLAGGED:{','.join(flags)}] {neutralized}"
    return SanitizedText(text=neutralized, injection_flags=flags, pii_redacted=pii_changed)
