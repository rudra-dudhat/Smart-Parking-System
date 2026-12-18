import math
import re
from datetime import timedelta

DAY_CHOICES = ["Today", "Tomorrow"]
MAX_SKIP_MINUTES = 1440
TIME_PATTERN = re.compile(r"^([0-9]{1,2}):([0-9]{2})$")
OTHER_CAR = "Other car"


def floor_minute(moment):
    return moment.replace(second=0, microsecond=0)


def format_time(moment, reference):
    if moment.date() == reference.date():
        return moment.strftime("%H:%M")
    return moment.strftime("%d %b %H:%M")


def format_short(moment, reference):
    days = (moment.date() - reference.date()).days
    text = moment.strftime("%H:%M")
    if days > 0:
        return f"{text}+{days}d"
    return text


def parse_arrival(time_text, day, now):
    now = floor_minute(now)
    text = "" if time_text is None else str(time_text).strip().lower()
    day_text = "" if day is None else str(day).strip().capitalize()
    if day_text == "":
        day_text = "Today"
    if day_text not in DAY_CHOICES:
        raise ValueError("Day must be Today or Tomorrow.")

    if text in ("", "now"):
        if day_text == "Tomorrow":
            raise ValueError("Enter an arrival time (HH:MM) for tomorrow.")
        return now

    match = TIME_PATTERN.match(text)
    if match is None:
        raise ValueError("Arrival time must be in 24-hour HH:MM format, for example 14:30 "
                         "(leave it empty for now).")
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        raise ValueError("Arrival time must be between 00:00 and 23:59.")

    arrival = now.replace(hour=hour, minute=minute)
    if day_text == "Tomorrow":
        arrival += timedelta(days=1)
    if arrival < now:
        raise ValueError(f"Arrival time {hour:02d}:{minute:02d} has already passed "
                         f"(current time is {now:%H:%M}). Choose a later time or 'Tomorrow'.")
    return arrival


def parse_skip_minutes(value):
    message = f"Skip-ahead time must be a whole number of minutes (1-{MAX_SKIP_MINUTES})."
    if value is None or str(value).strip() == "":
        raise ValueError("Enter the number of minutes to skip ahead.")
    skip_text = str(value).strip()
    try:
        if "_" in skip_text:
            raise ValueError
        number = float(skip_text)
    except ValueError:
        raise ValueError(message)
    if not math.isfinite(number) or number != int(number):
        raise ValueError(message)
    minutes = int(number)
    if minutes < 1 or minutes > MAX_SKIP_MINUTES:
        raise ValueError(message)
    return minutes


def new_booking(start, end, vehicle, mine=False):
    return {"start": start, "end": end, "vehicle": vehicle, "mine": mine}


def initial_bookings(slots, now):
    now = floor_minute(now)
    bookings = {slot["slot_id"]: [] for slot in slots}
    for slot in slots:
        if slot["minutes_left"] > 0:
            end = now + timedelta(minutes=slot["minutes_left"])
            bookings[slot["slot_id"]].append(new_booking(now, end, OTHER_CAR))
    return bookings


def overlaps(booking, start, end):
    return booking["start"] < end and start < booking["end"]


def find_conflict(bookings, slot_id, start, end):
    conflicts = [b for b in bookings.get(slot_id, []) if overlaps(b, start, end)]
    if not conflicts:
        return None
    return min(conflicts, key=lambda b: b["start"])


def busy_until(bookings, slot_id, moment):
    items = sorted(bookings.get(slot_id, []), key=lambda b: b["start"])
    end = None
    for booking in items:
        if end is None:
            if booking["start"] <= moment < booking["end"]:
                end = booking["end"]
        elif booking["start"] <= end < booking["end"]:
            end = booking["end"]
    return end


def slot_status(bookings, slot_id, now):
    items = sorted(bookings.get(slot_id, []), key=lambda b: b["start"])
    current = next((b for b in items if b["start"] <= now < b["end"]), None)
    if current is None:
        upcoming = [b for b in items if b["start"] > now]
        return {"occupied": False, "until": None, "vehicle": None, "mine": False,
                "next_start": upcoming[0]["start"] if upcoming else None}
    return {"occupied": True, "until": busy_until(bookings, slot_id, now),
            "vehicle": current["vehicle"], "mine": current["mine"], "next_start": None}


def add_booking(bookings, slot_id, start, end, vehicle, now):
    if slot_id not in bookings:
        raise ValueError(f"Slot {slot_id} does not exist.")
    if end <= start:
        raise ValueError("The parking end time must be after the start time.")
    if end <= now:
        raise ValueError("That parking time has already passed. Please search again.")
    if find_conflict(bookings, slot_id, start, end) is not None:
        raise ValueError(f"Slot {slot_id} is no longer free for that time. Please search again.")
    booking = new_booking(start, end, vehicle, mine=True)
    bookings[slot_id].append(booking)
    bookings[slot_id].sort(key=lambda b: b["start"])
    return booking


def release_booking(bookings, slot_id, now):
    if slot_id not in bookings:
        raise ValueError(f"Slot {slot_id} does not exist.")
    own = [b for b in bookings[slot_id] if b["mine"] and b["end"] > now]
    if not own:
        if any(b["start"] <= now < b["end"] for b in bookings[slot_id]):
            raise ValueError(f"Slot {slot_id} is used by another car. "
                             f"Only your own bookings can be released.")
        raise ValueError(f"You have no booking on slot {slot_id} to release.")
    active = [b for b in own if b["start"] <= now]
    chosen = active[0] if active else min(own, key=lambda b: b["start"])
    bookings[slot_id].remove(chosen)
    return chosen


def prune_finished(bookings, now):
    for slot_id in bookings:
        bookings[slot_id] = [b for b in bookings[slot_id] if b["end"] > now]
