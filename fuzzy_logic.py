DISTANCE_MAX = 100.0
DURATION_MAX = 8.0
CONGESTION_MAX = 100.0


def trapezoid(x, a, b, c, d):
    if x < a or x > d:
        return 0.0
    if b <= x <= c:
        return 1.0
    if x < b:
        return (x - a) / (b - a)
    return (d - x) / (d - c)


def triangle(x, a, b, c):
    return trapezoid(x, a, b, b, c)


DISTANCE_SETS = {
    "Near":   (0, 0, 15, 40),
    "Medium": (20, 50, 50, 80),
    "Far":    (60, 85, 100, 100),
}
DURATION_SETS = {
    "Short":  (0, 0, 1, 3),
    "Medium": (1.5, 4, 4, 6.5),
    "Long":   (5, 7, 8, 8),
}
CONGESTION_SETS = {
    "Low":    (0, 0, 20, 45),
    "Medium": (30, 50, 50, 70),
    "High":   (55, 80, 100, 100),
}
OUTPUT_SETS = {
    "Very Low":  (0, 0, 10, 25),
    "Low":       (10, 25, 25, 40),
    "Medium":    (30, 50, 50, 70),
    "High":      (60, 75, 75, 90),
    "Very High": (75, 90, 100, 100),
}
OUTPUT_LEVEL = {"Very Low": 0, "Low": 1, "Medium": 2, "High": 3, "Very High": 4}


def fuzzify(value, sets, low, high):
    if value != value:
        raise ValueError("Fuzzy input must be a number, not NaN.")
    value = max(low, min(high, float(value)))
    return {label: trapezoid(value, *params) for label, params in sets.items()}


def fuzzify_distance(meters):
    return fuzzify(meters, DISTANCE_SETS, 0.0, DISTANCE_MAX)


def fuzzify_duration(hours):
    return fuzzify(hours, DURATION_SETS, 0.0, DURATION_MAX)


def fuzzify_congestion(percent):
    return fuzzify(percent, CONGESTION_SETS, 0.0, CONGESTION_MAX)


def fuzzify_all(distance, duration, congestion):
    return {"distance": fuzzify_distance(distance),
            "duration": fuzzify_duration(duration),
            "congestion": fuzzify_congestion(congestion)}


def dominant_label(degrees):
    return max(degrees, key=lambda label: degrees[label])


RULE_TABLE = {
    ("Near",   "Short"):  ("Very High", "High", "Medium"),
    ("Near",   "Medium"): ("Very High", "High", "Medium"),
    ("Near",   "Long"):   ("High",      "High", "Medium"),
    ("Medium", "Short"):  ("High",      "Medium", "Low"),
    ("Medium", "Medium"): ("High",      "Medium", "Low"),
    ("Medium", "Long"):   ("Medium",    "Medium", "Low"),
    ("Far",    "Short"):  ("Medium",    "Low", "Very Low"),
    ("Far",    "Medium"): ("Medium",    "Low", "Very Low"),
    ("Far",    "Long"):   ("Low",       "Very Low", "Very Low"),
}
CONGESTION_ORDER = ["Low", "Medium", "High"]

RULES = [(dist, dur, cong, outputs[i])
         for (dist, dur), outputs in RULE_TABLE.items()
         for i, cong in enumerate(CONGESTION_ORDER)]


def evaluate_rules(memberships):
    fired = []
    for rule in RULES:
        dist_label, dur_label, cong_label, _ = rule
        strength = min(memberships["distance"][dist_label],
                       memberships["duration"][dur_label],
                       memberships["congestion"][cong_label])
        if strength > 0:
            fired.append((rule, strength))
    return fired


def aggregate(fired_rules):
    aggregated = {label: 0.0 for label in OUTPUT_SETS}
    for rule, strength in fired_rules:
        output_label = rule[3]
        aggregated[output_label] = max(aggregated[output_label], strength)
    return aggregated


def defuzzify_centroid(aggregated):
    area = 0.0
    moment = 0.0
    for x in range(0, 101):
        mu = 0.0
        for label, strength in aggregated.items():
            if strength > 0:
                clipped = min(strength, trapezoid(x, *OUTPUT_SETS[label]))
                mu = max(mu, clipped)
        area += mu
        moment += x * mu
    if area == 0:
        return 50.0
    return moment / area


def explain_score(distance, duration, congestion):
    memberships = fuzzify_all(distance, duration, congestion)
    fired = evaluate_rules(memberships)
    aggregated = aggregate(fired)
    return {"memberships": memberships, "fired_rules": fired, "aggregated": aggregated,
            "fallback_used": len(fired) == 0, "score": defuzzify_centroid(aggregated)}


def suitability_score(distance, duration, congestion):
    return explain_score(distance, duration, congestion)["score"]
