"""Hotel specialist agent backed by a deterministic in-memory mock inventory.

Assumes two travellers share a room. No network calls and no real bookings.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from decimal import Decimal

from travel_booking.models import Booking, BookingError, Option, TripRequest


@dataclass
class Hotel:
    """A mock hotel; rooms_available is not tracked per date."""

    hotel_id: str
    name: str
    stars: int
    nightly_rate: Decimal  # INR per room per night
    rooms_available: int


DEFAULT_INVENTORY: dict[str, list[Hotel]] = {
    "BOM": [
        Hotel("BOM-1", "Harbour View Residency", 3, Decimal("3800"), 8),
        Hotel("BOM-2", "Marine Crown", 5, Decimal("11500"), 4),
    ],
    "DEL": [
        Hotel("DEL-1", "Connaught Inn", 3, Decimal("3200"), 10),
        Hotel("DEL-2", "Lutyens Grand", 5, Decimal("9800"), 5),
    ],
    "BLR": [
        Hotel("BLR-1", "Indiranagar Suites", 4, Decimal("4600"), 6),
        Hotel("BLR-2", "Garden City Lodge", 2, Decimal("2100"), 12),
    ],
    "GOA": [
        Hotel("GOA-1", "Palm Shore Resort", 4, Decimal("5500"), 6),
        Hotel("GOA-2", "Baga Beach Stay", 2, Decimal("1900"), 10),
        Hotel("GOA-3", "Casa Azul Palace", 5, Decimal("12500"), 3),
    ],
    "MAA": [
        Hotel("MAA-1", "Marina Comfort", 3, Decimal("2900"), 9),
        Hotel("MAA-2", "Coromandel Regency", 4, Decimal("5200"), 5),
    ],
}


def rooms_needed(travellers: int) -> int:
    """Rooms required at two travellers per room, rounded up."""
    return (travellers + 1) // 2


class HotelAgent:
    """SpecialistAgent for hotels."""

    kind = "hotel"

    def __init__(self, inventory: dict[str, list[Hotel]] | None = None) -> None:
        source = DEFAULT_INVENTORY if inventory is None else inventory
        # Copy so that bookings never mutate the caller's or the default inventory.
        self._inventory = {city: [replace(h) for h in hotels] for city, hotels in source.items()}
        self._bookings: dict[str, tuple[Hotel, int]] = {}

    def search(self, request: TripRequest) -> list[Option]:
        """Return offers with enough rooms, cheapest first; [] if none."""
        self._validate(request)
        rooms = rooms_needed(request.travellers)
        options = [
            self._offer(hotel, request)
            for hotel in self._inventory.get(request.destination, [])
            if hotel.rooms_available >= rooms
        ]
        return sorted(options, key=lambda o: (o.price, o.option_id))

    def book(self, option: Option, request: TripRequest) -> Booking:
        """Reserve rooms for the option; raise BookingError if that is not possible."""
        self._validate(request)
        hotel = next(
            (h for h in self._inventory.get(request.destination, []) if self._option_id(h, request) == option.option_id),
            None,
        )
        if hotel is None or option.kind != self.kind:
            raise BookingError(f"Unknown hotel option: {option.option_id}")
        rooms = rooms_needed(request.travellers)
        if hotel.rooms_available < rooms:
            raise BookingError(f"Not enough rooms at {hotel.name}")
        hotel.rooms_available -= rooms
        booking_id = f"HT-{uuid.uuid4().hex[:8]}"
        self._bookings[booking_id] = (hotel, rooms)
        # Rebuild the offer so a caller-altered price or description is not trusted.
        return Booking(booking_id, self._offer(hotel, request), request.traveller_name)

    def cancel(self, booking_id: str) -> None:
        """Release the booked rooms; unknown or repeated ids are ignored."""
        entry = self._bookings.pop(booking_id, None)
        if entry is not None:
            hotel, rooms = entry
            hotel.rooms_available += rooms

    @staticmethod
    def _validate(request: TripRequest) -> None:
        if request.nights < 1:
            raise BookingError("A hotel stay needs at least one night")
        if request.travellers < 1:
            raise BookingError("At least one traveller is required")

    @staticmethod
    def _option_id(hotel: Hotel, request: TripRequest) -> str:
        # Encodes dates and party size so an offer cannot be booked for a different trip.
        return f"{hotel.hotel_id}:{request.depart_date}:{request.return_date}:{request.travellers}"

    def _offer(self, hotel: Hotel, request: TripRequest) -> Option:
        rooms = rooms_needed(request.travellers)
        return Option(
            option_id=self._option_id(hotel, request),
            kind=self.kind,
            description=f"{hotel.name} ({hotel.stars}-star), {rooms} room(s) x {request.nights} night(s)",
            price=hotel.nightly_rate * request.nights * rooms,
            currency="INR",
        )
