import csv
import itertools
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import fuzzy_logic as fz
import parking as pk
import schedule as sc

NOW = datetime(2026, 9, 29, 10, 0)


def at(hour, minute=0):
    return NOW.replace(hour=hour, minute=minute)


def make_slot(slot_id="P01", vehicle="SUV", ev=False, acc=False,
              distance=20.0, congestion=20.0, row=1, column=1, minutes_left=0):
    return {"slot_id": slot_id, "row": row, "column": column,
            "vehicle_type_supported": vehicle, "minutes_left": minutes_left,
            "ev_available": ev, "accessible": acc,
            "distance": distance, "congestion": congestion}


def empty_bookings(slots):
    return {s["slot_id"]: [] for s in slots}


def occupy(bookings, slot_id, start, end, mine=False):
    bookings[slot_id].append(sc.new_booking(start, end, "Sedan" if mine else "Other car", mine))


def request(vehicle="Sedan", duration=2, ev=False, acc=False, arrival="", day="Today", now=NOW):
    return pk.validate_request(vehicle, duration, ev, acc, arrival, day, now)


def write_csv(rows, header=None):
    header = header or pk.CSV_COLUMNS
    handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
    writer = csv.writer(handle)
    writer.writerow(header)
    writer.writerows(rows)
    handle.close()
    return handle.name


GOOD_ROW = ["P01", "1", "1", "Sedan", "0", "1", "0", "20", "30"]


def independent_centroid(strengths):
    def vl(x):  return 1 if x <= 10 else (25 - x) / 15 if x < 25 else 0
    def lo(x):  return (x - 10) / 15 if 10 <= x <= 25 else (40 - x) / 15 if 25 < x <= 40 else 0
    def me(x):  return (x - 30) / 20 if 30 <= x <= 50 else (70 - x) / 20 if 50 < x <= 70 else 0
    def hi(x):  return (x - 60) / 15 if 60 <= x <= 75 else (90 - x) / 15 if 75 < x <= 90 else 0
    def vh(x):  return (x - 75) / 15 if 75 <= x < 90 else 1 if 90 <= x <= 100 else 0
    funcs = {"Very Low": vl, "Low": lo, "Medium": me, "High": hi, "Very High": vh}
    num = den = 0.0
    for x in range(101):
        mu = max(min(s, funcs[name](x)) for name, s in strengths.items())
        num += x * mu
        den += mu
    return num / den


class TestMembershipFunctions(unittest.TestCase):
    def test_trapezoid_all_boundary_points(self):
        self.assertEqual(fz.trapezoid(0, 0, 20, 40, 60), 0.0)
        self.assertEqual(fz.trapezoid(20, 0, 20, 40, 60), 1.0)
        self.assertEqual(fz.trapezoid(30, 0, 20, 40, 60), 1.0)
        self.assertEqual(fz.trapezoid(40, 0, 20, 40, 60), 1.0)
        self.assertEqual(fz.trapezoid(60, 0, 20, 40, 60), 0.0)
        self.assertAlmostEqual(fz.trapezoid(10, 0, 20, 40, 60), 0.5)
        self.assertAlmostEqual(fz.trapezoid(50, 0, 20, 40, 60), 0.5)

    def test_outside_support_is_zero(self):
        self.assertEqual(fz.trapezoid(-1, 0, 20, 40, 60), 0.0)
        self.assertEqual(fz.trapezoid(61, 0, 20, 40, 60), 0.0)

    def test_left_shoulder_no_division_by_zero(self):
        self.assertEqual(fz.trapezoid(0, 0, 0, 15, 40), 1.0)
        self.assertEqual(fz.trapezoid(15, 0, 0, 15, 40), 1.0)
        self.assertAlmostEqual(fz.trapezoid(27.5, 0, 0, 15, 40), 0.5)

    def test_right_shoulder_no_division_by_zero(self):
        self.assertEqual(fz.trapezoid(100, 60, 85, 100, 100), 1.0)
        self.assertEqual(fz.trapezoid(85, 60, 85, 100, 100), 1.0)
        self.assertAlmostEqual(fz.trapezoid(72.5, 60, 85, 100, 100), 0.5)

    def test_triangle_points(self):
        self.assertEqual(fz.triangle(20, 20, 50, 80), 0.0)
        self.assertAlmostEqual(fz.triangle(35, 20, 50, 80), 0.5)
        self.assertEqual(fz.triangle(50, 20, 50, 80), 1.0)
        self.assertAlmostEqual(fz.triangle(65, 20, 50, 80), 0.5)
        self.assertEqual(fz.triangle(80, 20, 50, 80), 0.0)

    def test_all_defined_sets_are_valid(self):
        all_sets = [fz.DISTANCE_SETS, fz.DURATION_SETS, fz.CONGESTION_SETS, fz.OUTPUT_SETS]
        for group in all_sets:
            for label, (a, b, c, d) in group.items():
                self.assertTrue(a <= b <= c <= d, label)
                for i in range(0, 1001):
                    x = a + (d - a) * i / 1000
                    self.assertTrue(0.0 <= fz.trapezoid(x, a, b, c, d) <= 1.0)

    def test_full_coverage_of_every_domain(self):
        domains = [(fz.DISTANCE_SETS, fz.DISTANCE_MAX), (fz.DURATION_SETS, fz.DURATION_MAX),
                   (fz.CONGESTION_SETS, fz.CONGESTION_MAX), (fz.OUTPUT_SETS, 100.0)]
        for sets, top in domains:
            x = 0.0
            while x <= top:
                total = max(fz.trapezoid(x, *p) for p in sets.values())
                self.assertGreater(total, 0.0, f"x={x} not covered")
                x += 0.5


class TestFuzzification(unittest.TestCase):
    def test_distance_30(self):
        d = fz.fuzzify_distance(30)
        self.assertAlmostEqual(d["Near"], 0.4)
        self.assertAlmostEqual(d["Medium"], 1 / 3)
        self.assertEqual(d["Far"], 0.0)

    def test_duration_2(self):
        d = fz.fuzzify_duration(2)
        self.assertAlmostEqual(d["Short"], 0.5)
        self.assertAlmostEqual(d["Medium"], 0.2)
        self.assertEqual(d["Long"], 0.0)

    def test_congestion_60(self):
        d = fz.fuzzify_congestion(60)
        self.assertAlmostEqual(d["Medium"], 0.5)
        self.assertAlmostEqual(d["High"], 0.2)
        self.assertEqual(d["Low"], 0.0)

    def test_domain_ends(self):
        self.assertEqual(fz.fuzzify_distance(0)["Near"], 1.0)
        self.assertEqual(fz.fuzzify_distance(100)["Far"], 1.0)
        self.assertEqual(fz.fuzzify_duration(0)["Short"], 1.0)
        self.assertEqual(fz.fuzzify_duration(8)["Long"], 1.0)
        self.assertEqual(fz.fuzzify_congestion(0)["Low"], 1.0)
        self.assertEqual(fz.fuzzify_congestion(100)["High"], 1.0)

    def test_values_outside_domain_are_clamped(self):
        self.assertEqual(fz.fuzzify_duration(12), fz.fuzzify_duration(8))
        self.assertEqual(fz.fuzzify_duration(-3), fz.fuzzify_duration(0))
        self.assertEqual(fz.fuzzify_distance(500), fz.fuzzify_distance(100))
        self.assertEqual(fz.fuzzify_congestion(-5), fz.fuzzify_congestion(0))

    def test_nan_rejected(self):
        with self.assertRaises(ValueError):
            fz.fuzzify_distance(float("nan"))

    def test_fuzzify_all_has_nine_labels(self):
        m = fz.fuzzify_all(10, 3, 40)
        self.assertEqual(sum(len(v) for v in m.values()), 9)

    def test_dominant_label(self):
        self.assertEqual(fz.dominant_label({"Near": 0.4, "Medium": 0.33, "Far": 0}), "Near")


class TestRuleBase(unittest.TestCase):
    def test_table_is_complete(self):
        combos = {(d, t, c) for d, t, c, _ in fz.RULES}
        self.assertEqual(len(fz.RULES), 27)
        self.assertEqual(len(combos), 27)
        expected = set(itertools.product(fz.DISTANCE_SETS, fz.DURATION_SETS, fz.CONGESTION_SETS))
        self.assertEqual(combos, expected)

    def test_outputs_are_valid_labels(self):
        for rule in fz.RULES:
            self.assertIn(rule[3], fz.OUTPUT_SETS)

    def test_table_is_monotonic(self):
        level = {(d, t, c): fz.OUTPUT_LEVEL[o] for d, t, c, o in fz.RULES}
        dists, durs, congs = list(fz.DISTANCE_SETS), list(fz.DURATION_SETS), list(fz.CONGESTION_SETS)
        for i, j, k in itertools.product(range(3), repeat=3):
            here = level[(dists[i], durs[j], congs[k])]
            if i < 2:
                self.assertGreaterEqual(here, level[(dists[i + 1], durs[j], congs[k])])
            if j < 2:
                self.assertGreaterEqual(here, level[(dists[i], durs[j + 1], congs[k])])
            if k < 2:
                self.assertGreaterEqual(here, level[(dists[i], durs[j], congs[k + 1])])

    def test_named_rules(self):
        table = {(d, t, c): o for d, t, c, o in fz.RULES}
        self.assertEqual(table[("Near", "Short", "Low")], "Very High")
        self.assertEqual(table[("Far", "Long", "High")], "Very Low")
        self.assertEqual(table[("Medium", "Medium", "Medium")], "Medium")

    def test_and_is_minimum(self):
        fired = dict(((r[0], r[1], r[2]), s) for r, s in fz.evaluate_rules(fz.fuzzify_all(0, 0, 60)))
        self.assertAlmostEqual(fired[("Near", "Short", "Medium")], 0.5)
        self.assertAlmostEqual(fired[("Near", "Short", "High")], 0.2)

    def test_mixed_input_fires_expected_rules(self):
        expected = {
            ("Near", "Short", "Medium"): 0.4,
            ("Near", "Short", "High"): 0.2,
            ("Near", "Medium", "Medium"): 0.2,
            ("Near", "Medium", "High"): 0.2,
            ("Medium", "Short", "Medium"): 1 / 3,
            ("Medium", "Short", "High"): 0.2,
            ("Medium", "Medium", "Medium"): 0.2,
            ("Medium", "Medium", "High"): 0.2,
        }
        fired = {(r[0], r[1], r[2]): s for r, s in fz.evaluate_rules(fz.fuzzify_all(30, 2, 60))}
        self.assertEqual(set(fired), set(expected))
        for key, value in expected.items():
            self.assertAlmostEqual(fired[key], value)


class TestAggregation(unittest.TestCase):
    def test_max_aggregation(self):
        fired = [(("a", "b", "c", "Medium"), 0.2), (("a", "b", "c", "Medium"), 1 / 3),
                 (("a", "b", "c", "High"), 0.4), (("a", "b", "c", "High"), 0.2)]
        agg = fz.aggregate(fired)
        self.assertAlmostEqual(agg["Medium"], 1 / 3)
        self.assertAlmostEqual(agg["High"], 0.4)
        self.assertEqual(agg["Very High"], 0.0)

    def test_mixed_input_aggregated_values(self):
        agg = fz.explain_score(30, 2, 60)["aggregated"]
        self.assertAlmostEqual(agg["High"], 0.4)
        self.assertAlmostEqual(agg["Medium"], 1 / 3)
        self.assertAlmostEqual(agg["Low"], 0.2)
        self.assertEqual(agg["Very Low"], 0.0)
        self.assertEqual(agg["Very High"], 0.0)


class TestDefuzzification(unittest.TestCase):
    def test_very_high_full_strength_by_hand(self):
        self.assertAlmostEqual(fz.defuzzify_centroid({"Very High": 1.0}), 90.9815, places=3)
        self.assertAlmostEqual(fz.suitability_score(0, 0, 0), 90.9815, places=3)

    def test_very_low_full_strength_by_hand(self):
        self.assertAlmostEqual(fz.defuzzify_centroid({"Very Low": 1.0}), 9.0185, places=3)
        self.assertAlmostEqual(fz.suitability_score(100, 8, 100), 9.0185, places=3)

    def test_symmetry_of_extremes(self):
        self.assertAlmostEqual(fz.suitability_score(0, 0, 0) + fz.suitability_score(100, 8, 100),
                               100.0, places=6)

    def test_mixed_input_matches_independent_calculation(self):
        strengths = {"High": 0.4, "Medium": 1 / 3, "Low": 0.2}
        expected = independent_centroid(strengths)
        self.assertAlmostEqual(fz.suitability_score(30, 2, 60), expected, places=9)
        self.assertAlmostEqual(fz.suitability_score(30, 2, 60), 54.4184, places=3)

    def test_clipping_lowers_area(self):
        self.assertAlmostEqual(fz.defuzzify_centroid({"Medium": 0.5}), 50.0, places=6)

    def test_zero_area_fallback(self):
        empty = {label: 0.0 for label in fz.OUTPUT_SETS}
        self.assertEqual(fz.defuzzify_centroid(empty), 50.0)


MONOTONIC_TOLERANCE = 1.0


class TestSuitabilityScore(unittest.TestCase):

    def test_clear_cases_are_ordered(self):
        for t in (0.5, 4, 7):
            for c in (10, 50, 90):
                near, mid, far = (fz.suitability_score(d, t, c) for d in (5, 50, 95))
                self.assertGreaterEqual(near, mid)
                self.assertGreaterEqual(mid, far)
        for d in (5, 50, 95):
            for t in (0.5, 4, 7):
                low, mid, high = (fz.suitability_score(d, t, c) for c in (10, 50, 90))
                self.assertGreaterEqual(low, mid)
                self.assertGreaterEqual(mid, high)
        for d in (5, 50, 95):
            for c in (10, 50, 90):
                self.assertGreaterEqual(fz.suitability_score(d, 0.5, c),
                                        fz.suitability_score(d, 7.5, c))

    def test_strict_ordering_where_rules_differ(self):
        low, mid, high = (fz.suitability_score(5, 0.5, c) for c in (10, 50, 90))
        self.assertGreater(low, mid)
        self.assertGreater(mid, high)
        near, medium, far = (fz.suitability_score(d, 0.5, 10) for d in (5, 50, 95))
        self.assertGreater(near, medium)
        self.assertGreater(medium, far)

    def test_range_over_grid(self):
        for d in range(0, 101, 5):
            for t in (0, 0.5, 1, 2, 3, 4, 5, 6, 7, 8, 12):
                for c in range(0, 101, 5):
                    score = fz.suitability_score(d, t, c)
                    self.assertTrue(0.0 <= score <= 100.0, (d, t, c, score))

    def test_no_fallback_on_grid(self):
        for d in range(0, 101, 5):
            for t in (0, 1, 2, 4, 6, 8):
                for c in range(0, 101, 5):
                    self.assertFalse(fz.explain_score(d, t, c)["fallback_used"], (d, t, c))

    def test_monotonic_in_distance(self):
        for t in (0.5, 2, 4, 7):
            for c in (10, 50, 90):
                scores = [fz.suitability_score(d, t, c) for d in range(0, 101, 5)]
                for a, b in zip(scores, scores[1:]):
                    self.assertGreaterEqual(a + MONOTONIC_TOLERANCE, b, (t, c))

    def test_monotonic_in_congestion(self):
        for d in (5, 50, 95):
            for t in (0.5, 2, 4, 7):
                scores = [fz.suitability_score(d, t, c) for c in range(0, 101, 5)]
                for a, b in zip(scores, scores[1:]):
                    self.assertGreaterEqual(a + MONOTONIC_TOLERANCE, b, (d, t))

    def test_monotonic_in_duration(self):
        for d in (5, 50, 95):
            for c in (10, 50, 90):
                scores = [fz.suitability_score(d, t / 2, c) for t in range(0, 17)]
                for a, b in zip(scores, scores[1:]):
                    self.assertGreaterEqual(a + MONOTONIC_TOLERANCE, b, (d, c))

    def test_deterministic(self):
        self.assertEqual(fz.suitability_score(33, 2.5, 47), fz.suitability_score(33, 2.5, 47))

    def test_very_large_duration_treated_as_8(self):
        self.assertEqual(fz.suitability_score(30, 24, 40), fz.suitability_score(30, 8, 40))


class TestValidateRequest(unittest.TestCase):
    def test_valid_request(self):
        r = pk.validate_request("sedan", "2.5", True, False, now=NOW)
        self.assertEqual(r["vehicle_type"], "Sedan")
        self.assertEqual(r["duration"], 2.5)
        self.assertTrue(r["ev_required"])
        self.assertFalse(r["accessible_required"])
        self.assertEqual(r["arrival"], NOW)
        self.assertEqual(r["leave"], NOW + timedelta(minutes=150))
        self.assertEqual(r["now"], NOW)

    def test_duration_limits(self):
        self.assertEqual(request(duration=24)["leave"], NOW + timedelta(hours=24))
        self.assertEqual(request(duration=8)["duration"], 8.0)
        self.assertEqual(request(duration=0.25)["duration"], 0.25)
        self.assertEqual(request(duration="0.02")["leave"], NOW + timedelta(minutes=1))

    def test_bad_durations(self):
        for bad in ["", "   ", None, "abc", "-1", -2, "0", 0, "24.1", 25, "1e9", "nan", "inf",
                    "-inf", "2 hours", "1,5", "1_5", "0.001", "0.0"]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                request(duration=bad)

    def test_bad_vehicle(self):
        for bad in ["", None, "Truck", "  ", "Bus"]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                request(vehicle=bad)

    def test_error_messages_are_readable(self):
        with self.assertRaises(ValueError) as ctx:
            request(duration="abc")
        self.assertIn("number", str(ctx.exception))

    def test_seconds_are_ignored(self):
        r = request(now=NOW.replace(second=45, microsecond=5))
        self.assertEqual(r["now"], NOW)
        self.assertEqual(r["arrival"], NOW)


class TestArrival(unittest.TestCase):
    def test_blank_means_now(self):
        for text in ("", "   ", None, "now", "NOW"):
            self.assertEqual(request(arrival=text)["arrival"], NOW, repr(text))

    def test_valid_times(self):
        self.assertEqual(request(arrival="10:00")["arrival"], at(10, 0))
        self.assertEqual(request(arrival="10:01")["arrival"], at(10, 1))
        self.assertEqual(request(arrival="14:30")["arrival"], at(14, 30))
        self.assertEqual(request(arrival="23:59")["arrival"], at(23, 59))
        self.assertEqual(request(arrival=" 9:05 ", now=at(8, 0))["arrival"], at(9, 5))

    def test_bad_formats(self):
        for bad in ["abc", "12", "12:5", "12:300", "1230", "25:00", "12:60", "-1:30", ":30",
                    "12:", "12.30", "12:30:00", "24:00", "\uff11\uff12:\uff13\uff10"]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                request(arrival=bad)

    def test_past_time_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            request(arrival="09:59")
        self.assertIn("already passed", str(ctx.exception))

    def test_tomorrow(self):
        r = request(arrival="09:00", day="Tomorrow")
        self.assertEqual(r["arrival"], at(9, 0) + timedelta(days=1))
        self.assertEqual(request(arrival="09:00", day="tomorrow")["arrival"], r["arrival"])

    def test_tomorrow_needs_a_time(self):
        for text in ("", "now"):
            with self.assertRaises(ValueError):
                request(arrival=text, day="Tomorrow")

    def test_bad_day(self):
        with self.assertRaises(ValueError):
            request(day="Yesterday")
        self.assertEqual(request(day=None)["arrival"], NOW)
        self.assertEqual(request(day="")["arrival"], NOW)

    def test_stay_can_cross_midnight(self):
        r = request(duration=2, arrival="23:30")
        self.assertEqual(r["leave"], at(23, 30) + timedelta(hours=2))
        self.assertEqual(r["leave"].date(), (NOW + timedelta(days=1)).date())

    def test_month_end_rollover(self):
        r = request(arrival="08:00", day="Tomorrow", now=datetime(2026, 12, 31, 20, 0))
        self.assertEqual(r["arrival"], datetime(2027, 1, 1, 8, 0))


class TestSchedule(unittest.TestCase):
    def setUp(self):
        self.booking = sc.new_booking(at(10), at(11), "Other car")

    def test_overlap_boundaries(self):
        self.assertFalse(sc.overlaps(self.booking, at(11), at(12)))
        self.assertFalse(sc.overlaps(self.booking, at(9), at(10)))
        self.assertTrue(sc.overlaps(self.booking, at(10, 30), at(11, 30)))
        self.assertTrue(sc.overlaps(self.booking, at(9, 30), at(10, 30)))
        self.assertTrue(sc.overlaps(self.booking, at(9), at(12)))
        self.assertTrue(sc.overlaps(self.booking, at(10, 15), at(10, 45)))

    def test_find_conflict_returns_earliest(self):
        bookings = {"P01": [sc.new_booking(at(12), at(13), "B"), self.booking]}
        self.assertEqual(sc.find_conflict(bookings, "P01", at(9), at(14))["vehicle"], "Other car")
        self.assertIsNone(sc.find_conflict(bookings, "P01", at(11), at(12)))
        self.assertIsNone(sc.find_conflict(bookings, "P99", at(9), at(14)))

    def test_busy_until_chains_back_to_back_bookings(self):
        bookings = {"P01": [self.booking, sc.new_booking(at(11), at(12), "B")]}
        self.assertEqual(sc.busy_until(bookings, "P01", at(10, 30)), at(12))
        self.assertIsNone(sc.busy_until(bookings, "P01", at(12)))
        self.assertIsNone(sc.busy_until(bookings, "P01", at(9)))

    def test_busy_until_stops_at_a_gap(self):
        bookings = {"P01": [self.booking, sc.new_booking(at(11, 30), at(12), "B")]}
        self.assertEqual(sc.busy_until(bookings, "P01", at(10, 30)), at(11))

    def test_slot_status(self):
        bookings = {"P01": [self.booking, sc.new_booking(at(13), at(14), "Sedan", True)]}
        free = sc.slot_status(bookings, "P01", at(9))
        self.assertFalse(free["occupied"])
        self.assertEqual(free["next_start"], at(10))
        busy = sc.slot_status(bookings, "P01", at(10, 30))
        self.assertTrue(busy["occupied"])
        self.assertFalse(busy["mine"])
        self.assertEqual(busy["until"], at(11))
        gap = sc.slot_status(bookings, "P01", at(11))
        self.assertFalse(gap["occupied"])
        self.assertEqual(gap["next_start"], at(13))
        mine = sc.slot_status(bookings, "P01", at(13))
        self.assertTrue(mine["mine"])
        after = sc.slot_status(bookings, "P01", at(14))
        self.assertFalse(after["occupied"])
        self.assertIsNone(after["next_start"])
        self.assertFalse(sc.slot_status({}, "P01", at(9))["occupied"])

    def test_initial_bookings(self):
        slots = [make_slot("P01", minutes_left=90), make_slot("P02", minutes_left=0)]
        bookings = sc.initial_bookings(slots, NOW.replace(second=30))
        self.assertEqual(set(bookings), {"P01", "P02"})
        self.assertEqual(bookings["P02"], [])
        self.assertEqual(bookings["P01"][0]["start"], NOW)
        self.assertEqual(bookings["P01"][0]["end"], at(11, 30))
        self.assertFalse(bookings["P01"][0]["mine"])

    def test_add_booking(self):
        bookings = {"P01": []}
        booking = sc.add_booking(bookings, "P01", at(10), at(11), "Sedan", NOW)
        self.assertTrue(booking["mine"])
        sc.add_booking(bookings, "P01", at(11), at(12), "Sedan", NOW)
        sc.add_booking(bookings, "P01", at(9), at(10), "Sedan", at(9))
        self.assertEqual([b["start"] for b in bookings["P01"]], [at(9), at(10), at(11)])

    def test_add_booking_errors(self):
        bookings = {"P01": [self.booking]}
        with self.assertRaises(ValueError):
            sc.add_booking(bookings, "P01", at(10, 30), at(11, 30), "Sedan", NOW)
        with self.assertRaises(ValueError):
            sc.add_booking(bookings, "P01", at(12), at(12), "Sedan", NOW)
        with self.assertRaises(ValueError):
            sc.add_booking(bookings, "P01", at(12), at(11), "Sedan", NOW)
        with self.assertRaises(ValueError):
            sc.add_booking(bookings, "P01", at(8), at(9), "Sedan", NOW)
        with self.assertRaises(ValueError):
            sc.add_booking(bookings, "P99", at(12), at(13), "Sedan", NOW)

    def test_release_active_booking_first(self):
        bookings = {"P01": []}
        sc.add_booking(bookings, "P01", at(10), at(11), "Sedan", NOW)
        sc.add_booking(bookings, "P01", at(12), at(13), "Sedan", NOW)
        released = sc.release_booking(bookings, "P01", at(10, 30))
        self.assertEqual(released["start"], at(10))
        released = sc.release_booking(bookings, "P01", at(10, 30))
        self.assertEqual(released["start"], at(12))
        with self.assertRaises(ValueError):
            sc.release_booking(bookings, "P01", at(10, 30))

    def test_release_errors(self):
        bookings = {"P01": [self.booking], "P02": []}
        with self.assertRaises(ValueError) as ctx:
            sc.release_booking(bookings, "P01", at(10, 30))
        self.assertIn("another car", str(ctx.exception))
        with self.assertRaises(ValueError):
            sc.release_booking(bookings, "P02", at(10, 30))
        with self.assertRaises(ValueError):
            sc.release_booking(bookings, "P99", at(10, 30))

    def test_prune_finished(self):
        bookings = {"P01": [self.booking, sc.new_booking(at(12), at(13), "B")]}
        sc.prune_finished(bookings, at(11))
        self.assertEqual(len(bookings["P01"]), 1)
        self.assertEqual(bookings["P01"][0]["start"], at(12))
        sc.prune_finished(bookings, at(12, 59))
        self.assertEqual(len(bookings["P01"]), 1)
        sc.prune_finished(bookings, at(13))
        self.assertEqual(bookings["P01"], [])

    def test_parse_skip_minutes(self):
        for good, expected in (("30", 30), (" 45 ", 45), ("1", 1), ("1440", 1440), ("30.0", 30)):
            self.assertEqual(sc.parse_skip_minutes(good), expected)
        for bad in ["", "  ", None, "abc", "0", "-5", "1.5", "1441", "99999", "nan", "inf", "1_0"]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                sc.parse_skip_minutes(bad)

    def test_time_formatting(self):
        self.assertEqual(sc.format_time(at(9, 5), NOW), "09:05")
        self.assertEqual(sc.format_time(at(9, 5) + timedelta(days=1), NOW), "30 Sep 09:05")
        self.assertEqual(sc.format_short(at(9, 5), NOW), "09:05")
        self.assertEqual(sc.format_short(at(9, 5) + timedelta(days=1), NOW), "09:05+1d")


class TestCsvLoading(unittest.TestCase):
    def load_error(self, rows, header=None):
        path = write_csv(rows, header)
        self.addCleanup(os.remove, path)
        with self.assertRaises(ValueError) as ctx:
            pk.load_slots(path)
        return str(ctx.exception)

    def test_real_file_loads(self):
        slots = pk.load_slots()
        self.assertEqual(len(slots), 40)
        self.assertEqual(len({s["slot_id"] for s in slots}), 40)
        self.assertTrue(any(s["minutes_left"] > 0 for s in slots))
        self.assertTrue(any(s["minutes_left"] == 0 for s in slots))
        self.assertTrue(any(s["ev_available"] for s in slots))
        self.assertTrue(any(s["accessible"] for s in slots))
        self.assertEqual({s["vehicle_type_supported"] for s in slots}, set(pk.VEHICLE_TYPES))

    def test_good_temp_file(self):
        path = write_csv([GOOD_ROW])
        self.addCleanup(os.remove, path)
        slot = pk.load_slots(path)[0]
        self.assertEqual(slot["slot_id"], "P01")
        self.assertIs(slot["ev_available"], True)
        self.assertEqual(slot["distance"], 20.0)
        self.assertEqual(slot["minutes_left"], 0)

    def test_missing_file(self):
        with self.assertRaises(ValueError) as ctx:
            pk.load_slots("does_not_exist.csv")
        self.assertIn("not found", str(ctx.exception))

    def test_empty_file(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
        handle.close()
        self.addCleanup(os.remove, handle.name)
        with self.assertRaises(ValueError):
            pk.load_slots(handle.name)

    def test_header_only(self):
        self.assertIn("no parking slots", self.load_error([]))

    def test_missing_column(self):
        header = [c for c in pk.CSV_COLUMNS if c != "congestion"]
        self.assertIn("congestion", self.load_error([GOOD_ROW[:8]], header))

    def test_missing_minutes_column(self):
        header = [c for c in pk.CSV_COLUMNS if c != "minutes_left"]
        self.assertIn("minutes_left", self.load_error([["P01", "1", "1", "Sedan", "1", "0", "20", "30"]], header))

    def test_empty_value(self):
        row = list(GOOD_ROW)
        row[8] = ""
        message = self.load_error([row])
        self.assertIn("line 2", message)
        self.assertIn("congestion", message)

    def test_short_row_is_missing_value(self):
        self.assertIn("missing value", self.load_error([GOOD_ROW[:6]]))

    def test_non_numeric(self):
        row = list(GOOD_ROW)
        row[7] = "far"
        self.assertIn("distance", self.load_error([row]))

    def test_nan_and_inf_rejected(self):
        for bad in ("nan", "inf"):
            row = list(GOOD_ROW)
            row[8] = bad
            self.assertIn("congestion", self.load_error([row]))

    def test_bad_vehicle_type(self):
        row = list(GOOD_ROW)
        row[3] = "Truck"
        self.assertIn("Truck", self.load_error([row]))

    def test_duplicate_slot_id(self):
        row2 = list(GOOD_ROW)
        row2[2] = "2"
        message = self.load_error([GOOD_ROW, row2])
        self.assertIn("duplicate", message)
        self.assertIn("line 3", message)

    def test_duplicate_position(self):
        row2 = list(GOOD_ROW)
        row2[0] = "P02"
        self.assertIn("already used", self.load_error([GOOD_ROW, row2]))

    def test_out_of_range_values(self):
        for index, bad in ((7, "150"), (7, "-5"), (8, "101"), (8, "-1")):
            row = list(GOOD_ROW)
            row[index] = bad
            self.assertIn("outside", self.load_error([row]))

    def test_bad_flag(self):
        row = list(GOOD_ROW)
        row[5] = "yes"
        self.assertIn("ev_available", self.load_error([row]))

    def test_bad_minutes_left(self):
        for bad in ("abc", "-5", "1441", "1.5", "nan"):
            row = list(GOOD_ROW)
            row[4] = bad
            self.assertIn("minutes_left", self.load_error([row]), bad)


class TestHardConstraints(unittest.TestCase):
    def check(self, slot, req, bookings=None):
        return pk.check_slot(slot, req, bookings if bookings is not None else empty_bookings([slot]))

    def test_vehicle_compatibility_all_16_combinations(self):
        for vehicle, slot_type in itertools.product(pk.VEHICLE_TYPES, repeat=2):
            slot = make_slot(vehicle=slot_type)
            expected = pk.VEHICLE_RANK[vehicle] <= pk.VEHICLE_RANK[slot_type]
            self.assertEqual(pk.vehicle_fits(vehicle, slot), expected, (vehicle, slot_type))

    def test_specific_compatibility(self):
        self.assertTrue(pk.vehicle_fits("Motorcycle", make_slot(vehicle="SUV")))
        self.assertFalse(pk.vehicle_fits("SUV", make_slot(vehicle="Sedan")))
        self.assertTrue(pk.vehicle_fits("Sedan", make_slot(vehicle="Sedan")))

    def test_occupied_during_stay_rejected(self):
        slot = make_slot()
        bookings = empty_bookings([slot])
        occupy(bookings, "P01", at(9), at(11))
        ok, reason = self.check(slot, request(), bookings)
        self.assertFalse(ok)
        self.assertIn("Occupied until 11:00", reason)

    def test_slot_free_once_previous_car_leaves(self):
        slot = make_slot()
        bookings = empty_bookings([slot])
        occupy(bookings, "P01", at(10), at(11))
        self.assertFalse(self.check(slot, request(arrival="10:59"), bookings)[0])
        self.assertTrue(self.check(slot, request(arrival="11:00"), bookings)[0])
        self.assertTrue(self.check(slot, request(arrival="11:01"), bookings)[0])

    def test_future_booking_blocks_long_stay_only(self):
        slot = make_slot()
        bookings = empty_bookings([slot])
        occupy(bookings, "P01", at(12), at(13))
        long_stay = self.check(slot, request(duration=3), bookings)
        self.assertFalse(long_stay[0])
        self.assertIn("Booked from 12:00", long_stay[1])
        self.assertTrue(self.check(slot, request(duration=2), bookings)[0])

    def test_too_small_rejected(self):
        ok, reason = self.check(make_slot(vehicle="Hatchback"), request("Sedan"))
        self.assertFalse(ok)
        self.assertIn("does not fit", reason)

    def test_ev_required(self):
        self.assertFalse(self.check(make_slot(ev=False), request(ev=True))[0])
        self.assertTrue(self.check(make_slot(ev=True), request(ev=True))[0])
        self.assertTrue(self.check(make_slot(ev=False), request(ev=False))[0])

    def test_accessible_required(self):
        self.assertFalse(self.check(make_slot(acc=False), request(acc=True))[0])
        self.assertTrue(self.check(make_slot(acc=True), request(acc=True))[0])

    def test_filter_returns_reasons(self):
        slots = [make_slot("P01"), make_slot("P02"), make_slot("P03", vehicle="Hatchback")]
        bookings = empty_bookings(slots)
        occupy(bookings, "P02", at(9), at(12))
        valid, rejected = pk.filter_slots(slots, request("Sedan"), bookings)
        self.assertEqual([s["slot_id"] for s in valid], ["P01"])
        self.assertEqual(len(rejected), 2)
        self.assertTrue(all(reason for _, reason in rejected))


class TestRecommendation(unittest.TestCase):
    def recommend(self, slots, req, bookings=None):
        return pk.recommend(slots, req, bookings if bookings is not None else empty_bookings(slots))

    def test_best_slot_has_highest_score(self):
        slots = pk.load_slots()
        result = pk.recommend(slots, request("Sedan", 2), sc.initial_bookings(slots, NOW))
        scores = [s["score"] for s in result["ranked"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(result["best"], result["ranked"][0])
        self.assertEqual(len(result["alternatives"]), len(result["ranked"]) - 1)

    def test_only_valid_slots_are_ranked(self):
        slots = pk.load_slots()
        bookings = sc.initial_bookings(slots, NOW)
        req = request("SUV", 3, ev=True)
        result = pk.recommend(slots, req, bookings)
        by_id = {s["slot_id"]: s for s in slots}
        self.assertGreater(len(result["ranked"]), 0)
        for item in result["ranked"]:
            slot = by_id[item["slot_id"]]
            self.assertIsNone(sc.find_conflict(bookings, slot["slot_id"], req["arrival"], req["leave"]))
            self.assertTrue(slot["ev_available"])
            self.assertEqual(slot["vehicle_type_supported"], "SUV")

    def test_valid_plus_rejected_equals_total(self):
        slots = pk.load_slots()
        result = pk.recommend(slots, request(), sc.initial_bookings(slots, NOW))
        self.assertEqual(result["valid_count"] + len(result["rejected"]), len(slots))

    def test_score_matches_fuzzy_engine(self):
        result = self.recommend([make_slot(distance=30, congestion=60)], request("Sedan", 2))
        self.assertAlmostEqual(result["best"]["score"], 54.4184, places=3)

    def test_tie_break_distance_then_id(self):
        slots = [make_slot("P05", distance=20, congestion=20),
                 make_slot("P02", distance=20, congestion=20),
                 make_slot("P09", distance=20, congestion=20)]
        result = self.recommend(slots, request())
        self.assertEqual([s["slot_id"] for s in result["ranked"]], ["P02", "P05", "P09"])

    def test_tie_break_prefers_shorter_distance(self):
        slots = [make_slot("P01", distance=12, congestion=10),
                 make_slot("P09", distance=5, congestion=10)]
        result = self.recommend(slots, request("Sedan", 0.5))
        self.assertEqual(result["ranked"][0]["score"], result["ranked"][1]["score"])
        self.assertEqual([s["slot_id"] for s in result["ranked"]], ["P09", "P01"])

    def test_single_valid_slot(self):
        slots = [make_slot("P01"), make_slot("P02")]
        bookings = empty_bookings(slots)
        occupy(bookings, "P02", at(9), at(23))
        result = self.recommend(slots, request(), bookings)
        self.assertEqual(result["best"]["slot_id"], "P01")
        self.assertEqual(result["alternatives"], [])

    def test_only_far_slots(self):
        slots = [make_slot("P01", distance=95, congestion=90), make_slot("P02", distance=90, congestion=85)]
        result = self.recommend(slots, request("Sedan", 7))
        self.assertIsNotNone(result["best"])
        self.assertLess(result["best"]["score"], 25)

    def test_reasons_present(self):
        result = self.recommend([make_slot(distance=10, congestion=10, ev=True)], request(ev=True))
        text = " ".join(result["reasons"])
        self.assertIn("Near", text)
        self.assertIn("Low congestion", text)
        self.assertIn("Suitable for vehicle", text)
        self.assertIn("Meets EV requirement", text)
        self.assertIn("Free for the whole stay (10:00 - 12:00)", text)

    def test_deterministic_on_real_data(self):
        slots = pk.load_slots()
        bookings = sc.initial_bookings(slots, NOW)
        a = pk.recommend(slots, request("SUV", 4), bookings)
        b = pk.recommend(slots, request("SUV", 4), bookings)
        self.assertEqual([s["slot_id"] for s in a["ranked"]], [s["slot_id"] for s in b["ranked"]])
        self.assertEqual(a["best"]["score"], b["best"]["score"])

    def test_recommend_does_not_change_bookings(self):
        slots = pk.load_slots()
        bookings = sc.initial_bookings(slots, NOW)
        before = {k: list(v) for k, v in bookings.items()}
        pk.recommend(slots, request(), bookings)
        self.assertEqual(before, bookings)


class TestNoValidSlot(unittest.TestCase):
    def test_all_occupied(self):
        slots = [make_slot("P01"), make_slot("P02")]
        bookings = empty_bookings(slots)
        for slot_id in ("P01", "P02"):
            occupy(bookings, slot_id, at(9), at(23))
        result = pk.recommend(slots, request(), bookings)
        self.assertIsNone(result["best"])
        self.assertIn("occupied", result["message"])

    def test_no_compatible_slot(self):
        slots = [make_slot("P01", vehicle="Motorcycle"), make_slot("P02", vehicle="Hatchback")]
        result = pk.recommend(slots, request("SUV"), empty_bookings(slots))
        self.assertIsNone(result["best"])
        self.assertIn("large enough", result["message"])

    def test_no_ev_slot(self):
        slots = [make_slot("P01", ev=False)]
        result = pk.recommend(slots, request(ev=True), empty_bookings(slots))
        self.assertIsNone(result["best"])
        self.assertIn("EV", result["message"])

    def test_no_accessible_slot(self):
        slots = [make_slot("P01", acc=False)]
        result = pk.recommend(slots, request(acc=True), empty_bookings(slots))
        self.assertIsNone(result["best"])
        self.assertIn("accessible", result["message"])

    def test_ev_and_accessible_combination(self):
        slots = [make_slot("P01", ev=True, acc=False), make_slot("P02", ev=False, acc=True)]
        result = pk.recommend(slots, request(ev=True, acc=True), empty_bookings(slots))
        self.assertIsNone(result["best"])
        self.assertIn("combination", result["message"])

    def test_real_data_everything_booked(self):
        slots = pk.load_slots()
        bookings = sc.initial_bookings(slots, NOW)
        for slot in slots:
            bookings[slot["slot_id"]] = [sc.new_booking(NOW, at(23, 59), "Other car")]
        result = pk.recommend(slots, request(), bookings)
        self.assertIsNone(result["best"])
        self.assertEqual(result["ranked"], [])

    def test_ev_slot_exists_but_is_booked(self):
        slots = [make_slot("P01", ev=True), make_slot("P02", ev=False)]
        bookings = empty_bookings(slots)
        occupy(bookings, "P01", at(9), at(11))
        blocked = pk.recommend(slots, request(ev=True), bookings)
        self.assertIsNone(blocked["best"])
        later = pk.recommend(slots, request(ev=True, arrival="11:00"), bookings)
        self.assertEqual(later["best"]["slot_id"], "P01")


class TestBookingFlow(unittest.TestCase):
    def setUp(self):
        self.slots = [make_slot("P01", distance=10, congestion=10),
                      make_slot("P02", distance=30, congestion=30)]
        self.bookings = empty_bookings(self.slots)

    def best(self, req):
        return pk.recommend(self.slots, req, self.bookings)["best"]

    def test_book_then_slot_is_blocked_for_others(self):
        req = request(duration=1)
        self.assertEqual(self.best(req)["slot_id"], "P01")
        booking = pk.book_slot(self.slots, self.bookings, req, "P01", NOW)
        self.assertTrue(booking["mine"])
        self.assertEqual((booking["start"], booking["end"]), (at(10), at(11)))
        self.assertEqual(self.best(request(duration=1))["slot_id"], "P02")

    def test_double_booking_rejected(self):
        req = request(duration=1)
        pk.book_slot(self.slots, self.bookings, req, "P01", NOW)
        with self.assertRaises(ValueError) as ctx:
            pk.book_slot(self.slots, self.bookings, req, "P01", NOW)
        self.assertIn("cannot be booked", str(ctx.exception))
        self.assertEqual(len(self.bookings["P01"]), 1)

    def test_slot_free_again_after_the_time_ends(self):
        pk.book_slot(self.slots, self.bookings, request(duration=1), "P01", NOW)
        self.assertTrue(sc.slot_status(self.bookings, "P01", at(10, 59))["occupied"])
        self.assertFalse(sc.slot_status(self.bookings, "P01", at(11))["occupied"])
        later = request(duration=1, arrival="11:00")
        self.assertEqual(self.best(later)["slot_id"], "P01")

    def test_future_booking_then_gap_can_be_used(self):
        pk.book_slot(self.slots, self.bookings, request(duration=1, arrival="12:00"), "P01", NOW)
        self.assertEqual(self.best(request(duration=1))["slot_id"], "P01")
        self.assertEqual(self.best(request(duration=1, arrival="12:30"))["slot_id"], "P02")
        self.assertEqual(self.best(request(duration=1, arrival="13:00"))["slot_id"], "P01")
        self.assertEqual(self.best(request(duration=3))["slot_id"], "P02")

    def test_unknown_slot(self):
        with self.assertRaises(ValueError):
            pk.book_slot(self.slots, self.bookings, request(), "P99", NOW)

    def test_incompatible_slot(self):
        slots = [make_slot("P01", vehicle="Hatchback")]
        with self.assertRaises(ValueError) as ctx:
            pk.book_slot(slots, empty_bookings(slots), request("SUV"), "P01", NOW)
        self.assertIn("does not fit", str(ctx.exception))

    def test_ev_slot_required(self):
        with self.assertRaises(ValueError):
            pk.book_slot(self.slots, self.bookings, request(ev=True), "P01", NOW)

    def test_booking_a_finished_request_is_rejected(self):
        req = request(duration=1)
        with self.assertRaises(ValueError) as ctx:
            pk.book_slot(self.slots, self.bookings, req, "P01", at(12))
        self.assertIn("passed", str(ctx.exception))
        self.assertEqual(self.bookings["P01"], [])

    def test_release_frees_slot_again(self):
        pk.book_slot(self.slots, self.bookings, request(duration=2), "P01", NOW)
        sc.release_booking(self.bookings, "P01", NOW)
        self.assertEqual(self.best(request(duration=2))["slot_id"], "P01")

    def test_real_data_flow(self):
        slots = pk.load_slots()
        bookings = sc.initial_bookings(slots, NOW)
        req = request("Sedan", 1)
        first = pk.recommend(slots, req, bookings)["best"]["slot_id"]
        pk.book_slot(slots, bookings, req, first, NOW)
        second = pk.recommend(slots, request("Sedan", 1), bookings)["best"]["slot_id"]
        self.assertNotEqual(first, second)
        latest_end = NOW + timedelta(minutes=max(s["minutes_left"] for s in slots))
        after = latest_end.strftime("%H:%M")
        if latest_end.date() == NOW.date():
            free_later = pk.recommend(slots, request("Motorcycle", 0.5, arrival=after), bookings)
            others_booked = 1 if latest_end < at(11) else 0
            self.assertEqual(free_later["valid_count"], len(slots) - others_booked)

    def test_occupied_slots_at_start_free_up_later(self):
        slots = pk.load_slots()
        bookings = sc.initial_bookings(slots, NOW)
        now_result = pk.recommend(slots, request("Motorcycle", 0.5), bookings)
        self.assertLess(now_result["valid_count"], len(slots))
        end = NOW + timedelta(minutes=max(s["minutes_left"] for s in slots))
        if end.date() == NOW.date():
            later = pk.recommend(slots, request("Motorcycle", 0.5, arrival=f"{end:%H:%M}"), bookings)
            self.assertEqual(later["valid_count"], len(slots))


class TestBaseline(unittest.TestCase):
    def test_nearest_valid(self):
        slots = [make_slot("P03", distance=30), make_slot("P01", distance=10),
                 make_slot("P02", distance=20)]
        self.assertEqual(pk.nearest_valid_slot(slots)["slot_id"], "P01")

    def test_nearest_tie_uses_slot_id(self):
        slots = [make_slot("P05", distance=10), make_slot("P02", distance=10)]
        self.assertEqual(pk.nearest_valid_slot(slots)["slot_id"], "P02")

    def test_nearest_of_nothing(self):
        self.assertIsNone(pk.nearest_valid_slot([]))

    def test_baseline_ignores_occupied_and_incompatible(self):
        slots = [make_slot("P01", distance=1), make_slot("P02", distance=2, vehicle="Hatchback"),
                 make_slot("P03", distance=50)]
        bookings = empty_bookings(slots)
        occupy(bookings, "P01", at(9), at(12))
        comp = pk.compare_methods(slots, request("Sedan"), bookings)
        self.assertEqual(comp["baseline"]["slot_id"], "P03")

    def test_fuzzy_differs_from_baseline_when_near_slot_is_congested(self):
        slots = [make_slot("P01", distance=10, congestion=90),
                 make_slot("P02", distance=30, congestion=10)]
        comp = pk.compare_methods(slots, request("Sedan", 1), empty_bookings(slots))
        self.assertEqual(comp["baseline"]["slot_id"], "P01")
        self.assertEqual(comp["fuzzy"]["slot_id"], "P02")
        self.assertFalse(comp["same"])
        self.assertIn("does not mean", comp["explanation"])

    def test_methods_agree_when_nearest_is_also_best(self):
        slots = [make_slot("P01", distance=10, congestion=10),
                 make_slot("P02", distance=40, congestion=60)]
        comp = pk.compare_methods(slots, request(), empty_bookings(slots))
        self.assertTrue(comp["same"])

    def test_real_dataset_has_both_agreement_and_disagreement(self):
        slots = pk.load_slots()
        bookings = sc.initial_bookings(slots, NOW)
        same = differ = 0
        for vehicle, hours, ev, acc in itertools.product(pk.VEHICLE_TYPES, (0.5, 2, 6),
                                                         (False, True), (False, True)):
            comp = pk.compare_methods(slots, request(vehicle, hours, ev, acc), bookings)
            if comp["same"] is True:
                same += 1
            elif comp["same"] is False:
                differ += 1
        self.assertGreater(same, 0)
        self.assertGreater(differ, 0)

    def test_no_valid_slot_comparison(self):
        slots = [make_slot()]
        bookings = empty_bookings(slots)
        occupy(bookings, "P01", at(9), at(23))
        comp = pk.compare_methods(slots, request(), bookings)
        self.assertIsNone(comp["baseline"])
        self.assertIsNone(comp["fuzzy"])


class TestGuiHelpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from gui import parking_gui
        except ImportError as error:
            raise unittest.SkipTest(f"tkinter not available: {error}")
        cls.gui = parking_gui

    def status(self, bookings, slot_id="P01", when=at(10, 30)):
        return sc.slot_status(bookings, slot_id, when)

    def test_slot_style_states(self):
        slot = make_slot()
        free = self.status({"P01": []})
        other = self.status({"P01": [sc.new_booking(at(10), at(11), "Other car")]})
        mine = self.status({"P01": [sc.new_booking(at(10), at(11), "Sedan", True)]})
        styles = {
            "occupied": self.gui.slot_style(other, "P01", None, ()),
            "mine": self.gui.slot_style(mine, "P01", None, ()),
            "free": self.gui.slot_style(free, "P01", None, ()),
            "best": self.gui.slot_style(free, "P01", "P01", ()),
            "alt": self.gui.slot_style(free, "P01", "P09", ("P01",)),
        }
        self.assertEqual(len({s["fill"] for s in styles.values()}), 5)
        self.assertGreater(styles["best"]["width"], styles["free"]["width"])
        self.assertEqual(slot["slot_id"], "P01")

    def test_slot_lines_show_parking_time(self):
        slot = make_slot()
        other = self.status({"P01": [sc.new_booking(at(10), at(11, 15), "Other car")]})
        lines = self.gui.slot_lines(slot, other, at(10, 30), False)
        self.assertEqual(lines, ("P01", "until 11:15", "Other car"))
        mine = self.status({"P01": [sc.new_booking(at(10), at(11), "Sedan", True)]})
        self.assertEqual(self.gui.slot_lines(slot, mine, at(10, 30), False)[2], "You (Sedan)")

    def test_slot_lines_free_and_best(self):
        slot = make_slot()
        free = self.status({"P01": []})
        self.assertEqual(self.gui.slot_lines(slot, free, at(10), False), ("P01", "SUV", ""))
        first, second, _ = self.gui.slot_lines(slot, free, at(10), True)
        self.assertIn("P01", first)
        self.assertEqual(second, "BEST")
        upcoming = self.status({"P01": [sc.new_booking(at(13), at(14), "Other car")]}, when=at(10))
        self.assertEqual(self.gui.slot_lines(slot, upcoming, at(10), False)[2], "free till 13:00")

    def test_slot_details(self):
        slot = make_slot()
        bookings = [sc.new_booking(at(10), at(11), "Other car")]
        text = self.gui.slot_details(slot, bookings, self.status({"P01": bookings}), at(10, 30), 75.04)
        self.assertIn("OCCUPIED by another car until 11:00", text)
        self.assertIn("10:00-11:00 (Other car)", text)
        self.assertIn("score 75.0", text)
        free_text = self.gui.slot_details(slot, [], self.status({"P01": []}), at(10, 30))
        self.assertIn("free", free_text)

    def test_format_helpers(self):
        self.assertEqual(self.gui.format_score(87.44), "87.4 / 100")
        self.assertEqual(self.gui.yes_no(True), "Yes")
        self.assertEqual(self.gui.yes_no(False), "-")


if __name__ == "__main__":
    unittest.main()
