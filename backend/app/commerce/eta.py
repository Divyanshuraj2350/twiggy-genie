from __future__ import annotations

import math
from collections.abc import Iterable

EARTH_RADIUS_KM = 6371.0
ROAD_FACTOR = 1.3
AVG_URBAN_SPEED_KMH = 25.0
MIN_TRAVEL_MINUTES = 5


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS-84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


def estimate_travel_minutes(distance_km: float) -> int:
    road_km = distance_km * ROAD_FACTOR
    return max(MIN_TRAVEL_MINUTES, math.ceil((road_km / AVG_URBAN_SPEED_KMH) * 60.0))


def estimate_eta_minutes(prep_minutes: Iterable[int], distance_km: float) -> int:
    prep_list = list(prep_minutes)
    max_prep = max(prep_list) if prep_list else 0
    return max_prep + estimate_travel_minutes(distance_km)
