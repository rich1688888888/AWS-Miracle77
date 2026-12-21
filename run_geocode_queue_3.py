"""Run verification for remaining ready mainland datasets."""

from geocode_nlsc import update_city


CITY_QUEUE = [
    "keelung",
    "hsinchu_county",
    "miaoli",
    "nantou",
]


if __name__ == "__main__":
    for city in CITY_QUEUE:
        print(f"\n=== Starting {city} ===", flush=True)
        update_city(city, limit=None)
