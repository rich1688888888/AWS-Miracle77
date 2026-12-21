"""Run verification for the next batch of normalized official datasets."""

from geocode_nlsc import update_city


CITY_QUEUE = [
    "yilan",
    "hualien",
    "chiayi_city_pending",
]


if __name__ == "__main__":
    for city in CITY_QUEUE:
        print(f"\n=== Starting {city} ===", flush=True)
        update_city(city, limit=None)
