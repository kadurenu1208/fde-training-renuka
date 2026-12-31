"""Run the travel-booking multi-agent demo: one happy path and three failure scenarios."""
from datetime import date
from decimal import Decimal

from travel_booking.models import TripRequest
from travel_booking.orchestrator import TravelOrchestrator
from travel_booking.payment_agent import PaymentAgent

base = dict(traveller_name="Asha", origin="BOM", destination="GOA",
            depart_date=date(2027, 2, 10), return_date=date(2027, 2, 13), travellers=2)

scenarios = [
    ("Happy path: flight + hotel + car", TripRequest(**base, needs_car=True), "tok_ok", PaymentAgent()),
    ("Over budget", TripRequest(**base, budget=Decimal("5000")), "tok_ok", PaymentAgent()),
    ("Card declined", TripRequest(**base), "tok_declined", PaymentAgent()),
    ("Payment capture fails -> rollback", TripRequest(**base), "tok_ok", PaymentAgent(fail_capture=True)),
]

for title, request, card, payment in scenarios:
    orch = TravelOrchestrator(payment=payment)
    itinerary = orch.book_trip(request, card)
    print(f"\n=== {title} -> {itinerary.status.upper()} ===")
    for line in orch.trace:
        print("  " + line)
