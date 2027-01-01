"""Read tools and route_to_manual_queue. Each result is built from an explicit field allow-list (SEC-12).

Implements: T-019, T-020, T-021, T-022, T-023, SEC-09, SEC-10, SEC-12, SEC-13, SEC-15, SEC-18, SEC-20, SEC-27 (computed flags and features).
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from cdm.db import next_legacy_reference
from cdm.errors import ToolFailure
from cdm.masking import MaskContext, MaskingError, clean_text, role_labels
from cdm.settings import Settings

ROLE_ORDER = {"insured": 0, "claimant": 1, "payee": 2}
ALLOWED_MIME = {"application/pdf", "image/jpeg", "image/png", "image/tiff", "text/plain"}
MAX_PAGES, MAX_BYTES = 200, 50 * 1024 * 1024
PAGE_CHARS, CALL_CHARS, PAGES_PER_CALL = 20_000, 200_000, 50
MANDATORY = ("policy_number", "line_of_business", "loss_date", "loss_description", "reported_amount")


@dataclass
class Call:
    """Per-call context handed to handlers."""

    settings: Settings
    conn: sqlite3.Connection
    caller: str
    ctx: MaskContext = field(default_factory=MaskContext)
    audit: dict[str, Any] = field(default_factory=dict)

    @property
    def now(self) -> datetime:
        return self.settings.now()


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def legacy(call: Call) -> None:
    if call.settings.faults.get("legacy_down"):
        raise ToolFailure("LEGACY_UNAVAILABLE", detail="legacy_down")


def claim_row(call: Call, claim_number: str) -> sqlite3.Row:
    legacy(call)
    row = call.conn.execute("SELECT * FROM claims WHERE claim_number = ?", (claim_number,)).fetchone()
    if row is None:
        raise ToolFailure("CLAIM_NOT_FOUND")
    call.audit["claim_number"] = claim_number
    return row


def parties(call: Call, claim_number: str) -> list[sqlite3.Row]:
    rows = call.conn.execute("SELECT * FROM parties WHERE claim_number = ?", (claim_number,)).fetchall()
    return sorted(rows, key=lambda r: (ROLE_ORDER.get(r["role"], 9), r["party_ref"]))


def build_mask_context(call: Call, claim: sqlite3.Row) -> MaskContext:
    """Canonical numbering from structured fields: insured, claimant, payee tax IDs, then bank, routing, card."""
    ctx = MaskContext()
    for p in parties(call, claim["claim_number"]):
        ctx.register("SSN" if p["tax_id_type"] == "SSN" else "TIN", p["tax_id"])
    ctx.register("BANK_ACCT", claim["payee_bank_account"])
    ctx.register("ROUTING", claim["payee_routing"])
    ctx.register("CARD", claim["card_on_file"])
    call.ctx = ctx
    return ctx


def _digits(v: str | None) -> str | None:
    return re.sub(r"[^0-9]", "", v) if v else None


def _bool(v: Any) -> bool | None:
    return None if v is None else bool(v)


def role_label_map(rows: list[sqlite3.Row]) -> dict[str, str]:
    counters: dict[str, int] = {}
    out: dict[str, str] = {}
    for p in rows:
        role = p["role"].upper()
        if role == "INSURED":
            label = "[INSURED]"
        else:
            counters[role] = counters.get(role, 0) + 1
            label = f"[{role}_{counters[role]}]"
        out[p["name"]] = label
    return out


def same_policy_12m(call: Call, claim: sqlite3.Row) -> int:
    if not claim["policy_number"] or not claim["loss_date"]:
        return 0
    loss = datetime.fromisoformat(claim["loss_date"])
    start = (loss - timedelta(days=365)).date().isoformat()
    return call.conn.execute(
        "SELECT COUNT(*) FROM claims WHERE policy_number = ? AND claim_number <> ? AND loss_date >= ? AND loss_date < ?",
        (claim["policy_number"], claim["claim_number"], start, claim["loss_date"]),
    ).fetchone()[0]


# -- list_new_claims ---------------------------------------------------------------------------------------


def _offset(cursor: str | None) -> int:
    if cursor is None:
        return 0
    if not re.fullmatch(r"o[0-9]{1,6}", cursor):
        raise ToolFailure("VALIDATION_ERROR", field_errors=[{"path": "/cursor", "rule": "must be a cursor returned by this tool"}])
    return int(cursor[1:])


def list_new_claims(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    try:
        since = parse_ts(args["since"])
    except ValueError:
        raise ToolFailure("VALIDATION_ERROR", field_errors=[{"path": "/since", "rule": "must be an RFC 3339 date-time"}]) from None
    if since > call.now or call.now - since > timedelta(days=7):
        raise ToolFailure("VALIDATION_ERROR", field_errors=[{"path": "/since", "rule": "must be within the last 7 days and not in the future"}])
    limit, offset = args.get("limit", 100), _offset(args.get("cursor"))
    legacy(call)
    rows = call.conn.execute(
        "SELECT claim_number, created_at, line_of_business FROM claims WHERE created_at >= ? "
        "ORDER BY created_at, claim_number LIMIT ? OFFSET ?",
        (iso(since), limit + 1, offset),
    ).fetchall()
    more = len(rows) > limit
    return {
        "claims": [{"claim_number": r["claim_number"], "created_at": r["created_at"], "line_of_business": r["line_of_business"]}
                   for r in rows[:limit]],
        "next_cursor": f"o{offset + limit}" if more else None,
        "as_of": iso(call.now),
    }


# -- get_claim ---------------------------------------------------------------------------------------------


def get_claim(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    claim = claim_row(call, args["claim_number"])
    ctx = build_mask_context(call, claim)
    prows = parties(call, claim["claim_number"])
    view = args["view"]
    by_role = {p["role"]: p for p in reversed(prows)}
    insured, payee = by_role.get("insured"), by_role.get("payee")
    ins_tin = _digits(insured["tax_id"]) if insured else None
    pay_tin = _digits(payee["tax_id"]) if payee else None
    desc = ctx.mask(claim["loss_description"])
    if view == "routing":
        desc = role_labels(desc, role_label_map(prows))
    missing = [f for f in MANDATORY if claim[f] in (None, "")]
    if not prows:
        missing.append("parties")
    result: dict[str, Any] = {
        "claim_number": claim["claim_number"],
        "view": view,
        "policy_number": claim["policy_number"],
        "line_of_business": claim["line_of_business"],
        "jurisdiction_state": claim["jurisdiction_state"],
        "loss_date": claim["loss_date"],
        "reported_at": claim["reported_at"],
        "loss_description": desc,
        "reported_amount": {"amount": claim["reported_amount"], "currency": claim["currency"] or "USD"} if claim["reported_amount"] else None,
        "flags": {
            "bodily_injury": _bool(claim["bodily_injury"]),
            "attorney_involved": _bool(claim["attorney_involved"]),
            "litigation": _bool(claim["litigation"]),
            "intake_fraud_indicator": _bool(claim["intake_fraud_indicator"]),
            "party_count": len(prows),
        },
        "features": {
            "payee_tin_matches_insured_tin": None if not (ins_tin and pay_tin) else ins_tin == pay_tin,
            "prior_claims_same_policy_12m": same_policy_12m(call, claim),
        },
        "mandatory_fields_missing": missing,
        "attachment_count": call.conn.execute("SELECT COUNT(*) FROM documents WHERE claim_number = ?", (claim["claim_number"],)).fetchone()[0],
    }
    if view == "full":
        result["parties"] = [_party(ctx, p) for p in prows]
    result["masking"] = {"masks_applied": {}, "masking_incomplete": False}  # counts filled in by the server
    return result


def _party(ctx: MaskContext, p: sqlite3.Row) -> dict[str, Any]:
    out: dict[str, Any] = {"party_ref": p["party_ref"], "role": p["role"], "name": p["name"]}
    addr = {k: p[c] for k, c in (("line1", "addr_line1"), ("line2", "addr_line2"), ("city", "city"), ("state", "state"), ("zip", "zip")) if p[c]}
    out["address"] = addr or None
    out["phone"] = p["phone"]
    out["email"] = p["email"]
    out["tax_id"] = ctx.placeholder("SSN" if p["tax_id_type"] == "SSN" else "TIN", p["tax_id"]) if p["tax_id"] else None
    return out


# -- documents ---------------------------------------------------------------------------------------------


def _pages(call: Call, document_id: str) -> list[sqlite3.Row]:
    return call.conn.execute("SELECT * FROM document_pages WHERE document_id = ? ORDER BY page", (document_id,)).fetchall()


def availability(call: Call, doc: sqlite3.Row) -> str:
    if doc["mime_type"] not in ALLOWED_MIME:
        return "withheld_unsupported_type"
    if (doc["page_count"] or 0) > MAX_PAGES or doc["size_bytes"] > MAX_BYTES:
        return "withheld_oversized"
    for page in _pages(call, doc["document_id"]):  # Q-S3: card data in an attachment withholds the document
        probe = MaskContext()
        try:
            probe.mask(clean_text(page["text"]))
        except MaskingError:
            return "withheld_card_data"
        if probe.counts["CARD"]:
            return "withheld_card_data"
    return "available"


def list_documents(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    claim = claim_row(call, args["claim_number"])
    ctx = build_mask_context(call, claim)
    limit, offset = args.get("limit", 100), _offset(args.get("cursor"))
    rows = call.conn.execute(
        "SELECT * FROM documents WHERE claim_number = ? ORDER BY received_at, document_id LIMIT ? OFFSET ?",
        (claim["claim_number"], limit + 1, offset),
    ).fetchall()
    docs = [{
        "document_id": d["document_id"],
        "file_name": ctx.mask(d["file_name"]),
        "title": ctx.mask(d["title"]),
        "legacy_type": d["legacy_type"],
        "mime_type": d["mime_type"] if d["mime_type"] in ALLOWED_MIME else "application/octet-stream",
        "page_count": d["page_count"],
        "size_bytes": d["size_bytes"],
        "received_at": d["received_at"],
        "availability": availability(call, d),
    } for d in rows[:limit]]
    return {"claim_number": claim["claim_number"], "documents": docs,
            "next_cursor": f"o{offset + limit}" if len(rows) > limit else None,
            "masking": {"masks_applied": {}, "masking_incomplete": False}}


_ESCAPES = (("<", "&lt;"), (">", "&gt;"), ("[PAGE_WITHHELD]", "(PAGE_WITHHELD)"))


def _escape(text: str) -> str:
    for a, b in _ESCAPES:
        text = text.replace(a, b)
    return text


def get_document_text(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    claim = claim_row(call, args["claim_number"])
    ctx = build_mask_context(call, claim)
    doc = call.conn.execute("SELECT * FROM documents WHERE document_id = ? AND claim_number = ?",
                            (args["document_id"], claim["claim_number"])).fetchone()
    if doc is None:
        raise ToolFailure("DOCUMENT_NOT_FOUND")
    if availability(call, doc) != "available":
        raise ToolFailure("DOCUMENT_WITHHELD", detail=availability(call, doc))
    p_from, p_to = args["page_from"], args["page_to"]
    count = doc["page_count"] or 0
    errs = []
    if p_to < p_from:
        errs.append({"path": "/page_to", "rule": "must be >= page_from"})
    elif p_to - p_from + 1 > PAGES_PER_CALL:
        errs.append({"path": "/page_to", "rule": f"at most {PAGES_PER_CALL} pages per call"})
    if p_from > count:
        errs.append({"path": "/page_from", "rule": "must not exceed page_count"})
    if errs:
        raise ToolFailure("VALIDATION_ERROR", field_errors=errs)
    labels = role_label_map(parties(call, claim["claim_number"])) if args.get("party_names") == "role_labels" else None
    pages, used, truncated, next_page, incomplete = [], 0, False, None, False
    for row in _pages(call, doc["document_id"]):
        if not p_from <= row["page"] <= min(p_to, count):
            continue
        if used >= CALL_CHARS:
            truncated, next_page = True, row["page"]
            break
        env = {"document_id": doc["document_id"], "page": row["page"], "source": "claim_document", "trust": "untrusted",
               "masked": True, "withheld": False, "withheld_reason": None, "ocr_confidence": row["ocr_confidence"],
               "chars_truncated": False}
        conf = row["ocr_confidence"]
        if conf is not None and conf < call.settings.ocr_min_confidence:
            env.update(text="[PAGE_WITHHELD]", withheld=True, withheld_reason="low_ocr_confidence")
        else:
            try:
                if call.settings.faults.get("masking_error"):
                    raise MaskingError("injected")
                text = _escape(ctx.mask(clean_text(row["text"])) or "")
                if labels is not None:
                    text = role_labels(text, labels) or ""
                limit = min(PAGE_CHARS, CALL_CHARS - used)
                if len(text) > limit:
                    text, env["chars_truncated"] = text[:limit], True
                env["text"] = text
            except MaskingError:
                env.update(text="[PAGE_WITHHELD]", withheld=True, withheld_reason="masking_error")
        incomplete = incomplete or env["withheld"]
        used += len(env["text"])
        pages.append(env)
    return {"claim_number": claim["claim_number"], "document_id": doc["document_id"], "page_count": max(count, 1),
            "pages": pages, "truncated": truncated, "next_page": next_page,
            "masking": {"masks_applied": {}, "masking_incomplete": incomplete}}


# -- prior claims and dates --------------------------------------------------------------------------------


def _paid_band(amount: str | None) -> str:
    v = float(amount or 0)
    if v <= 0:
        return "NONE"
    return "UNDER_10K" if v < 10_000 else "10K_TO_50K" if v < 50_000 else "50K_TO_100K" if v < 100_000 else "OVER_100K"


def _prior_status(row: sqlite3.Row) -> str:
    if row["status"] == "closed":
        return "closed_paid" if float(row["paid_amount"] or 0) > 0 else "closed_no_payment"
    return "reopened" if row["status"] == "reopened" else "open"


def get_prior_claims(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    claim = claim_row(call, args["claim_number"])
    months = args.get("lookback_months", 36)
    start = (call.now - timedelta(days=round(months * 30.44))).date().isoformat()
    insured = next((p for p in parties(call, claim["claim_number"]) if p["role"] == "insured"), None)
    ins_tin = _digits(insured["tax_id"]) if insured and insured["tax_id"] else None
    rows = call.conn.execute(
        "SELECT * FROM claims WHERE claim_number <> ? AND loss_date >= ? ORDER BY loss_date DESC, claim_number",
        (claim["claim_number"], start),
    ).fetchall()
    out = []
    for r in rows:
        if claim["policy_number"] and r["policy_number"] == claim["policy_number"]:
            relation = "same_policy"
        elif ins_tin and any(_digits(p["tax_id"]) == ins_tin for p in parties(call, r["claim_number"]) if p["role"] == "insured"):
            relation = "same_insured"
        else:
            continue
        if not r["loss_date"] or r["line_of_business"] not in {"CGL", "PROP", "AUTO", "WC"}:
            continue
        out.append({"claim_number": r["claim_number"], "relation": relation, "loss_date": r["loss_date"],
                    "line_of_business": r["line_of_business"], "status": _prior_status(r), "paid_band": _paid_band(r["paid_amount"])})
    return {"claim_number": claim["claim_number"], "lookback_months": months, "prior_claims": out[:50],
            "count_same_policy_12m": same_policy_12m(call, claim), "truncated": len(out) > 50}


def get_claim_dates(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    legacy(call)
    out = []
    for number in args["claim_numbers"]:
        r = call.conn.execute("SELECT * FROM claims WHERE claim_number = ?", (number,)).fetchone()
        if r is None:
            out.append({"claim_number": number, "found": False, **dict.fromkeys(
                ("jurisdiction_state", "line_of_business", "loss_date", "reported_at", "acknowledged_at",
                 "decision_recorded_at", "claim_status", "current_queue"))})
            continue
        out.append({"claim_number": number, "found": True, "jurisdiction_state": r["jurisdiction_state"],
                    "line_of_business": r["line_of_business"], "loss_date": r["loss_date"], "reported_at": r["reported_at"],
                    "acknowledged_at": r["acknowledged_at"], "decision_recorded_at": r["decision_recorded_at"],
                    "claim_status": r["status"], "current_queue": r["queue"]})
    return {"claims": out}


# -- route_to_manual_queue ---------------------------------------------------------------------------------


def route_to_manual_queue(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    claim = claim_row(call, args["claim_number"])
    ctx = build_mask_context(call, claim)
    number, run_id = claim["claim_number"], args["run_id"]
    base = {"claim_number": number, "run_id": run_id, "queue": "MANUAL_TRIAGE"}
    prior = call.conn.execute("SELECT * FROM manual_queue_events WHERE claim_number = ? AND run_id = ?", (number, run_id)).fetchone()
    if prior is not None:
        call.audit["legacy_reference"] = prior["legacy_reference"]
        call.audit["detail"] = "repeat_same_run"
        return {**base, "result": "already_routed", "routed_at": prior["routed_at"], "legacy_reference": prior["legacy_reference"]}
    if claim["status"] == "closed":
        raise ToolFailure("CLAIM_STATE_CONFLICT", detail="claim_closed")
    note = ctx.mask(clean_text(args["note"])) if args.get("note") else None
    now, ref = iso(call.now), next_legacy_reference(call.conn)
    result = "already_routed" if claim["queue"] == "MANUAL_TRIAGE" else "routed"
    if result == "routed":
        call.conn.execute("UPDATE claims SET queue = 'MANUAL_TRIAGE', version = version + 1 WHERE claim_number = ?", (number,))
    call.conn.execute(
        "INSERT INTO manual_queue_events (claim_number, run_id, reason_code, note, routed_at, legacy_reference) VALUES (?, ?, ?, ?, ?, ?)",
        (number, run_id, args["reason_code"], note, now, ref),
    )
    call.audit["legacy_reference"] = ref
    call.audit["detail"] = args["reason_code"]
    return {**base, "result": result, "routed_at": now, "legacy_reference": ref}
