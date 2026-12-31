"""Mock payment agent for the travel-booking system.

No real payments are made, nothing goes over the network and no card data is
stored: callers pass opaque test tokens and only the resulting Payment records
are kept, in an in-memory ledger.

Test tokens: "tok_ok" and any other "tok_..." value approve; "tok_declined" and
"tok_insufficient" are declined; anything else is invalid.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import replace
from decimal import Decimal

from travel_booking.models import Payment, PaymentError, PaymentStatus

_DECLINES = {
    "tok_declined": "card declined",
    "tok_insufficient": "card declined: insufficient funds",
}


class PaymentAgent:
    """In-memory mock gateway implementing PaymentAgentProtocol.

    Returned Payment objects are copies: mutating them does not affect the ledger,
    and earlier results do not change after a later transition.

    Set ``fail_capture=True`` (constructor or attribute) to make every capture
    raise PaymentError, leaving the payment AUTHORIZED so it can be voided.
    """

    def __init__(self, fail_capture: bool = False) -> None:
        self.fail_capture = fail_capture
        self._ledger: dict[str, Payment] = {}

    def authorize(self, amount: Decimal, currency: str, card_token: str) -> Payment:
        """Place a hold and return an AUTHORIZED payment."""
        if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0:
            raise PaymentError(f"amount must be a positive Decimal, got {amount!r}")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
            raise PaymentError(f"currency must be a 3-letter uppercase code, got {currency!r}")
        # Error messages never echo the token.
        if not isinstance(card_token, str) or not card_token.startswith("tok_") or card_token == "tok_":
            raise PaymentError("invalid card token")
        if card_token in _DECLINES:
            raise PaymentError(_DECLINES[card_token])
        payment = Payment(f"PAY-{uuid.uuid4().hex[:8]}", amount, currency, PaymentStatus.AUTHORIZED)
        while payment.payment_id in self._ledger:
            payment.payment_id = f"PAY-{uuid.uuid4().hex[:8]}"
        self._ledger[payment.payment_id] = payment
        return replace(payment)

    def capture(self, payment_id: str) -> Payment:
        """AUTHORIZED -> CAPTURED."""
        if self.fail_capture:
            raise PaymentError(f"capture failed for {payment_id} (simulated)")
        return self._transition(payment_id, "capture", PaymentStatus.AUTHORIZED, PaymentStatus.CAPTURED)

    def void(self, payment_id: str) -> Payment:
        """AUTHORIZED -> VOIDED; repeating it is a no-op."""
        return self._transition(payment_id, "void", PaymentStatus.AUTHORIZED, PaymentStatus.VOIDED,
                                idempotent=True)

    def refund(self, payment_id: str) -> Payment:
        """CAPTURED -> REFUNDED; repeating it is a no-op."""
        return self._transition(payment_id, "refund", PaymentStatus.CAPTURED, PaymentStatus.REFUNDED,
                                idempotent=True)

    def get(self, payment_id: str) -> Payment:
        """Return the current state of a payment; PaymentError if unknown."""
        return replace(self._find(payment_id))

    def _find(self, payment_id: str) -> Payment:
        try:
            return self._ledger[payment_id]
        except KeyError:
            raise PaymentError(f"unknown payment id: {payment_id}") from None

    def _transition(self, payment_id: str, action: str, source: PaymentStatus,
                    target: PaymentStatus, idempotent: bool = False) -> Payment:
        payment = self._find(payment_id)
        if idempotent and payment.status == target:
            return replace(payment)
        if payment.status != source:
            raise PaymentError(f"cannot {action} payment {payment_id} in state {payment.status.value}")
        payment.status = target
        return replace(payment)
