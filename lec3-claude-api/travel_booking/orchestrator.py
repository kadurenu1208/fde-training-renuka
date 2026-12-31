"""Orchestrator (planner) for the travel-booking multi-agent system.

Flow, following the multi-agent pattern from Sessions 3 and 5:
  1. Plan     - decide which specialist agents this trip needs.
  2. Search   - ask every needed specialist IN PARALLEL (thread pool).
  3. Select   - cheapest option per specialist; reject the trip if it breaks the budget.
  4. Pay      - authorise (hold) the total before booking anything.
  5. Book     - book each option; if any booking fails, run the saga rollback:
                cancel what was booked and void the payment hold.
  6. Capture  - take the money; if capture fails, roll back the same way.

The orchestrator owns the workflow; the specialists own their domain (SpecialistAgent).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from .car_agent import CarRentalAgent
from .flight_agent import FlightAgent
from .hotel_agent import HotelAgent
from .models import (
    Booking,
    BookingError,
    Itinerary,
    Option,
    PaymentAgentProtocol,
    PaymentError,
    SpecialistAgent,
    TripRequest,
)
from .payment_agent import PaymentAgent


class TravelOrchestrator:
    def __init__(
        self,
        flight: SpecialistAgent | None = None,
        hotel: SpecialistAgent | None = None,
        car: SpecialistAgent | None = None,
        payment: PaymentAgentProtocol | None = None,
    ) -> None:
        self.specialists: dict[str, SpecialistAgent] = {
            "flight": flight or FlightAgent(),
            "hotel": hotel or HotelAgent(),
            "car": car or CarRentalAgent(),
        }
        self.payment = payment or PaymentAgent()
        self.trace: list[str] = []  # human-readable log of what each agent did

    # 1. Plan ----------------------------------------------------------------
    def plan(self, request: TripRequest) -> list[str]:
        steps = ["flight"]
        if request.needs_hotel:
            steps.append("hotel")
        if request.needs_car:
            steps.append("car")
        self._log(f"planner: trip needs {', '.join(steps)}")
        return steps

    # 2. Search in parallel ---------------------------------------------------
    def search_all(self, request: TripRequest, kinds: list[str]) -> dict[str, list[Option]]:
        with ThreadPoolExecutor(max_workers=len(kinds)) as pool:
            futures = {k: pool.submit(self.specialists[k].search, request) for k in kinds}
            results = {k: f.result() for k, f in futures.items()}
        for k, opts in results.items():
            self._log(f"{k} agent: {len(opts)} option(s)")
        return results

    # Full workflow -------------------------------------------------------------
    def book_trip(self, request: TripRequest, card_token: str) -> Itinerary:
        self.trace = []
        itinerary = Itinerary(request=request)
        try:
            kinds = self.plan(request)
            results = self.search_all(request, kinds)
        except BookingError as exc:
            return self._fail(itinerary, f"invalid request: {exc}")

        # 3. Select
        missing = [k for k, opts in results.items() if not opts]
        if missing:
            return self._fail(itinerary, f"no availability for: {', '.join(missing)}")
        chosen = {k: opts[0] for k, opts in results.items()}
        total = sum((o.price for o in chosen.values()), Decimal("0"))
        self._log(f"planner: cheapest combination costs {request.currency} {total}")
        if request.budget and total > request.budget:
            return self._fail(itinerary, f"cheapest trip {total} exceeds budget {request.budget}")

        # 4. Authorise the payment before booking anything
        try:
            payment = self.payment.authorize(total, request.currency, card_token)
        except PaymentError as exc:
            return self._fail(itinerary, f"payment declined: {exc}")
        itinerary.payment = payment
        self._log(f"payment agent: authorised {payment.amount} ({payment.payment_id})")

        # 5. Book, rolling back on the first failure
        booked: list[Booking] = []
        for kind, option in chosen.items():
            try:
                booking = self.specialists[kind].book(option, request)
            except BookingError as exc:
                self._rollback(booked, payment.payment_id)
                return self._fail(itinerary, f"{kind} booking failed: {exc}")
            booked.append(booking)
            self._log(f"{kind} agent: booked {booking.booking_id} - {option.description}")

        # 6. Capture
        try:
            itinerary.payment = self.payment.capture(payment.payment_id)
        except PaymentError as exc:
            self._rollback(booked, payment.payment_id)
            return self._fail(itinerary, f"payment capture failed: {exc}")

        itinerary.bookings = booked
        itinerary.status = "confirmed"
        self._log(f"payment agent: captured {itinerary.payment.amount}; trip confirmed")
        return itinerary

    # Saga compensation ------------------------------------------------------------
    def _rollback(self, booked: list[Booking], payment_id: str) -> None:
        for booking in reversed(booked):
            self.specialists[booking.option.kind].cancel(booking.booking_id)
            self._log(f"rollback: cancelled {booking.booking_id}")
        self.payment.void(payment_id)
        self._log(f"rollback: voided payment {payment_id}")

    def _fail(self, itinerary: Itinerary, reason: str) -> Itinerary:
        itinerary.status = "failed"
        itinerary.failure_reason = reason
        self._log(f"FAILED: {reason}")
        return itinerary

    def _log(self, line: str) -> None:
        self.trace.append(line)
