"""Shared contract for the travel-booking multi-agent system.

Every specialist agent (flight, hotel, car rental, payment) codes against these types
only, so they can be built in parallel and plugged into the orchestrator.

Money is always Decimal + ISO 4217 currency; dates are datetime.date (ISO 8601).
All services are in-memory mocks: no real bookings or payments are made.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Protocol


class BookingError(Exception):
    """A specialist could not complete a booking (sold out, invalid input...)."""


class PaymentError(Exception):
    """Payment authorisation, capture or refund failed."""


@dataclass(frozen=True)
class TripRequest:
    traveller_name: str
    origin: str            # IATA city/airport code, e.g. "BOM"
    destination: str       # e.g. "GOA"
    depart_date: date
    return_date: date
    travellers: int = 1
    budget: Decimal = Decimal("0")   # 0 = no limit
    currency: str = "INR"
    needs_hotel: bool = True
    needs_car: bool = False

    @property
    def nights(self) -> int:
        return (self.return_date - self.depart_date).days


@dataclass(frozen=True)
class Option:
    """One bookable offer returned by a specialist's search()."""
    option_id: str
    kind: str              # "flight" | "hotel" | "car"
    description: str
    price: Decimal         # total price for the whole trip and all travellers
    currency: str


@dataclass(frozen=True)
class Booking:
    booking_id: str
    option: Option
    traveller_name: str


class PaymentStatus(str, Enum):
    AUTHORIZED = "authorized"
    CAPTURED = "captured"
    REFUNDED = "refunded"
    VOIDED = "voided"


@dataclass
class Payment:
    payment_id: str
    amount: Decimal
    currency: str
    status: PaymentStatus


class SpecialistAgent(Protocol):
    """Interface for flight, hotel and car-rental agents."""
    kind: str

    def search(self, request: TripRequest) -> list[Option]:
        """Return offers sorted by price ascending; [] if none available."""

    def book(self, option: Option, request: TripRequest) -> Booking:
        """Book the option; raise BookingError if it can't be booked."""

    def cancel(self, booking_id: str) -> None:
        """Cancel a booking made by this agent (idempotent)."""


class PaymentAgentProtocol(Protocol):
    def authorize(self, amount: Decimal, currency: str, card_token: str) -> Payment: ...
    def capture(self, payment_id: str) -> Payment: ...
    def void(self, payment_id: str) -> Payment: ...     # release an uncaptured hold
    def refund(self, payment_id: str) -> Payment: ...   # return a captured payment


@dataclass
class Itinerary:
    request: TripRequest
    bookings: list[Booking] = field(default_factory=list)
    payment: Payment | None = None
    status: str = "pending"          # "confirmed" | "failed"
    failure_reason: str | None = None

    @property
    def total(self) -> Decimal:
        return sum((b.option.price for b in self.bookings), Decimal("0"))
