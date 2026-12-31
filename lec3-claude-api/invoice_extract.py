"""Lecture 3 practice: reliable structured output from Claude.

Pipeline (Session 3, Part 3):
  1. Schema = contract      -> record_invoice tool with a strict JSON schema, nullable fields
  2. Force the tool call    -> tool_choice = record_invoice
  3. Read the tool_use block
  4. Validate types         -> Pydantic model
  5. Validate business rules -> line items == subtotal, subtotal + tax == total
  6. Retry once             -> send the error back as tool_result with is_error=True
  7. Still failing          -> mark NEEDS_REVIEW, keep the raw response for a human
Every call is logged as one JSON line in logs/extraction.jsonl (Part 4: log for audit).

Usage:  .venv/bin/python invoice_extract.py samples/invoice_clean.txt [more files...]
"""

from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import anthropic
from pydantic import BaseModel, Field, ValidationError, model_validator

MODEL = "claude-haiku-5-5"  # high-volume, well-defined extraction -> Haiku (Session 2, Part 7)
PROMPT_VERSION = "invoice-extract/1.0.0"  # recorded on every log line (Session 4, Part 10)
MAX_ATTEMPTS = 2  # first try + one retry, then a human
LOG_FILE = Path(__file__).parent / "logs" / "extraction.jsonl"
TOLERANCE = Decimal("0.01")

# ---------------------------------------------------------------------------
# 1. The schema is a contract
# ---------------------------------------------------------------------------
NULLABLE_STRING = {"type": ["string", "null"]}

RECORD_INVOICE_TOOL = {
    "name": "record_invoice",
    "description": "Record the fields extracted from one supplier invoice.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "vendor_name", "invoice_number", "invoice_date", "purchase_order_number",
            "currency", "line_items", "subtotal", "tax", "total",
        ],
        "properties": {
            "vendor_name": {"type": "string", "description": "Legal name of the supplier."},
            "invoice_number": {"type": "string"},
            "invoice_date": {"type": "string", "description": "ISO 8601 date, YYYY-MM-DD."},
            "purchase_order_number": {**NULLABLE_STRING, "description": "PO number, or null if absent."},
            "currency": {"type": "string", "description": "ISO 4217 code, e.g. INR, USD."},
            "line_items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["description", "quantity", "unit_price", "amount"],
                    "properties": {
                        "description": {"type": "string"},
                        "quantity": {"type": "number"},
                        "unit_price": {"type": "number"},
                        "amount": {"type": "number"},
                    },
                },
            },
            "subtotal": {"type": "number"},
            "tax": {"type": "number"},
            "total": {"type": "number"},
        },
    },
}

# Long and stable on purpose: everything here is identical on every call, so it is cached
# (Session 3, Part 5). Haiku 5.5 caches prefixes of 512+ tokens; shorter ones silently don't.
SYSTEM_PROMPT = """You are an accounts-payable extraction specialist working for a multinational \
logistics company. You read supplier invoices and record their contents exactly as printed, \
using the record_invoice tool. Your output feeds an ERP system automatically, so precision \
matters more than completeness.

## Rules

1. Extract only what is printed on the invoice. Never infer, estimate or invent a value.
2. Not found -> null. If a nullable field (for example the purchase order number) does not \
appear on the invoice, return null. Do not guess, and do not reuse a number from another field.
3. Dates: return ISO 8601 (YYYY-MM-DD). Interpret ambiguous numeric dates by the vendor's \
country: US vendors write MM/DD/YYYY; Indian, UK and European vendors write DD/MM/YYYY. \
Written dates such as "3 April 2025" become 2025-04-03.
4. Currency: return the ISO 4217 code. Map symbols by context: the rupee sign is INR, the \
dollar sign on a US invoice is USD, the euro sign is EUR, the pound sign is GBP.
5. Amounts: return plain numbers without currency symbols or thousands separators \
("18,000.00" becomes 18000.00). Keep the printed precision.
6. Line items: one entry per printed row, with quantity, unit price and line amount as printed.
7. Totals: record subtotal, tax and total exactly as printed, even if they look wrong. \
Do not correct the vendor's arithmetic; downstream validation handles that.
8. Tax: if several tax lines are printed (for example CGST and SGST), record their sum.
9. Vendor name: the supplier issuing the invoice, not the customer being billed.

## Corrections

If you receive a validation error about a previous extraction, re-read the invoice and fix \
only genuine extraction mistakes (a misread digit, a missed line item, a wrong field). If the \
printed figures themselves are inconsistent, record them as printed again: a human reviewer \
will handle the discrepancy. Never adjust numbers just to make validation pass.

## Examples of correct normalisation

- "Invoice Date: 3 April 2025" -> invoice_date "2025-04-03"
- "Date: 07/04/2025" on a US invoice -> "2025-07-04"
- "Total: Rs. 1,23,450.50" -> currency "INR", total 123450.50
- No PO number printed anywhere -> purchase_order_number null
"""


# ---------------------------------------------------------------------------
# 4 + 5. Types, then business rules
# ---------------------------------------------------------------------------
class LineItem(BaseModel):
    description: str = Field(min_length=1)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    amount: Decimal = Field(ge=0)


class Invoice(BaseModel):
    vendor_name: str = Field(min_length=1)
    invoice_number: str = Field(min_length=1)
    invoice_date: date
    purchase_order_number: str | None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    line_items: list[LineItem] = Field(min_length=1)
    subtotal: Decimal
    tax: Decimal = Field(ge=0)
    total: Decimal

    @model_validator(mode="after")
    def totals_add_up(self) -> Invoice:
        errors = []
        for i, item in enumerate(self.line_items, 1):
            if abs(item.quantity * item.unit_price - item.amount) > TOLERANCE:
                errors.append(f"line {i}: quantity x unit_price = {item.quantity * item.unit_price}, amount = {item.amount}")
        items_sum = sum((item.amount for item in self.line_items), Decimal(0))
        if abs(items_sum - self.subtotal) > TOLERANCE:
            errors.append(f"line items sum to {items_sum} but subtotal is {self.subtotal}")
        if abs(self.subtotal + self.tax - self.total) > TOLERANCE:
            errors.append(f"subtotal + tax = {self.subtotal + self.tax} but total is {self.total}")
        if errors:
            raise ValueError("; ".join(errors))
        return self


# ---------------------------------------------------------------------------
# Logging: one JSON object per line (Session 3, Part 4)
# ---------------------------------------------------------------------------
def log_event(**fields) -> None:
    LOG_FILE.parent.mkdir(exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), "prompt_version": PROMPT_VERSION, "model": MODEL, **fields}
    with LOG_FILE.open("a") as f:
        f.write(json.dumps(record, default=str) + "\n")


def usage_dict(usage) -> dict:
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_creation_input_tokens": usage.cache_creation_input_tokens or 0,
        "cache_read_input_tokens": usage.cache_read_input_tokens or 0,
    }


# ---------------------------------------------------------------------------
# The controlled workflow
# ---------------------------------------------------------------------------
def extract(client: anthropic.Anthropic, path: Path) -> dict:
    invoice_text = path.read_text()
    messages: list = [{
        "role": "user",
        "content": f"<document source=\"{path.name}\">\n{invoice_text}\n</document>\n\nRecord this invoice.",
    }]

    for attempt in range(1, MAX_ATTEMPTS + 1):
        started = time.perf_counter()
        response = client.messages.create(
            model=MODEL,
            max_tokens=2048,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            tools=[RECORD_INVOICE_TOOL],
            tool_choice={"type": "tool", "name": "record_invoice"},  # 2. force the tool call
            messages=messages,
        )
        latency_ms = round((time.perf_counter() - started) * 1000)
        base_log = {
            "file": path.name, "attempt": attempt, "request_id": response._request_id,
            "stop_reason": response.stop_reason, "latency_ms": latency_ms, **usage_dict(response.usage),
        }

        # 3. Never assume content[0] is the block we want; check stop_reason first.
        tool_use = next((b for b in response.content if b.type == "tool_use"), None)
        if response.stop_reason != "tool_use" or tool_use is None:
            log_event(**base_log, status="NO_TOOL_CALL", raw=response.to_dict())
            return {"file": path.name, "status": "NEEDS_REVIEW", "reason": f"stop_reason={response.stop_reason}"}

        raw_input = tool_use.input
        try:
            invoice = Invoice.model_validate(raw_input)  # 4 + 5
        except ValidationError as exc:
            error_text = "; ".join(e["msg"] for e in exc.errors())
            log_event(**base_log, status="VALIDATION_FAILED", error=error_text, raw_input=raw_input)
            if attempt == MAX_ATTEMPTS:
                # 7. Still failing: keep the raw response and hand it to a person.
                return {"file": path.name, "status": "NEEDS_REVIEW", "reason": error_text, "raw_input": raw_input}
            # 6. Retry once: return the error to Claude as an error tool_result.
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": [{
                "type": "tool_result",
                "tool_use_id": tool_use.id,
                "is_error": True,
                "content": f"Validation failed: {error_text}. Re-check the invoice and call record_invoice again.",
            }]})
            continue

        log_event(**base_log, status="ACCEPTED", invoice=invoice.model_dump(mode="json"))
        return {"file": path.name, "status": "ACCEPTED", "attempts": attempt, "invoice": invoice.model_dump(mode="json")}

    raise AssertionError("unreachable")


def main(paths: list[str]) -> None:
    if not paths:
        sys.exit(__doc__)
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    for p in paths:
        result = extract(client, Path(p))
        print(json.dumps(result, indent=2, default=str))
    print(f"\nLog: {LOG_FILE}")


if __name__ == "__main__":
    main(sys.argv[1:])
