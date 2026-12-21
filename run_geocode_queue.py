"""Run coordinate verification for the next normalized official source sets."""

from geocode_nlsc import update_city


CITY_QUEUE = [
    "taipei",
    "tainan",
    "keelung",
    "hsinchu_county",
    "miaoli",
]


if __name__ == "__main__":
    for city in CITY_QUEUE:
        print(f"\n=== Starting {city} ===", flush=True)
        update_city(city, limit=None)
