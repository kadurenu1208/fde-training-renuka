from decimal import Decimal

import pytest

from travel_booking.models import PaymentError, PaymentStatus
from travel_booking.payment_agent import PaymentAgent

AMOUNT = Decimal("1500.00")


@pytest.fixture
def agent():
    return PaymentAgent()


def authorize(agent, token="tok_ok"):
    return agent.authorize(AMOUNT, "INR", token)


def test_authorize_capture_refund(agent):
    payment = authorize(agent)
    assert payment.payment_id.startswith("PAY-")
    assert (payment.amount, payment.currency) == (AMOUNT, "INR")
    assert payment.status == PaymentStatus.AUTHORIZED
    assert agent.capture(payment.payment_id).status == PaymentStatus.CAPTURED
    assert agent.refund(payment.payment_id).status == PaymentStatus.REFUNDED
    assert agent.get(payment.payment_id).status == PaymentStatus.REFUNDED


def test_authorize_void(agent):
    payment = authorize(agent)
    assert agent.void(payment.payment_id).status == PaymentStatus.VOIDED


def test_ids_are_unique_and_other_tok_tokens_approve(agent):
    assert authorize(agent).payment_id != authorize(agent, "tok_visa").payment_id


@pytest.mark.parametrize(("token", "message"), [
    ("tok_declined", "declined"),
    ("tok_insufficient", "insufficient funds"),
    ("4111111111111111", "invalid card token"),
    ("tok_", "invalid card token"),
    ("", "invalid card token"),
])
def test_rejected_tokens(agent, token, message):
    with pytest.raises(PaymentError, match=message):
        authorize(agent, token)


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-1"), Decimal("NaN"), Decimal("Infinity")])
def test_invalid_amount(agent, amount):
    with pytest.raises(PaymentError, match="amount"):
        agent.authorize(amount, "INR", "tok_ok")


@pytest.mark.parametrize("currency", ["", "IN", "inr", "INRR", "1NR", "INR\n"])
def test_invalid_currency(agent, currency):
    with pytest.raises(PaymentError, match="currency"):
        agent.authorize(AMOUNT, currency, "tok_ok")


@pytest.mark.parametrize(("setup", "action"), [
    (["void"], "capture"),
    ([], "refund"),
    (["capture"], "capture"),
    (["capture"], "void"),
    (["capture", "refund"], "capture"),
    (["capture", "refund"], "void"),
    (["void"], "refund"),
])
def test_invalid_transitions(agent, setup, action):
    payment_id = authorize(agent).payment_id
    for step in setup:
        getattr(agent, step)(payment_id)
    before = agent.get(payment_id)
    with pytest.raises(PaymentError, match="cannot"):
        getattr(agent, action)(payment_id)
    assert agent.get(payment_id) == before


def test_void_and_refund_are_idempotent(agent):
    voided = authorize(agent).payment_id
    assert agent.void(voided) == agent.void(voided)
    refunded = authorize(agent).payment_id
    agent.capture(refunded)
    assert agent.refund(refunded) == agent.refund(refunded)


@pytest.mark.parametrize("action", ["capture", "void", "refund", "get"])
def test_unknown_id(agent, action):
    with pytest.raises(PaymentError, match="unknown"):
        getattr(agent, action)("PAY-nope")


def test_forced_capture_failure_allows_void():
    agent = PaymentAgent(fail_capture=True)
    payment_id = authorize(agent).payment_id
    with pytest.raises(PaymentError, match="simulated"):
        agent.capture(payment_id)
    assert agent.get(payment_id).status == PaymentStatus.AUTHORIZED
    assert agent.void(payment_id).status == PaymentStatus.VOIDED


def test_returned_payments_are_copies(agent):
    payment = authorize(agent)
    payment.status = PaymentStatus.CAPTURED
    assert agent.get(payment.payment_id).status == PaymentStatus.AUTHORIZED
