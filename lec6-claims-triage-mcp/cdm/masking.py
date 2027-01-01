"""One-way masking of high-risk identifiers (SSN, TIN, bank account, routing number, card PAN).

Rules follow the threat model's SEC-11 list, in order:
  1. match on a normalised shadow copy (NFKC, zero-width/bidi/control removed, line breaks allowed
     inside digit runs, OCR confusables mapped only next to an identifier keyword), replace in the original;
  2. typed fields are replaced whatever their content (done by the data layer with ``field_placeholder``);
  3. keyword context;
  4. patterns without keyword, with checksums and deliberate over-masking of bare 9-digit runs;
  5. typed, numbered placeholders that carry no digits of the value;
  6. phones, dates, amounts and ZIP/ZIP+4 are left alone outside keyword context.

No placeholder-to-value map is persisted: a ``MaskContext`` lives for one response (SEC-13).

Implements: T-015, T-016, T-018, SEC-10, SEC-11, SEC-13, SEC-15 (text cleaning).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

CATEGORIES = ("SSN", "TIN", "BANK_ACCT", "ROUTING", "CARD")

_ZERO_WIDTH = set("\u200b\u200c\u200d\u2060\ufeff\u00ad")
_BIDI = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200e\u200f\u061c")
_KEEP_CONTROLS = set("\n\t")
_CONFUSABLES = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8", "Z": "2"})

# Identifier keywords (rule 3). Longest first so "social security" wins over shorter forms.
_KW_SSN = r"social\s+security(?:\s+(?:no|number|#))?|soc\.?\s*sec\.?|ssn"
_KW_TIN = r"taxpayer(?:\s+id)?|tax\s*id|fein|ein|itin|tin"
_KW_BANK = r"iban|account|acct|a/c|bank"
_KW_ROUTING = r"routing|aba|rtn"
_KEYWORDS = re.compile(
    rf"(?<![A-Za-z])(?:(?P<ssn>{_KW_SSN})|(?P<tin>{_KW_TIN})|(?P<routing>{_KW_ROUTING})|(?P<bank>{_KW_BANK}))(?![A-Za-z])",
    re.IGNORECASE,
)
_KW_WINDOW = 40
_SEP = r"(?:[ \t.\-]|\r?\n){0,3}"
_RUN_CONFUSABLE = re.compile(rf"[0-9OoIl|SBZ](?:{_SEP}[0-9OoIl|SBZ])*")
_GROUP = re.compile(r"[0-9OoIl|SBZ]+")

# Rule 4 patterns (on the shadow copy). "Not a digit before/after" keeps runs whole; a decimal point
# after the run means an amount, not an identifier.
_NB = r"(?<![0-9])"
_NA = r"(?![0-9]|\.[0-9])"
_LS = r"[ \t]*(?:\r?\n)?[ \t]*"  # whitespace or a line break inside a digit run (rule 1)
_CARD = re.compile(rf"{_NB}(?:[0-9][ \-]?){{12,18}}[0-9]{_NA}")
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}[0-9]{2}(?: ?[A-Z0-9]){11,30}(?![A-Za-z0-9])")
_SSEP = r"(?:[-.][ \t]*(?:\r?\n)?[ \t]*|[ \t]*\r?\n[ \t]*|[ \t]+)"  # at least one separator; bare runs are rule 4's TIN/ROUTING
_SSN = re.compile(rf"{_NB}[0-9]{{3}}{_SSEP}[0-9]{{2}}{_SSEP}[0-9]{{4}}{_NA}")
_EIN = re.compile(rf"{_NB}[0-9]{{2}}-{_LS}[0-9]{{7}}{_NA}")
_BARE9 = re.compile(rf"{_NB}[0-9]{{9}}{_NA}")

# Spans that rule 4 must leave alone (rule 6 and the exempt identifier formats, Q-S2).
_PROTECTED = [
    re.compile(r"CLM-[0-9]{4}-[0-9]{6}"),
    re.compile(r"POL-[A-Z]{2,5}-[0-9]{5}"),
    re.compile(r"DOC-[0-9]{8}"),
    re.compile(r"(?:run|dlq)_[A-Za-z0-9-]{6,64}"),
    re.compile(r"(?<![0-9])[0-9]{5}-[0-9]{4}(?![0-9])"),  # ZIP+4
    re.compile(r"(?<![0-9])[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9:.]+(?:Z|[+-][0-9:]+)?)?(?![0-9])"),  # ISO date/time
    re.compile(r"(?<![0-9])\(?[2-9][0-9]{2}\)?[-. ]?[0-9]{3}[-. ][0-9]{4}(?![0-9])"),  # NANP phone
]

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<![0-9])(?:\+?1[-. ]?)?\(?[2-9][0-9]{2}\)?[-. ]?[0-9]{3}[-. ]?[0-9]{4}(?![0-9])")


class MaskingError(Exception):
    """Masking could not complete; callers must withhold the text (fail closed, SEC-10)."""


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def aba_ok(digits: str) -> bool:
    if len(digits) != 9 or not digits.isdigit():
        return False
    d = [int(c) for c in digits]
    return (3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8])) % 10 == 0


def iban_ok(value: str) -> bool:
    v = value.replace(" ", "").upper()
    if not 15 <= len(v) <= 34:
        return False
    moved = v[4:] + v[:4]
    try:
        return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1
    except ValueError:
        return False


def clean_text(text: str) -> str:
    """NFKC-normalise and drop control, zero-width and bidi-override characters (SEC-15)."""
    return normalise(text)[0]


def normalise(text: str) -> tuple[str, list[int]]:
    """Shadow copy for matching plus, for each shadow character, its index in ``text``."""
    out: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        if ch in _ZERO_WIDTH or ch in _BIDI:
            continue
        if unicodedata.category(ch) == "Cc" and ch not in _KEEP_CONTROLS:
            continue
        for c in unicodedata.normalize("NFKC", ch):
            out.append(c)
            index.append(i)
    return "".join(out), index


def _key(category: str, raw: str) -> str:
    if category == "BANK_ACCT" and re.search(r"[A-Za-z]", raw):
        return raw.replace(" ", "").upper()
    return re.sub(r"[^0-9]", "", raw.translate(_CONFUSABLES))


@dataclass
class MaskContext:
    """Per-response placeholder numbering. ``known`` maps a normalised value to its canonical placeholder."""

    known: dict[str, str] = field(default_factory=dict)
    counts: Counter[str] = field(default_factory=Counter)
    _next: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for ph in self.known.values():
            cat, n = ph[1:-1].rsplit("_", 1)
            self._next[cat] = max(self._next.get(cat, 1), int(n) + 1)

    def register(self, category: str, raw: str | None) -> None:
        """Give a structured-field value its canonical placeholder without counting a mask (numbering, 6.4)."""
        if raw:
            key = _key(category, raw)
            if key and key not in self.known:
                n = self._next.get(category, 1)
                self._next[category] = n + 1
                self.known[key] = f"[{category}_{n}]"

    def placeholder(self, category: str, raw: str) -> str:
        key = _key(category, raw)
        if key not in self.known:
            n = self._next.get(category, 1)
            self._next[category] = n + 1
            self.known[key] = f"[{category}_{n}]"
        ph = self.known[key]
        self.counts[ph[1:-1].rsplit("_", 1)[0]] += 1
        return ph

    def masks_applied(self) -> dict[str, int]:
        return {c: self.counts[c] for c in CATEGORIES if self.counts[c]}

    # -- text ------------------------------------------------------------------------------------

    def mask(self, text: str | None) -> str | None:
        if text is None or text == "":
            return text
        try:
            return self._mask(text)
        except Exception as exc:  # any failure must withhold, never pass raw text through
            raise MaskingError("masking failed") from exc

    def _mask(self, text: str) -> str:
        shadow, index = normalise(text)
        spans: list[tuple[int, int, str, str]] = []  # shadow start, end, category, raw

        def free(s: int, e: int) -> bool:
            return all(e <= a or s >= b for a, b, _, _ in spans)

        # A checksum-valid IBAN is one identifier: take it whole before any keyword logic splits it.
        for m in _IBAN.finditer(shadow):
            if iban_ok(m.group()):
                spans.append((m.start(), m.end(), "BANK_ACCT", m.group()))

        # Rule 3: keyword context (wins over everything, including protected spans).
        for kw in _KEYWORDS.finditer(shadow):
            category = {"ssn": "SSN", "tin": "TIN", "routing": "ROUTING", "bank": "BANK_ACCT"}[kw.lastgroup or "tin"]
            window_end = min(len(shadow), kw.end() + _KW_WINDOW)
            for run in _RUN_CONFUSABLE.finditer(shadow, kw.end(), window_end + 20):
                if run.start() >= window_end:
                    break
                hit = _pick_groups(shadow, run, category)
                if hit and free(*hit):
                    s, e = hit
                    spans.append((s, e, category, shadow[s:e]))
                    break

        protected = [(m.start(), m.end()) for p in _PROTECTED for m in p.finditer(shadow)]

        def open_(s: int, e: int) -> bool:
            return free(s, e) and all(e <= a or s >= b for a, b in protected)

        # Rule 4: patterns without keyword, most specific first.
        for m in _CARD.finditer(shadow):
            digits = re.sub(r"[^0-9]", "", m.group())
            if 13 <= len(digits) <= 19 and luhn_ok(digits) and free(m.start(), m.end()):
                spans.append((m.start(), m.end(), "CARD", m.group()))
        for m in _SSN.finditer(shadow):
            if open_(m.start(), m.end()):
                spans.append((m.start(), m.end(), "SSN", m.group()))
        for m in _EIN.finditer(shadow):
            if open_(m.start(), m.end()):
                spans.append((m.start(), m.end(), "TIN", m.group()))
        for m in _BARE9.finditer(shadow):
            if open_(m.start(), m.end()):
                spans.append((m.start(), m.end(), "ROUTING" if aba_ok(m.group()) else "TIN", m.group()))

        if not spans:
            return text
        # Number placeholders in order of first appearance; replace in the original text.
        spans.sort()
        out: list[str] = []
        pos = 0
        for s, e, category, raw in spans:
            os_, oe = index[s], index[e - 1] + 1
            out.append(text[pos:os_])
            out.append(self.placeholder(category, raw))
            pos = oe
        out.append(text[pos:])
        return "".join(out)


def _pick_groups(shadow: str, run: re.Match[str], category: str) -> tuple[int, int] | None:
    """Within a keyword-adjacent run, find consecutive digit groups that form one identifier."""
    groups = [(g.start(), g.end(), g.group().translate(_CONFUSABLES)) for g in _GROUP.finditer(shadow, run.start(), run.end())]
    for i in range(len(groups)):
        total, real = 0, 0
        for j in range(i, len(groups)):
            s, e, digits = groups[j]
            total += len(digits)
            real += sum(c.isdigit() for c in shadow[s:e])
            if category == "BANK_ACCT":
                nxt = len(groups[j + 1][2]) if j + 1 < len(groups) else 0
                if 4 <= total <= 17 and (nxt == 0 or total + nxt > 17) and real >= 4:
                    return groups[i][0], e
                if total > 17:
                    break
            else:
                if total == 9 and real >= 6:
                    return groups[i][0], e
                if total > 9:
                    break
    return None


def field_placeholder(ctx: MaskContext, category: str, value: str | None) -> str | None:
    """Rule 2: a typed legacy field is replaced whatever its content; empty stays empty."""
    if value is None or value == "":
        return None
    return ctx.placeholder(category, value)


def role_labels(text: str | None, names: dict[str, str]) -> str | None:
    """Routing view (C-5): known party names -> role labels, emails -> [EMAIL], phones -> [PHONE]."""
    if not text:
        return text
    for name in sorted(names, key=len, reverse=True):
        if name.strip():
            text = re.sub(re.escape(name), names[name], text, flags=re.IGNORECASE)
    text = _EMAIL.sub("[EMAIL]", text)
    return _PHONE.sub("[PHONE]", text)


def contains_high_risk(text: str) -> bool:
    """True if masking would replace anything in ``text`` (SEC-16 payload check)."""
    ctx = MaskContext()
    ctx.mask(text)
    return bool(ctx.counts)
