from datetime import date
from decimal import Decimal

import pytest

from travel_booking.car_agent import Car, CarRentalAgent
from travel_booking.models import BookingError, TripRequest


def trip(**overrides):
    values = dict(
        traveller_name="Asha",
        origin="BOM",
        destination="GOA",
        depart_date=date(2027, 2, 1),
        return_date=date(2027, 2, 4),
    )
    return TripRequest(**{**values, **overrides})


def one_car():
    return {"GOA": [Car("GOA-1", "Revv", "sedan", 5, Decimal("2000"), 1)]}


def test_search_sorted_and_priced():
    options = CarRentalAgent().search(trip())
    assert [o.price for o in options] == [Decimal("4500"), Decimal("6600"), Decimal("11400")]
    assert all(o.kind == "car" and o.currency == "INR" for o in options)


def test_seat_filter_for_large_group():
    options = CarRentalAgent().search(trip(travellers=6))
    assert [o.option_id for o in options] == ["GOA-SUV"]
    assert CarRentalAgent().search(trip(travellers=8)) == []


def test_same_day_trip_charged_one_day():
    options = CarRentalAgent().search(trip(return_date=date(2027, 2, 1)))
    assert options[0].price == Decimal("1500")


def test_unknown_city_returns_empty():
    assert CarRentalAgent().search(trip(destination="XXX")) == []


@pytest.mark.parametrize("bad", [{"return_date": date(2027, 1, 31)}, {"travellers": 0}])
def test_invalid_request_raises(bad):
    agent = CarRentalAgent(one_car())
    option = agent.search(trip())[0]
    with pytest.raises(BookingError):
        agent.search(trip(**bad))
    with pytest.raises(BookingError):
        agent.book(option, trip(**bad))


def test_booking_reduces_units():
    agent = CarRentalAgent()
    option = agent.search(trip())[1]  # sedan, 2 units
    first = agent.book(option, trip())
    second = agent.book(option, trip())
    assert first.booking_id.startswith("CR-")
    assert first.booking_id != second.booking_id
    assert first.traveller_name == "Asha"
    assert option.option_id not in [o.option_id for o in agent.search(trip())]


def test_sold_out_raises():
    agent = CarRentalAgent(one_car())
    option = agent.search(trip())[0]
    agent.book(option, trip())
    assert agent.search(trip()) == []
    with pytest.raises(BookingError):
        agent.book(option, trip())


def test_unknown_or_wrong_city_option_raises():
    agent = CarRentalAgent()
    option = agent.search(trip())[0]
    with pytest.raises(BookingError):
        agent.book(option, trip(destination="DEL"))


def test_cancel_restores_and_is_idempotent():
    inventory = one_car()
    agent = CarRentalAgent(inventory)
    option = agent.search(trip())[0]
    booking = agent.book(option, trip())
    agent.cancel(booking.booking_id)
    agent.cancel(booking.booking_id)
    agent.cancel("CR-unknown")
    agent.book(option, trip())
    with pytest.raises(BookingError):
        agent.book(option, trip())  # only one unit was restored
    assert inventory["GOA"][0].units == 1  # caller's inventory untouched
