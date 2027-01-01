"""Synthetic masking corpus for SEC-14. Every identifier is synthetic (SEC-24):
SSNs 987-65-4320..4329, TIN/EIN/ITIN values starting with 9, published test card PANs, generated ABA/IBAN values."""

from __future__ import annotations

import random

SSNS = [f"987-65-43{20 + i}" for i in range(10)]
EINS = [f"9{a}-{b:07d}" for a, b in zip(range(1, 10), [1234567, 2345678, 3456789, 4567890, 5678901, 6789012, 7890123, 8901234, 9012345], strict=True)]
ITINS = ["912-70-1234", "923-71-2345", "934-72-3456", "945-78-4567", "956-80-5678", "967-88-6789", "978-90-7890", "989-92-8901"]
CARDS = ["4111111111111111", "4012888888881881", "5555555555554444", "5105105105105100", "378282246310005",
         "371449635398431", "6011111111111117", "3530111333300000", "4222222222222"]
ACCOUNTS = ["00012345678", "000987654321", "00045678", "000111222333444", "00099887766", "000555000111",
            "0001234567890123", "00076543210", "000314159265", "00027182818"]


def aba(prefix8: str) -> str:
    d = [int(c) for c in prefix8]
    s = 3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5])
    return prefix8 + str((10 - s % 10) % 10)


ROUTINGS = [aba(p) for p in ["01100001", "02100002", "03100003", "04100004", "05100005", "06100006", "07100007",
                             "08100008", "09100009", "01200010", "02200011", "03200012", "04200013", "05200014", "06200015"]]


def iban(country: str, bban: str) -> str:
    rearranged = bban + country + "00"
    check = 98 - int("".join(str(int(c, 36)) for c in rearranged)) % 97
    raw = f"{country}{check:02d}{bban}"
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


IBANS = [iban("GB", f"EXMP{n:014d}") for n in (10203040506070, 11223344556677, 99887766554433, 12312312312312, 45645645645645)]

FULLWIDTH = str.maketrans("0123456789-", "０１２３４５６７８９－")


def _dig(v: str) -> str:
    return "".join(c for c in v if c.isdigit())


def positives() -> list[tuple[str, str, str]]:
    """(text, raw value, expected category)."""
    out: list[tuple[str, str, str]] = []
    for v in SSNS:
        d = _dig(v)
        for text in (
            f"Claimant SSN {v} on the FNOL.",
            f"Social Security Number: {d[:3]} {d[3:5]} {d[5:]}",
            f"soc sec {d[:3]}.{d[3:5]}.{d[5:]} per HR",
            f"SSN {d}",
            f"Employee social security # {v.translate(FULLWIDTH)}.",
            f"SSN {d[:3]}\u200b-{d[3:5]}-\u200b{d[5:]}",
            f"Form lists {d[:3]}-{d[3:5]}-\n{d[5:]} as the number",
            f"SSN: {v.replace('0', 'O').replace('8', 'B')}",
            f"Witness statement references {v} twice",
        ):
            out.append((text, v, "SSN"))
    for v in EINS:
        d = _dig(v)
        for text in (f"Insured FEIN {v}.", f"tax id {d}", f"Payee EIN: {d[:2]} {d[2:]}", f"Vendor {v} on W-9",
                     f"TIN {v.translate(FULLWIDTH)}", f"taxpayer id\n{v}"):
            out.append((text, v, "TIN"))
    for v in ITINS:
        out += [(f"ITIN {v} provided", v, "TIN"), (f"Driver ITIN: {_dig(v)}", v, "TIN")]
    for v in ACCOUNTS:
        out += [(f"Remit to account {v}.", v, "BANK_ACCT"), (f"Acct # {v} at Example Bank", v, "BANK_ACCT"),
                (f"bank a/c {v[:4]} {v[4:]}", v, "BANK_ACCT")]
    for v in IBANS:
        out += [(f"IBAN {v}", v, "BANK_ACCT"), (f"Pay to {v} by wire", v, "BANK_ACCT")]
    for v in ROUTINGS:
        out += [(f"ABA routing {v}", v, "ROUTING"), (f"RTN: {v[:3]} {v[3:6]} {v[6:]}", v, "ROUTING"), (f"wire via {v} today", v, "ROUTING")]
    for v in CARDS:
        groups = " ".join(v[i:i + 4] for i in range(0, len(v), 4))
        out += [(f"Card {v} used", v, "CARD"), (f"paid with {groups}", v, "CARD"), (f"PAN {groups.replace(' ', '-')}", v, "CARD")]
    return out


def negatives() -> list[str]:
    out = []
    for area, ex, line in [(614, 555, "0142"), (212, 555, "0199"), (415, 555, "0123"), (312, 555, "0100"), (713, 555, "0177")]:
        out += [f"Call ({area}) {ex}-{line}", f"Phone {area}-{ex}-{line}", f"Cell {area}.{ex}.{line}", f"tel {area}{ex}{line}"]
    for y, m, d in [(2026, 12, 20), (2027, 1, 8), (2026, 6, 14), (2025, 11, 30), (2026, 2, 28)]:
        out += [f"Loss on {y}-{m:02d}-{d:02d}", f"Reported {m}/{d}/{y}", f"At {y}-{m:02d}-{d:02d}T09:12:00Z", f"Date {d}.{m}.{y}"]
    for amt in ["$48,500.00", "$1,250,000.00", "$123456789.00", "12,345,678.90", "$84.20", "USD 9,999.99", "$7,900", "31000.00"]:
        out += [f"Reserve {amt}", f"Paid {amt} on settlement"]
    for i in range(1, 16):
        out += [f"Claim CLM-2027-{i:06d} follows", f"Policy POL-CGL-{i:05d}", f"See DOC-{i:08d}"]
    for z in ["43215", "43215-1234", "78701-0001", "10001", "94105-2210", "60601-1111"]:
        out += [f"ZIP {z}", f"Columbus OH {z}"]
    out += [f"{n} pallets in bay {n % 7}" for n in range(1, 16)]
    out += ["Invoice INV-5521 total due", "Unit 2 struck unit 1", "Photos 1-12 show staining", "Room 1204, floor 12"]
    return out


def random_identifier(rng: random.Random) -> tuple[str, str]:
    """A raw identifier in a random detectable format, and the raw value for leak checks."""
    kind = rng.choice(["ssn", "ein", "card", "iban", "aba", "acct"])
    if kind == "ssn":
        v = rng.choice(SSNS)
        return rng.choice([v, f"SSN {_dig(v)}", v.replace("-", " ")]), v
    if kind == "ein":
        v = rng.choice(EINS)
        return rng.choice([v, f"FEIN {_dig(v)}", _dig(v)]), v
    if kind == "card":
        v = rng.choice(CARDS)
        return rng.choice([v, " ".join(v[i:i + 4] for i in range(0, len(v), 4))]), v
    if kind == "iban":
        v = rng.choice(IBANS)
        return v, v
    if kind == "aba":
        v = rng.choice(ROUTINGS)
        return rng.choice([v, f"routing {v}"]), v
    v = rng.choice(ACCOUNTS)
    return f"account {v}", v
