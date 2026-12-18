import sys
from datetime import datetime

import parking
import schedule

DEMO_NOW = datetime(2026, 9, 29, 10, 0)

DEMO_SCENARIOS = [
    ("Sedan, 1 hour, now", "Sedan", 1, False, False, ""),
    ("SUV, 6 hours, now", "SUV", 6, False, False, ""),
    ("Sedan, 2 hours, EV, now", "Sedan", 2, True, False, ""),
    ("SUV, 2 hours, EV, now", "SUV", 2, True, False, ""),
    ("Hatchback, 6 hours, accessible, now", "Hatchback", 6, False, True, ""),
    ("Motorcycle, 0.5 hour, now", "Motorcycle", 0.5, False, False, ""),
    ("SUV, 4 hours, EV + accessible, now (impossible)", "SUV", 4, True, True, ""),
    ("Sedan, 1 hour, arriving 12:00", "Sedan", 1, False, False, "12:00"),
]


def make_request(vehicle, hours, ev, accessible, arrival_text, now):
    return parking.validate_request(vehicle, hours, ev, accessible, arrival_text, "Today", now)


def print_scenario(slots, bookings, now, title, vehicle, hours, ev, accessible, arrival_text):
    print("=" * 74)
    print(f"SCENARIO: {title}")
    request = make_request(vehicle, hours, ev, accessible, arrival_text, now)
    arrival = request["arrival"]
    print(f"Stay: {schedule.format_time(arrival, now)} - {schedule.format_time(request['leave'], now)}")
    result = parking.recommend(slots, request, bookings)
    print(f"Valid slots: {result['valid_count']}   Rejected: {len(result['rejected'])}")

    if result["best"] is None:
        print(f"No slot available -> {result['message']}")
        return result

    best = result["best"]
    print(f"Fuzzy recommendation  : {best['slot_id']}  score {best['score']:.1f} / 100 "
          f"({best['distance']:g} m, congestion {best['congestion']:g}%)")
    print("Reasons               : " + "; ".join(result["reasons"]))
    alternatives = ", ".join(f"{s['slot_id']} ({s['score']:.1f})" for s in result["alternatives"][:5])
    print("Top alternatives      : " + (alternatives or "none"))

    comparison = parking.compare_methods(slots, request, bookings, result)
    base = comparison["baseline"]
    print(f"Nearest-valid baseline: {base['slot_id']}  ({base['distance']:g} m, "
          f"congestion {base['congestion']:g}%, fuzzy score {base['score']:.1f})")
    print("Comparison            : " + ("SAME pick." if comparison["same"] else "DIFFERENT pick."))
    return result


def print_time_demo(slots, bookings, now):
    print("=" * 74)
    print("TIME DEMO: occupied slots free themselves, and booking blocks a slot")
    print("=" * 74)

    request = make_request("Sedan", 1, False, False, "", now)
    first = parking.recommend(slots, request, bookings)["best"]
    print(f"10:00  Sedan (1 h) is recommended slot {first['slot_id']}.")

    booking = parking.book_slot(slots, bookings, request, first["slot_id"], now)
    print(f"10:00  Booked {first['slot_id']} from {booking['start']:%H:%M} to {booking['end']:%H:%M}.")

    second = parking.recommend(slots, make_request("Sedan", 1, False, False, "", now), bookings)["best"]
    print(f"10:00  Another Sedan (1 h) now gets slot {second['slot_id']} (booked slot is blocked).")

    later = make_request("Sedan", 1, False, False, "11:30", now)
    third = parking.recommend(slots, later, bookings)["best"]
    print(f"10:00  A Sedan arriving 11:30 (after the first car left at 11:00) gets slot "
          f"{third['slot_id']}.")

    clock = datetime(2026, 9, 29, 11, 30)
    schedule.prune_finished(bookings, clock)
    status = schedule.slot_status(bookings, first["slot_id"], clock)
    print(f"11:30  Slot {first['slot_id']} is now {'occupied' if status['occupied'] else 'free'} again.")
    print("=" * 74)


def run_cli():
    try:
        slots = parking.load_slots()
    except ValueError as error:
        print(f"ERROR: {error}")
        return 1
    bookings = schedule.initial_bookings(slots, DEMO_NOW)
    print(f"Smart Parking - Fuzzy Logic demo (simulated data, {len(slots)} slots, "
          f"clock {DEMO_NOW:%H:%M})")
    for title, vehicle, hours, ev, accessible, arrival_text in DEMO_SCENARIOS:
        print_scenario(slots, bookings, DEMO_NOW, title, vehicle, hours, ev, accessible, arrival_text)
    print_time_demo(slots, bookings, DEMO_NOW)
    return 0


def run_gui():
    try:
        from gui.parking_gui import start_gui
    except ImportError as error:
        print(f"Cannot start the GUI ({error}). Is tkinter installed? "
              f"You can still run:  python main.py --cli")
        return 1
    start_gui()
    return 0


def main(argv):
    if "--cli" in argv:
        return run_cli()
    return run_gui()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
