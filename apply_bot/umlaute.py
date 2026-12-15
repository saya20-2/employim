"""ASCII / display conversions for German umlauts."""
from __future__ import annotations

_MAP = {
    "\u00e4": "ae", "\u00f6": "oe", "\u00fc": "ue", "\u00df": "ss",
    "\u00c4": "Ae", "\u00d6": "Oe", "\u00dc": "Ue",
}


def to_ascii(text: str) -> str:
    for de, en in _MAP.items():
        text = text.replace(de, en)
    return text


def to_display(text: str) -> str:
    """Convert ae/oe/ue digraphs back to umlauts where safe (best effort)."""
    for en, de in (("Ae", "\u00c4"), ("Oe", "\u00d6"), ("Ue", "\u00dc"),
                   ("ae", "\u00e4"), ("oe", "\u00f6"), ("ue", "\u00fc"), ("ss", "\u00df")):
        text = text.replace(en, de)
    return text


def fold(text: str) -> str:
    """Lowercase + strip umlauts/punctuation for fuzzy comparisons."""
    text = to_ascii(text).lower()
    out = []
    for ch in text:
        if ch.isalnum():
            out.append(ch)
        elif ch in " -_.&/":
            out.append(" ")
    return " ".join(" ".join(out).split())
