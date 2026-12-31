"""Tests for the mock hotel agent."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from travel_booking.hotel_agent import Hotel, HotelAgent
from travel_booking.models import BookingError, TripRequest


def trip(**changes) -> TripRequest:
    base = TripRequest("Asha", "BOM", "GOA", date(2027, 2, 1), date(2027, 2, 4), travellers=2)
    return replace(base, **changes)


def small_agent(rooms: int = 2) -> HotelAgent:
    return HotelAgent({"GOA": [Hotel("T-1", "Test Stay", 3, Decimal("1000"), rooms)]})


def test_search_sorted_and_priced_by_nights_and_rooms():
    options = HotelAgent().search(trip(travellers=4))
    prices = [o.price for o in options]
    assert prices == sorted(prices)
    assert prices[0] == Decimal("1900") * 3 * 2
    assert all(o.kind == "hotel" and o.currency == "INR" for o in options)
    assert all(isinstance(p, Decimal) for p in prices)


@pytest.mark.parametrize("travellers,rooms", [(1, 1), (2, 1), (3, 2), (5, 3)])
def test_room_rounding(travellers, rooms):
    option = small_agent(rooms=3).search(trip(travellers=travellers))[0]
    assert option.price == Decimal("1000") * 3 * rooms


def test_unknown_city_is_empty():
    assert HotelAgent().search(trip(destination="XYZ")) == []


@pytest.mark.parametrize("changes", [{"return_date": date(2027, 2, 1)}, {"travellers": 0}])
def test_invalid_request_raises(changes):
    with pytest.raises(BookingError):
        HotelAgent().search(trip(**changes))


def test_booking_reduces_rooms():
    agent = small_agent(rooms=1)
    request = trip()
    booking = agent.book(agent.search(request)[0], request)
    assert booking.booking_id.startswith("HT-")
    assert booking.traveller_name == "Asha"
    assert agent.search(request) == []


def test_overbooking_raises_and_ids_are_unique():
    agent = small_agent(rooms=2)
    request = trip()
    option = agent.search(request)[0]
    first, second = agent.book(option, request), agent.book(option, request)
    assert first.booking_id != second.booking_id
    with pytest.raises(BookingError):
        agent.book(option, request)


def test_unknown_or_mismatched_option_raises():
    agent = small_agent()
    option = agent.search(trip())[0]
    with pytest.raises(BookingError):
        agent.book(replace(option, option_id="nope"), trip())
    with pytest.raises(BookingError):
        agent.book(option, trip(return_date=date(2027, 2, 10)))


def test_cancel_restores_rooms_and_is_idempotent():
    agent = small_agent(rooms=1)
    request = trip()
    booking = agent.book(agent.search(request)[0], request)
    agent.cancel(booking.booking_id)
    agent.cancel(booking.booking_id)
    agent.cancel("HT-unknown")
    agent.book(agent.search(request)[0], request)
    assert agent.search(request) == []
