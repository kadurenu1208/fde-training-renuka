"""Flight specialist agent: an in-memory, deterministic mock of round-trip flights.

Inventory is keyed by (origin, destination) city code. Each entry has a per-person
round-trip base fare in INR and a limited seat count. Dates do not affect fares or
availability. No network calls, randomness in prices or LLM calls; no real bookings.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from decimal import Decimal

from travel_booking.models import Booking, BookingError, Option, TripRequest


@dataclass
class Flight:
    """One airline's round-trip offer on a route."""

    flight_id: str
    airline: str
    fare: Decimal          # per person, round trip, INR
    seats: int


Inventory = dict[tuple[str, str], list[Flight]]

_ROUTES: dict[tuple[str, str], list[tuple[str, int, int]]] = {
    ("BOM", "GOA"): [("IndiGo", 5200, 9), ("Air India", 6800, 6), ("Akasa Air", 4900, 4)],
    ("BOM", "DEL"): [("IndiGo", 9400, 12), ("Air India", 11200, 8), ("SpiceJet", 8900, 5)],
    ("BOM", "BLR"): [("IndiGo", 7100, 10), ("Akasa Air", 6600, 6), ("Air India", 8300, 7)],
    ("DEL", "GOA"): [("IndiGo", 11800, 8), ("Air India", 13500, 6), ("SpiceJet", 10900, 3)],
    ("DEL", "BLR"): [("IndiGo", 12100, 9), ("Air India", 13900, 7)],
    ("BLR", "GOA"): [("IndiGo", 4600, 8), ("Akasa Air", 4300, 5)],
    ("MAA", "DEL"): [("IndiGo", 11500, 9), ("Air India", 12800, 6)],
}


def default_inventory() -> Inventory:
    """Build a fresh inventory covering each listed route in both directions."""
    inventory: Inventory = {}
    for (a, b), offers in _ROUTES.items():
        for origin, destination in ((a, b), (b, a)):
            inventory[origin, destination] = [
                Flight(f"{origin}-{destination}-{airline.replace(' ', '')}", airline, Decimal(fare), seats)
                for airline, fare, seats in offers
            ]
    return inventory


class FlightAgent:
    """SpecialistAgent for round-trip flights."""

    kind = "flight"

    def __init__(self, inventory: Inventory | None = None) -> None:
        source = default_inventory() if inventory is None else inventory
        # Copy so that bookings never mutate the caller's objects.
        self._inventory: Inventory = {route: [replace(f) for f in flights] for route, flights in source.items()}
        self._bookings: dict[str, tuple[Flight, int]] = {}

    def seats_left(self, option_id: str) -> int:
        """Remaining seats for an option id; 0 if unknown."""
        flight = self._find(option_id)
        return flight.seats if flight else 0

    def search(self, request: TripRequest) -> list[Option]:
        """Return offers with enough seats, cheapest first; [] if none."""
        self._validate(request)
        flights = self._inventory.get((request.origin, request.destination), [])
        options = [self._option(f, request) for f in flights if f.seats >= request.travellers]
        return sorted(options, key=lambda o: (o.price, o.option_id))

    def book(self, option: Option, request: TripRequest) -> Booking:
        """Reserve one seat per traveller; raise BookingError if not possible."""
        self._validate(request)
        flight = self._find(option.option_id)
        route = f"{request.origin}-{request.destination}-"
        if option.kind != self.kind or flight is None or not option.option_id.startswith(route):
            raise BookingError(f"Unknown flight option for this trip: {option.option_id}")
        if flight.seats < request.travellers:
            raise BookingError(f"Only {flight.seats} seat(s) left on {option.option_id}")
        offer = self._option(flight, request)
        if option.price != offer.price or option.currency != offer.currency:
            raise BookingError(f"Stale or altered price for {option.option_id}")
        flight.seats -= request.travellers
        booking_id = f"FL-{uuid.uuid4().hex[:8]}"
        self._bookings[booking_id] = (flight, request.travellers)
        return Booking(booking_id, offer, request.traveller_name)

    def cancel(self, booking_id: str) -> None:
        """Release the seats; unknown or already cancelled ids are ignored."""
        booking = self._bookings.pop(booking_id, None)
        if booking:
            flight, seats = booking
            flight.seats += seats

    def _find(self, option_id: str) -> Flight | None:
        return next((f for flights in self._inventory.values() for f in flights if f.flight_id == option_id), None)

    def _option(self, flight: Flight, request: TripRequest) -> Option:
        description = f"{flight.airline} round trip {request.origin}-{request.destination}"
        return Option(flight.flight_id, self.kind, description, flight.fare * request.travellers, "INR")

    @staticmethod
    def _validate(request: TripRequest) -> None:
        if request.return_date < request.depart_date:
            raise BookingError("return_date is before depart_date")
        if request.travellers < 1:
            raise BookingError("travellers must be at least 1")
