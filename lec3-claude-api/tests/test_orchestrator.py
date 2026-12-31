"""End-to-end tests for the orchestrator, including saga rollback."""
from datetime import date
from decimal import Decimal

from travel_booking.flight_agent import FlightAgent
from travel_booking.hotel_agent import HotelAgent
from travel_booking.models import BookingError, PaymentStatus, TripRequest
from travel_booking.orchestrator import TravelOrchestrator
from travel_booking.payment_agent import PaymentAgent


def trip(**overrides):
    base = dict(traveller_name="Asha", origin="BOM", destination="GOA",
                depart_date=date(2027, 2, 10), return_date=date(2027, 2, 13), travellers=2)
    base.update(overrides)
    return TripRequest(**base)


class FailingHotel(HotelAgent):
    """Search works, but booking fails, to force a rollback after the flight is booked."""
    def book(self, option, request):
        raise BookingError("last room just sold")


def test_happy_path_books_everything_and_captures():
    orch = TravelOrchestrator()
    it = orch.book_trip(trip(needs_car=True), "tok_ok")
    assert it.status == "confirmed"
    assert [b.option.kind for b in it.bookings] == ["flight", "hotel", "car"]
    assert it.payment.status == PaymentStatus.CAPTURED
    assert it.payment.amount == it.total


def test_over_budget_fails_before_any_payment():
    it = TravelOrchestrator().book_trip(trip(budget=Decimal("1000")), "tok_ok")
    assert it.status == "failed" and "exceeds budget" in it.failure_reason
    assert it.payment is None


def test_card_declined_books_nothing():
    flights = FlightAgent()
    orch = TravelOrchestrator(flight=flights)
    option = flights.search(trip())[0]
    seats_before = flights.seats_left(option.option_id)
    it = orch.book_trip(trip(), "tok_declined")
    assert it.status == "failed" and "declined" in it.failure_reason
    assert flights.seats_left(option.option_id) == seats_before


def test_hotel_failure_cancels_flight_and_voids_payment():
    flights, payments = FlightAgent(), PaymentAgent()
    orch = TravelOrchestrator(flight=flights, hotel=FailingHotel(), payment=payments)
    option = flights.search(trip())[0]
    seats_before = flights.seats_left(option.option_id)
    it = orch.book_trip(trip(), "tok_ok")
    assert it.status == "failed" and "hotel booking failed" in it.failure_reason
    assert flights.seats_left(option.option_id) == seats_before          # flight seat released
    assert payments.get(it.payment.payment_id).status == PaymentStatus.VOIDED


def test_capture_failure_rolls_back_all_bookings():
    flights, payments = FlightAgent(), PaymentAgent(fail_capture=True)
    orch = TravelOrchestrator(flight=flights, payment=payments)
    option = flights.search(trip())[0]
    seats_before = flights.seats_left(option.option_id)
    it = orch.book_trip(trip(), "tok_ok")
    assert it.status == "failed" and "capture failed" in it.failure_reason
    assert flights.seats_left(option.option_id) == seats_before
    assert payments.get(it.payment.payment_id).status == PaymentStatus.VOIDED


def test_unknown_destination_reports_no_availability():
    it = TravelOrchestrator().book_trip(trip(destination="XYZ"), "tok_ok")
    assert it.status == "failed" and "no availability" in it.failure_reason
