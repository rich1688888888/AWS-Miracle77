"""Rebuild every non-coordinate official source from the cached NLSC responses."""

from geocode_nlsc import update_city


CITY_QUEUE = [
    "taipei",
    "tainan",
    "keelung",
    "hsinchu_county",
    "miaoli",
    "nantou",
    "yilan",
    "hualien",
    "chiayi_city_pending",
    "pingtung",
]


if __name__ == "__main__":
    for city in CITY_QUEUE:
        print(f"\n=== Re-verifying {city} ===", flush=True)
        update_city(city, limit=None)
