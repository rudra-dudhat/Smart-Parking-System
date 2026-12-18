import csv
import math
import os
from datetime import datetime, timedelta

import fuzzy_logic
import schedule

VEHICLE_RANK = {"Motorcycle": 1, "Hatchback": 2, "Sedan": 3, "SUV": 4}
VEHICLE_TYPES = list(VEHICLE_RANK)

MAX_DURATION_HOURS = 24.0
MAX_MINUTES_LEFT = 1440

CSV_COLUMNS = [
    "slot_id", "row", "column", "vehicle_type_supported", "minutes_left",
    "ev_available", "accessible", "distance", "congestion",
]

DEFAULT_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "data", "parking_slots.csv")


def _canonical_vehicle(text):
    for name in VEHICLE_TYPES:
        if name.lower() == str(text).strip().lower():
            return name
    return None


def _parse_number(value, column, line_no, low, high):
    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"CSV line {line_no}: '{column}' must be a number, got '{value}'.")
    if not math.isfinite(number):
        raise ValueError(f"CSV line {line_no}: '{column}' must be a finite number.")
    if number < low or number > high:
        raise ValueError(f"CSV line {line_no}: '{column}' = {number:g} is outside {low:g}-{high:g}.")
    return number


def _parse_whole(value, column, line_no, low, high):
    number = _parse_number(value, column, line_no, low, high)
    if number != int(number):
        raise ValueError(f"CSV line {line_no}: '{column}' must be a whole number, got '{value}'.")
    return int(number)


def _parse_flag(value, column, line_no):
    if value not in ("0", "1"):
        raise ValueError(f"CSV line {line_no}: '{column}' must be 0 or 1, got '{value}'.")
    return value == "1"


def parse_slot_row(row, line_no):
    for column in CSV_COLUMNS:
        value = row.get(column)
        if value is None or str(value).strip() == "":
            raise ValueError(f"CSV line {line_no}: missing value in column '{column}'.")
    row = {column: str(row[column]).strip() for column in CSV_COLUMNS}

    vehicle = _canonical_vehicle(row["vehicle_type_supported"])
    if vehicle is None:
        raise ValueError(f"CSV line {line_no}: unknown vehicle type "
                         f"'{row['vehicle_type_supported']}'. Allowed: {', '.join(VEHICLE_TYPES)}.")

    return {
        "slot_id": row["slot_id"],
        "row": _parse_whole(row["row"], "row", line_no, 1, 1000),
        "column": _parse_whole(row["column"], "column", line_no, 1, 1000),
        "vehicle_type_supported": vehicle,
        "minutes_left": _parse_whole(row["minutes_left"], "minutes_left", line_no, 0, MAX_MINUTES_LEFT),
        "ev_available": _parse_flag(row["ev_available"], "ev_available", line_no),
        "accessible": _parse_flag(row["accessible"], "accessible", line_no),
        "distance": _parse_number(row["distance"], "distance", line_no, 0, fuzzy_logic.DISTANCE_MAX),
        "congestion": _parse_number(row["congestion"], "congestion", line_no, 0, fuzzy_logic.CONGESTION_MAX),
    }


def load_slots(csv_path=DEFAULT_CSV):
    if not os.path.isfile(csv_path):
        raise ValueError(f"Parking data file not found: {csv_path}")

    try:
        with open(csv_path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise ValueError("Parking data file is empty.")
            missing = [c for c in CSV_COLUMNS if c not in reader.fieldnames]
            if missing:
                raise ValueError(f"Parking data file is missing column(s): {', '.join(missing)}.")

            slots, seen_ids, seen_positions = [], set(), set()
            for line_no, row in enumerate(reader, start=2):
                slot = parse_slot_row(row, line_no)
                if slot["slot_id"] in seen_ids:
                    raise ValueError(f"CSV line {line_no}: duplicate slot_id '{slot['slot_id']}'.")
                position = (slot["row"], slot["column"])
                if position in seen_positions:
                    raise ValueError(f"CSV line {line_no}: row {position[0]}, column {position[1]} "
                                     f"is already used by another slot.")
                seen_ids.add(slot["slot_id"])
                seen_positions.add(position)
                slots.append(slot)
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise ValueError(f"Could not read the parking data file: {error}")

    if not slots:
        raise ValueError("Parking data file contains no parking slots.")
    return slots


def validate_request(vehicle_type, duration, ev_required=False, accessible_required=False,
                     arrival_text="", day="Today", now=None):
    if vehicle_type is None or str(vehicle_type).strip() == "":
        raise ValueError("Please select a vehicle type.")
    vehicle = _canonical_vehicle(vehicle_type)
    if vehicle is None:
        raise ValueError(f"Invalid vehicle type '{vehicle_type}'. Choose one of: {', '.join(VEHICLE_TYPES)}.")

    if duration is None or str(duration).strip() == "":
        raise ValueError("Please enter the parking duration in hours.")
    duration_text = str(duration).strip()
    try:
        if "_" in duration_text:
            raise ValueError
        hours = float(duration_text)
    except ValueError:
        raise ValueError("Duration must be a number of hours (for example 2 or 1.5).")
    if not math.isfinite(hours):
        raise ValueError("Duration must be a finite number of hours.")
    if hours < 0:
        raise ValueError("Duration cannot be negative.")
    if hours == 0:
        raise ValueError("Duration must be greater than 0 hours.")
    if hours > MAX_DURATION_HOURS:
        raise ValueError(f"Duration cannot exceed {MAX_DURATION_HOURS:g} hours.")
    minutes = round(hours * 60)
    if minutes < 1:
        raise ValueError("Duration must be at least 1 minute (about 0.02 hours).")

    current = schedule.floor_minute(now if now is not None else datetime.now())
    arrival = schedule.parse_arrival(arrival_text, day, current)

    return {"vehicle_type": vehicle, "duration": minutes / 60,
            "ev_required": bool(ev_required), "accessible_required": bool(accessible_required),
            "arrival": arrival, "leave": arrival + timedelta(minutes=minutes), "now": current}


def vehicle_fits(vehicle_type, slot):
    return VEHICLE_RANK[vehicle_type] <= VEHICLE_RANK[slot["vehicle_type_supported"]]


def busy_reason(bookings, slot_id, request, conflict):
    arrival = request["arrival"]
    if conflict["start"] <= arrival:
        until = schedule.busy_until(bookings, slot_id, arrival)
        return f"Occupied until {schedule.format_time(until, arrival)}"
    return f"Booked from {schedule.format_time(conflict['start'], arrival)}, before your stay ends"


def check_slot(slot, request, bookings):
    conflict = schedule.find_conflict(bookings, slot["slot_id"], request["arrival"], request["leave"])
    if conflict is not None:
        return False, busy_reason(bookings, slot["slot_id"], request, conflict)
    if not vehicle_fits(request["vehicle_type"], slot):
        return False, (f"{request['vehicle_type']} does not fit "
                       f"(slot supports up to {slot['vehicle_type_supported']})")
    if request["ev_required"] and not slot["ev_available"]:
        return False, "No EV charger"
    if request["accessible_required"] and not slot["accessible"]:
        return False, "Not an accessible slot"
    return True, "Valid"


def filter_slots(slots, request, bookings):
    valid, rejected = [], []
    for slot in slots:
        ok, reason = check_slot(slot, request, bookings)
        if ok:
            valid.append(slot)
        else:
            rejected.append((slot, reason))
    return valid, rejected


def score_valid_slots(valid_slots, duration):
    scored = []
    for slot in valid_slots:
        item = dict(slot)
        item["score"] = fuzzy_logic.suitability_score(slot["distance"], duration, slot["congestion"])
        scored.append(item)
    return scored


def rank_slots(scored):
    return sorted(scored, key=lambda s: (-round(s["score"], 9), s["distance"], s["slot_id"]))


def make_reasons(slot, request, explain):
    d_label = fuzzy_logic.dominant_label(explain["memberships"]["distance"])
    c_label = fuzzy_logic.dominant_label(explain["memberships"]["congestion"])
    t_label = fuzzy_logic.dominant_label(explain["memberships"]["duration"])
    arrival, leave = request["arrival"], request["leave"]
    reasons = [
        f"{d_label} distance ({slot['distance']:g} m)",
        f"{c_label} congestion ({slot['congestion']:g}%)",
        f"{t_label} stay ({request['duration']:g} h)",
        f"Free for the whole stay ({schedule.format_time(arrival, arrival)} - "
        f"{schedule.format_time(leave, arrival)})",
        f"Suitable for vehicle ({request['vehicle_type']}; slot supports up to "
        f"{slot['vehicle_type_supported']})",
    ]
    if request["ev_required"]:
        reasons.append("Meets EV requirement")
    if request["accessible_required"]:
        reasons.append("Meets accessibility requirement")
    return reasons


def explain_no_valid_slots(slots, request, bookings):
    free = [s for s in slots
            if schedule.find_conflict(bookings, s["slot_id"], request["arrival"], request["leave"]) is None]
    if not free:
        return "All parking slots are occupied or booked during the requested time."
    fitting = [s for s in free if vehicle_fits(request["vehicle_type"], s)]
    if not fitting:
        return f"No slot free at that time is large enough for a {request['vehicle_type']}."
    if request["ev_required"] and not any(s["ev_available"] for s in fitting):
        return "No free compatible slot has an EV charger."
    if request["accessible_required"] and not any(s["accessible"] for s in fitting):
        return "No free compatible slot is accessible."
    return "No free slot meets the combination of EV and accessibility requirements."


def recommend(slots, request, bookings):
    valid, rejected = filter_slots(slots, request, bookings)
    result = {"request": request, "valid_count": len(valid), "rejected": rejected,
              "ranked": [], "best": None, "alternatives": [], "reasons": [],
              "explain": None, "message": ""}
    if not valid:
        result["message"] = explain_no_valid_slots(slots, request, bookings)
        return result

    ranked = rank_slots(score_valid_slots(valid, request["duration"]))
    best = ranked[0]
    explain = fuzzy_logic.explain_score(best["distance"], request["duration"], best["congestion"])
    result.update(ranked=ranked, best=best, alternatives=ranked[1:], explain=explain,
                  reasons=make_reasons(best, request, explain),
                  message=f"Recommended slot {best['slot_id']}.")
    return result


def book_slot(slots, bookings, request, slot_id, now):
    slot = next((s for s in slots if s["slot_id"] == slot_id), None)
    if slot is None:
        raise ValueError(f"Slot {slot_id} does not exist.")
    ok, reason = check_slot(slot, request, bookings)
    if not ok:
        raise ValueError(f"Slot {slot_id} cannot be booked: {reason}.")
    return schedule.add_booking(bookings, slot_id, request["arrival"], request["leave"],
                                request["vehicle_type"], now)


def nearest_valid_slot(valid_slots):
    if not valid_slots:
        return None
    return min(valid_slots, key=lambda s: (s["distance"], s["slot_id"]))


def compare_methods(slots, request, bookings, result=None):
    if result is None:
        result = recommend(slots, request, bookings)
    if result["best"] is None:
        return {"baseline": None, "fuzzy": None, "same": None,
                "explanation": "No valid slot, so there is nothing to compare."}

    fuzzy_pick = result["best"]
    base = nearest_valid_slot(result["ranked"])
    same = base["slot_id"] == fuzzy_pick["slot_id"]

    if same:
        text = (f"Both methods choose {fuzzy_pick['slot_id']}: the closest valid slot also has "
                f"the best fuzzy score, so distance alone gave the same answer here.")
    else:
        gap = fuzzy_pick["distance"] - base["distance"]
        where = f"{gap:g} m farther away" if gap > 0 else "at the same distance"
        text = (f"Nearest-valid picks {base['slot_id']} ({base['distance']:g} m, congestion "
                f"{base['congestion']:g}%, fuzzy score {base['score']:.1f}). Fuzzy picks "
                f"{fuzzy_pick['slot_id']} ({fuzzy_pick['distance']:g} m, congestion "
                f"{fuzzy_pick['congestion']:g}%, score {fuzzy_pick['score']:.1f}), {where}. "
                f"The fuzzy system weighs distance, duration and congestion together, so a "
                f"slightly farther but less congested slot can score higher. This depends on "
                f"the rule base and does not mean the fuzzy choice is always better.")
    return {"baseline": base, "fuzzy": fuzzy_pick, "same": same, "explanation": text}
