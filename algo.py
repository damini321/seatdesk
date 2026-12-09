"""Algorithms toolkit: plain Python, standard library only."""


def merge_sorted(a, b, key=lambda x: x):
    """Merge two lists that are already sorted by key. Two pointers, one pass, O(n + m).
    When two keys are equal, the element from a comes first."""
    result = []
    i = j = 0
    while i < len(a) and j < len(b):
        if key(a[i]) <= key(b[j]):
            result.append(a[i])
            i += 1
        else:
            result.append(b[j])
            j += 1
    result.extend(a[i:])
    result.extend(b[j:])
    return result


def second_highest_fare(fares):
    """Second-largest distinct value, or None. One pass, no sorting, O(n)."""
    largest = second = None
    for fare in fares:
        if largest is None or fare > largest:
            second = largest
            largest = fare
        elif fare != largest and (second is None or fare > second):
            second = fare
    return second


def duplicate_bookings(bookings):
    """Sorted list of (passenger_id, trip_id) pairs that occur more than once.
    One pass with a dictionary of counts, O(n)."""
    counts = {}
    for booking in bookings:
        pair = (booking["passenger_id"], booking["trip_id"])
        counts[pair] = counts.get(pair, 0) + 1
    return sorted(pair for pair, count in counts.items() if count > 1)


def pairs_for_budget_nested(fares, budget):
    """All index pairs (i, j), i < j, with fares[i] + fares[j] == budget.
    Two nested loops, O(n squared). Returns (pairs, comparisons)."""
    pairs = []
    comparisons = 0
    for i in range(len(fares)):
        for j in range(i + 1, len(fares)):
            comparisons += 1
            if fares[i] + fares[j] == budget:
                pairs.append((i, j))
    return pairs, comparisons


def pairs_for_budget_hashed(fares, budget):
    """Same pairs as the nested version, using a dictionary of earlier indices.
    One pass, O(n). Returns (pairs, lookups), one lookup per fare."""
    earlier = {}            # fare value -> list of earlier indices holding it
    pairs = []
    lookups = 0
    for j, fare in enumerate(fares):
        lookups += 1
        for i in earlier.get(budget - fare, []):
            pairs.append((i, j))
        earlier.setdefault(fare, []).append(j)
    pairs.sort()
    return pairs, lookups

import math


def cosine_similarity(a, b):
    """Dot product divided by the product of the magnitudes; 0.0 if either magnitude is 0."""
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(y * y for y in b))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)