import math
from ..core.config import get_settings

CITY_CENTERS = {
    "bengaluru": (12.9716, 77.5946), "mumbai": (19.0760, 72.8777), "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867), "chennai": (13.0827, 80.2707), "pune": (18.5204, 73.8567),
}


def haversine_km(lat1, lng1, lat2, lng2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float) -> int:
    """travel = distance / courier speed (+ fixed handoff). Both configurable."""
    s = get_settings()
    return math.ceil(distance_km / s.courier_speed_kmph * 60 + s.handoff_minutes)


def eta_minutes(prep_minutes: int, distance_km: float) -> int:
    """ETA = preparation_time + distance_based_travel_time."""
    return int(prep_minutes) + travel_minutes(distance_km)
