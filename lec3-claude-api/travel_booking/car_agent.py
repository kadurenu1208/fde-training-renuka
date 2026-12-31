"""Car rental specialist agent backed by an in-memory mock inventory.

No network, no randomness in prices, no LLM calls: searches are deterministic.
`request.destination` is matched against the inventory's city codes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from decimal import Decimal

from .models import Booking, BookingError, Option, TripRequest


@dataclass
class Car:
    car_id: str            # unique across all cities
    vendor: str
    car_class: str         # "hatchback" | "sedan" | "SUV"
    seats: int
    daily_rate: Decimal    # INR
    units: int             # units currently available


_CITIES = ("BOM", "DEL", "BLR", "GOA", "MAA")
# (vendor, class, seats, daily rate, units), stocked identically in every city
_FLEET = (
    ("Zoomcar", "hatchback", 5, "1500", 3),
    ("Revv", "sedan", 5, "2200", 2),
    ("Avis", "SUV", 7, "3800", 1),
)


def _default_inventory() -> dict[str, list[Car]]:
    return {
        city: [
            Car(f"{city}-{cls}", vendor, cls, seats, Decimal(rate), units)
            for vendor, cls, seats, rate, units in _FLEET
        ]
        for city in _CITIES
    }


def _rental_days(request: TripRequest) -> int:
    if request.return_date < request.depart_date:
        raise BookingError("return_date is before depart_date")
    if request.travellers < 1:
        raise BookingError("travellers must be at least 1")
    return max(request.nights, 1)


class CarRentalAgent:
    """SpecialistAgent for rental cars."""

    kind = "car"

    def __init__(self, inventory: dict[str, list[Car]] | None = None) -> None:
        source = _default_inventory() if inventory is None else inventory
        # Copy so bookings never mutate the caller's objects.
        self._inventory = {city: [replace(c) for c in cars] for city, cars in source.items()}
        self._cars = {c.car_id: c for cars in self._inventory.values() for c in cars}
        self._bookings: dict[str, str] = {}  # booking_id -> car_id

    def search(self, request: TripRequest) -> list[Option]:
        days = _rental_days(request)
        options = [
            self._option(car, days)
            for car in self._inventory.get(request.destination, [])
            if car.seats >= request.travellers and car.units > 0
        ]
        return sorted(options, key=lambda o: o.price)

    def book(self, option: Option, request: TripRequest) -> Booking:
        days = _rental_days(request)
        car = self._cars.get(option.option_id)
        if (
            option.kind != self.kind
            or car is None
            or car not in self._inventory.get(request.destination, [])
            or car.seats < request.travellers
        ):
            raise BookingError(f"unknown car option for this trip: {option.option_id}")
        if car.units <= 0:
            raise BookingError(f"sold out: {option.option_id}")
        car.units -= 1
        booking_id = f"CR-{uuid.uuid4().hex[:8]}"
        self._bookings[booking_id] = car.car_id
        # Price is recomputed here so a stale or edited option cannot set it.
        return Booking(booking_id, self._option(car, days), request.traveller_name)

    def cancel(self, booking_id: str) -> None:
        car_id = self._bookings.pop(booking_id, None)
        if car_id is not None:
            self._cars[car_id].units += 1

    def _option(self, car: Car, days: int) -> Option:
        return Option(
            option_id=car.car_id,
            kind=self.kind,
            description=f"{car.vendor} {car.car_class}, {car.seats} seats, {days} day(s)",
            price=car.daily_rate * days,
            currency="INR",
        )
