"""Tests for the mock FlightAgent."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from travel_booking.flight_agent import Flight, FlightAgent
from travel_booking.models import BookingError, Option, TripRequest

REQUEST = TripRequest("Asha", "BOM", "GOA", date(2027, 3, 1), date(2027, 3, 5), travellers=2)


def small_agent(seats: int = 3) -> FlightAgent:
    return FlightAgent({("BOM", "GOA"): [Flight("BOM-GOA-X", "X Air", Decimal("1000"), seats)]})


def test_search_is_sorted_and_priced_for_all_travellers():
    options = FlightAgent().search(REQUEST)
    assert [o.price for o in options] == [Decimal("9800"), Decimal("10400"), Decimal("13600")]
    assert all(o.kind == "flight" and o.currency == "INR" for o in options)


def test_unknown_route_returns_empty():
    assert FlightAgent().search(replace(REQUEST, destination="XXX")) == []


def test_sold_out_flight_is_not_offered():
    assert small_agent(seats=1).search(REQUEST) == []


@pytest.mark.parametrize("changes", [{"return_date": date(2027, 2, 28)}, {"travellers": 0}])
def test_invalid_request_raises(changes):
    with pytest.raises(BookingError):
        FlightAgent().search(replace(REQUEST, **changes))


def test_booking_reduces_seats():
    agent = small_agent()
    booking = agent.book(agent.search(REQUEST)[0], REQUEST)
    assert booking.booking_id.startswith("FL-")
    assert booking.traveller_name == "Asha"
    assert agent.seats_left("BOM-GOA-X") == 1


def test_overbooking_raises_and_keeps_seats():
    agent = small_agent()
    option = agent.search(REQUEST)[0]
    agent.book(option, REQUEST)
    with pytest.raises(BookingError):
        agent.book(option, REQUEST)
    assert agent.seats_left("BOM-GOA-X") == 1


def test_unknown_or_altered_option_raises():
    agent = small_agent()
    option = agent.search(REQUEST)[0]
    for bad in (Option("nope", "flight", "?", Decimal("1"), "INR"), replace(option, price=Decimal("1"))):
        with pytest.raises(BookingError):
            agent.book(bad, REQUEST)
    assert agent.seats_left("BOM-GOA-X") == 3


def test_cancel_restores_seats_and_is_idempotent():
    agent = small_agent()
    booking = agent.book(agent.search(REQUEST)[0], REQUEST)
    agent.cancel(booking.booking_id)
    agent.cancel(booking.booking_id)
    agent.cancel("FL-unknown")
    assert agent.seats_left("BOM-GOA-X") == 3
