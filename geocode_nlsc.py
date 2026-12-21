"""Geocode enforcement locations with the official NLSC MapSearch service.

Only an exact, auditable address or intersection match becomes ``verified``.
Ambiguous matches remain ``review`` or ``pending`` so they cannot be shown as
precise pins by the website.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
import unicodedata
import os
import tempfile
import math
from itertools import combinations
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


API_URL = "https://api.nlsc.gov.tw/MapSearch/QuerySearch"
DEFAULT_CENTER = "120.959121,23.682531"
REQUEST_DELAY_SECONDS = 0.5
CACHE_PATH = Path("nlsc_geocode_cache.json")

CITY_FILES = {
    "new_taipei": {
        "csv": Path("new_taipei_data.csv"),
        "report": Path("new_taipei_geocode_report.json"),
    },
    "taoyuan": {
        "csv": Path("taoyuan_data.csv"),
        "report": Path("taoyuan_geocode_report.json"),
    },
    "tainan": {
        "csv": Path("tainan_data.csv"),
        "report": Path("tainan_geocode_report.json"),
    },
    "keelung": {
        "csv": Path("keelung_data.csv"),
        "report": Path("keelung_geocode_report.json"),
    },
    "hsinchu_county": {
        "csv": Path("hsinchu_county_data.csv"),
        "report": Path("hsinchu_county_geocode_report.json"),
    },
    "miaoli": {
        "csv": Path("miaoli_data.csv"),
        "report": Path("miaoli_geocode_report.json"),
    },
    "taipei": {
        "csv": Path("taipei_data.csv"),
        "report": Path("taipei_geocode_report.json"),
    },
    "yilan": {
        "csv": Path("yilan_data.csv"),
        "report": Path("yilan_geocode_report.json"),
    },
    "hualien": {
        "csv": Path("hualien_data.csv"),
        "report": Path("hualien_geocode_report.json"),
    },
    "chiayi_city_pending": {
        "csv": Path("chiayi_city_pending_data.csv"),
        "report": Path("chiayi_city_pending_geocode_report.json"),
    },
    "nantou": {
        "csv": Path("nantou_data.csv"),
        "report": Path("nantou_geocode_report.json"),
    },
    "pingtung": {
        "csv": Path("pingtung_data.csv"),
        "report": Path("pingtung_geocode_report.json"),
    },
}

def normalize_text(value: str) -> str:
    """Normalize characters that vary between source lists and map search."""
    value = unicodedata.normalize("NFKC", value)
    value = value.replace("臺", "台").replace("（", "(").replace("）", ")")
    value = value.replace("－", "-").replace("之", "-")
    value = re.sub(r"\s+", "", value)
    return value


def normalize_match_text(value: str) -> str:
    """Normalize only numeric address components without changing place names.

    Characters such as ``八`` can be part of a place name (八里、忠八街), so
    conversion is limited to values immediately followed by an address unit.
    """
    digit_values = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
                    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

    def convert(match: re.Match[str]) -> str:
        text = match.group(1)
        if text == "十":
            return "10"
        if "十" in text:
            left, _, right = text.partition("十")
            tens = digit_values.get(left, 1) if left else 1
            ones = digit_values.get(right, 0) if right else 0
            return str(tens * 10 + ones)
        return "".join(str(digit_values[char]) for char in text)

    value = normalize_text(value)
    return re.sub(r"([零一二三四五六七八九十]+)(?=(?:段|號|巷|弄|公里|K))", convert, value)


def remove_remarks(value: str) -> str:
    value = normalize_text(value)
    value = re.sub(r"\([^)]*\)", "", value)
    return value.strip()


def normalize_intersection_separator(value: str) -> str:
    """Convert source-list road separators to a consistent intersection form.

    A hyphen is converted only when it follows a road suffix and precedes a
    Chinese character, so house numbers such as 127-5 remain unchanged.
    """
    return re.sub(r"(?<=[路街道線])-(?=[\u4e00-\u9fff])", "與", value)


def api_spelling(value: str) -> str:
    """Use the Chinese section-number spelling expected by NLSC search."""
    numerals = {0: "零", 1: "一", 2: "二", 3: "三", 4: "四", 5: "五",
                6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}

    def convert(match: re.Match[str]) -> str:
        number = int(match.group(1))
        if number <= 10:
            return numerals[number]
        if number < 20:
            return "十" + numerals[number % 10]
        tens, ones = divmod(number, 10)
        return numerals[tens] + "十" + (numerals[ones] if ones else "")

    return re.sub(r"(\d+)(?=段)", convert, value)


def drop_city_district(value: str, city: str, district: str) -> str:
    value = normalize_text(value)
    for prefix in (normalize_text(city), normalize_text(district)):
        if value.startswith(prefix):
            value = value[len(prefix):]
    return value


def road_tokens(value: str, city: str, district: str) -> list[str]:
    """Extract the meaningful roads in an intersection description."""
    value = normalize_match_text(drop_city_district(remove_remarks(value), city, district))
    value = normalize_intersection_separator(value)
    value = value.replace("與往", "與")
    # 和平路、永和路 contain 和 as part of the road name.
    value = re.sub(r"^.*?[里村]\d+鄰", "", value)
    pieces = re.split(r"與|、|及|/|(?<=[路街道線橋巷段弄])和", value)
    tokens: list[str] = []
    for piece in pieces:
        piece = re.sub(r"(?:交叉路|交叉)?口$", "", piece)
        piece = re.sub(r"(?:往|前|旁|對面|處).*", "", piece)
        match = re.search(
            r"([\u4e00-\u9fff0-9]+?(?:快速道路|大道|公路|道路|路|街|線|橋(?![一二三四五六七八九十0-9]+(?:路|街|道|線)))"
            r"(?:[\u4e00-\u9fff]*?\d+段)?(?:\d+(?:-\d+)?巷)?(?:\d+(?:-\d+)?弄)?)",
            piece,
        )
        if match:
            token = normalize_match_text(match.group(1))
            if token not in tokens:
                tokens.append(token)
    return tokens


def road_token_matches(source: str, candidate: str) -> bool:
    """Allow NLSC to supply a section omitted by the official source."""
    source = normalize_match_text(source)
    candidate = normalize_match_text(candidate)
    if source == candidate:
        return True
    section = re.compile(r"\d+段(?=(?:\d+(?:-\d+)?巷)?(?:\d+(?:-\d+)?弄)?$)")
    if section.search(source) and section.search(candidate):
        return False
    return section.sub("", source) == section.sub("", candidate)


def intersection_roads_match(source_roads: list[str], candidate_roads: list[str]) -> bool:
    """Require both NLSC roads to map uniquely to roads in the source."""
    if len(candidate_roads) != 2 or len(source_roads) < 2:
        return False
    for first, second in combinations(source_roads, 2):
        if ((road_token_matches(first, candidate_roads[0]) and road_token_matches(second, candidate_roads[1]))
                or (road_token_matches(first, candidate_roads[1]) and road_token_matches(second, candidate_roads[0]))):
            return True
    return False


def key_road_tokens(result: dict[str, str], city: str, district: str) -> list[str]:
    """Read canonical crossroad names from NLSC's structured KEY field."""
    parts = [normalize_match_text(part) for part in result.get('KEY', '').split(',')]
    if 'CROSSROAD' not in parts:
        return []
    index = parts.index('CROSSROAD')
    roads = []
    for part in parts[index + 1:]:
        if re.fullmatch(r'[\u4e00-\u9fff]+[區鄉鎮市]', part):
            continue
        part = remove_remarks(part)
        if part and part not in roads:
            roads.append(part)
    return roads[:2]


def locations_conflict(locations: set[tuple[float, float] | None], tolerance_m: float = 60.0) -> bool:
    """Treat corner coordinates within one intersection as one location."""
    points = [point for point in locations if point]
    for latitude1, longitude1 in points:
        for latitude2, longitude2 in points:
            dy = math.radians(latitude2 - latitude1)
            dx = math.radians(longitude2 - longitude1)
            mean_latitude = math.radians((latitude1 + latitude2) / 2)
            distance = 6371000 * math.sqrt(dy * dy + (math.cos(mean_latitude) * dx) ** 2)
            if distance > tolerance_m:
                return True
    return False


def is_intersection(location: str) -> bool:
    location = normalize_intersection_separator(location)
    return bool(re.search(r"與|、|/|(?<=[路街線橋巷段弄])和", location)) or location.rstrip().endswith("巷口")


def has_route_milestone(location: str) -> bool:
    normalized = normalize_text(location).lower()
    return bool(re.search(r"(?:\d+(?:\.\d+)?公里|\d+(?:\.\d+)?k|k\+\d+)", normalized))


def has_house_number(location: str) -> bool:
    return bool(house_numbers(location))


def house_numbers(location: str) -> list[str]:
    value = normalize_match_text(location)
    value = re.sub(r"(?:國道|台|臺)\d+號|\d+號出口", "", value)
    return re.findall(r"(\d+(?:-\d+)?)號", value)


def query_candidates(row: dict[str, str]) -> list[str]:
    city = normalize_text(row["city"])
    district = normalize_text(row["district"])
    location = normalize_intersection_separator(remove_remarks(row["location"]))
    body = drop_city_district(location, city, district)
    candidates: list[str] = []

    if is_intersection(row["location"]):
        roads = road_tokens(row["location"], city, district)
        if len(roads) >= 2:
            pairs = [roads] if len(roads) == 2 else [list(pair) for pair in combinations(roads, 2)]
            for pair in pairs:
                candidates.append(api_spelling(f"{city}{district}{pair[0]}和{pair[1]}交叉路口"))

    if has_house_number(row["location"]):
        candidates.append(api_spelling(re.sub(r"(?:前|旁|對面|口)$", "", f"{city}{district}{body}")))

    # Exact intersection and address forms are more reliable than the original
    # government description, which often includes direction notes such as 往北.
    candidates.append(api_spelling(f"{city}{district}{body}"))

    return list(dict.fromkeys(candidate for candidate in candidates if candidate))


def load_cache() -> dict[str, Any]:
    if not CACHE_PATH.exists():
        return {}
    return json.loads(CACHE_PATH.read_text(encoding="utf-8"))


def save_cache(cache: dict[str, Any]) -> None:
    # Readers must never observe a half-written JSON cache.
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=CACHE_PATH.resolve().parent,delete=False,suffix='.tmp') as target:
        json.dump(cache,target,ensure_ascii=False,indent=2)
        temporary=target.name
    os.replace(temporary,CACHE_PATH)


def nlsc_query(query: str, cache: dict[str, Any]) -> dict[str, str] | None:
    if query in cache:
        return cache[query]

    form = urlencode({
        # The official page calls encodeURI() before jQuery serializes the form.
        "word": quote(query, safe=""),
        "feedback": "XML",
        "center": DEFAULT_CENTER,
    }).encode("utf-8")
    request = Request(
        API_URL,
        data=form,
        headers={
            "User-Agent": "Miracle77TrafficLab/1.0",
            "Referer": "https://maps.nlsc.gov.tw/T09/mapshow.action",
            "Origin": "https://maps.nlsc.gov.tw",
        },
    )

    try:
        with urlopen(request, timeout=15) as response:
            payload = response.read()
    except (HTTPError, URLError, TimeoutError) as error:
        cache[query] = {"error": type(error).__name__}
        return cache[query]

    # A no-match response can be a Java-serialized null rather than XML.
    if not payload.startswith(b"<?xml"):
        cache[query] = None
        return None

    try:
        root = ET.fromstring(payload)
    except ET.ParseError:
        # The public service occasionally returns malformed XML for a query
        # containing a legacy special character. Treat it as no match instead
        # of accepting a partial coordinate response or aborting a full run.
        cache[query] = {"error": "MalformedXmlResponse"}
        return cache[query]
    items = root.findall("ITEM")
    if not items:
        cache[query] = None
        return None

    alternatives = [{tag: (item.findtext(tag) or "").strip()
                     for tag in ("CONTENT", "KEY", "LOCATION", "REMARK")} for item in items]
    result = dict(alternatives[0], alternatives=alternatives)
    cache[query] = result
    return result


def result_candidates(result):
    """Keep every official search candidate; ranking is not identity proof."""
    if not result or result.get('error'):
        return []
    return result.get('alternatives') or [result]


def checked_results(row, response):
    checked = [(match_result(row, item), item) for item in result_candidates(response)]
    verified_locations = {valid_location(item) for (status, _), item in checked if status == 'verified'}
    for (status, note), item in checked:
        if status == 'verified' and locations_conflict(verified_locations):
            status, note = 'review', 'Multiple exact-name candidates have different coordinates; manual verification required'
        yield status, note, item


def valid_location(result: dict[str, str]) -> tuple[float, float] | None:
    try:
        longitude_text, latitude_text = result["LOCATION"].split(",", maxsplit=1)
        longitude = float(longitude_text)
        latitude = float(latitude_text)
    except (KeyError, ValueError):
        return None

    if not (118.0 <= longitude <= 123.0 and 21.0 <= latitude <= 27.0):
        return None
    return latitude, longitude


def match_result(row: dict[str, str], result: dict[str, str]) -> tuple[str, str]:
    """Return coordinate status and a short reason for the match decision."""
    if valid_location(result) is None:
        return "pending", "NLSC response has no valid WGS84 coordinate"

    city = normalize_text(row["city"])
    district = normalize_text(row["district"])
    content = normalize_match_text(result["CONTENT"])
    key = result["KEY"].upper()
    key_parts = key.split(',')
    # Some official lists omit the district. The search result still carries
    # it explicitly; remove that prefix when comparing road names.
    matched_district = district
    if not district and len(key_parts) > 2 and re.fullmatch(r'[\u4e00-\u9fff]+[區鄉鎮市]', key_parts[2]):
        matched_district = key_parts[2]
    location = normalize_match_text(row["location"])

    if city not in content or district not in content:
        return "pending", "NLSC result is outside the source city or district"

    raw_location = normalize_text(row['location'])
    if raw_location.count('(') != raw_location.count(')'):
        return 'review', 'Source location has an incomplete parenthetical description'
    is_mobile = row.get('equipment_mode') == 'mobile'
    is_planned = row.get('operational_status') == 'planned'
    if row.get('operational_status') == 'announcement_only':
        return 'review', 'Publicity-only announcement is intentionally not mapped'
    if row.get('geometry_type') == 'LineString' or re.search(r'至|路段|區間', raw_location):
        return 'review', 'Road segment requires verified endpoints, not a single search result'

    if has_route_milestone(row["location"]):
        return "review", "Road mileage requires manual verification against the road chainage"

    if is_intersection(row["location"]):
        source_roads = road_tokens(row["location"], city, district)
        matched_roads = key_road_tokens(result, city, matched_district) or road_tokens(result["CONTENT"], city, matched_district)
        if "CROSSROAD" in key and intersection_roads_match(source_roads, matched_roads):
            note = "NLSC matched the source intersection roads"
            if is_mobile:
                note += "; marker represents an announced mobile-enforcement location, not a permanent camera"
            if is_planned:
                note += "; site is announced but not active yet"
            return "verified", note
        return "review", "NLSC returned a nearby but not fully matching intersection"

    if has_house_number(row["location"]):
        source_numbers = house_numbers(location)
        matched_numbers = house_numbers(content)
        number_matches = len(source_numbers) == 1 and source_numbers == matched_numbers
        source_roads = road_tokens(row["location"], city, district)
        matched_roads = road_tokens(result['CONTENT'], city, matched_district)
        roads_match = len(source_roads) == 1 and source_roads == matched_roads
        if "ADDRESS" in key and number_matches and roads_match:
            note = "NLSC matched the source house number and road"
            if is_mobile:
                note += "; marker represents an announced mobile-enforcement location, not a permanent camera"
            if is_planned:
                note += "; site is announced but not active yet"
            return "verified", note
        return "review", "NLSC returned an address but the source detail was not exact"

    source_roads = road_tokens(row["location"], city, district)
    if "LANDMARK" in key or "LANDGOAL" in key:
        return "review", "NLSC matched a landmark; verify the enforcement direction before publishing"
    if source_roads and any(road in content for road in source_roads):
        return "review", "NLSC matched a road but not an exact house number or intersection"
    return "pending", "No auditable exact NLSC match"


def geocode_row(row: dict[str, str], cache: dict[str, Any]) -> dict[str, Any]:
    best_review: tuple[dict[str, str], str, str] | None = None
    verified: list[tuple[dict[str, str], str, str]] = []
    for query in query_candidates(row):
        for status, reason, result in checked_results(row, nlsc_query(query, cache)):
            if status == "verified":
                verified.append((result, query, reason))
            if status == "review" and best_review is None:
                best_review = (result, query, reason)
        time.sleep(REQUEST_DELAY_SECONDS)

    locations = {valid_location(result) for result, _, _ in verified}
    if locations and not locations_conflict(locations):
        result, query, reason = verified[0]
        return {"status": "verified", "reason": reason, "query": query, "result": result}
    if locations_conflict(locations):
        result, query, _ = verified[0]
        return {"status": "review", "reason": "Road name omits a section and matches multiple intersections; manual verification required", "query": query, "result": result}

    if best_review is not None:
        result, query, reason = best_review
        return {"status": "review", "reason": reason, "query": query, "result": result}
    return {"status": "pending", "reason": "No NLSC result matched the source location", "query": "", "result": None}


def update_city(city_key: str, limit: int | None) -> None:
    config = CITY_FILES[city_key]
    with config["csv"].open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
        fields = source and list(rows[0].keys()) if rows else []

    for field in ("coordinate_status", "coordinate_source", "coordinate_query", "coordinate_match", "coordinate_note", "data_source"):
        if field not in fields:
            fields.append(field)

    cache = load_cache()
    report: list[dict[str, Any]] = []
    targets = rows if limit is None else rows[:limit]

    for index, row in enumerate(targets, start=1):
        outcome = geocode_row(row, cache)
        result = outcome["result"]
        row["coordinate_status"] = outcome["status"]
        if row.get('coordinate_source') != 'NLSC MapSearch/QuerySearch':
            row['data_source'] = row.get('data_source') or row.get('coordinate_source', '')
        row["coordinate_source"] = "NLSC MapSearch/QuerySearch"
        row["coordinate_query"] = outcome["query"]
        row["coordinate_match"] = result["CONTENT"] if result else ""
        row["coordinate_note"] = outcome["reason"]

        if outcome["status"] in {"verified", "review"} and result is not None:
            coordinate = valid_location(result)
            if coordinate is not None:
                latitude, longitude = coordinate
                row["latitude"] = f"{latitude:.6f}"
                row["longitude"] = f"{longitude:.6f}"
        else:
            row["latitude"] = ""
            row["longitude"] = ""

        report.append({
            "id": row["id"],
            "source_location": row["location"],
            "status": outcome["status"],
            "query": outcome["query"],
            "matched_location": row["coordinate_match"],
            "note": outcome["reason"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
        })
        print(f"[{index}/{len(targets)}] {row['id']} {outcome['status']}: {row['location']}", flush=True)

        if index % 20 == 0:
            save_cache(cache)

    # A partial run never overwrites untouched rows; it is only for validation.
    if limit is None:
        with config["csv"].open("w", encoding="utf-8-sig", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        config["report"].write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    save_cache(cache)
    summary = {status: sum(item["status"] == status for item in report) for status in ("verified", "review", "pending")}
    print(f"{city_key} summary: {summary}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("city", choices=(*CITY_FILES.keys(), "all"))
    parser.add_argument("--limit", type=int, help="Validate a prefix of records without writing CSV output")
    args = parser.parse_args()

    city_keys = CITY_FILES.keys() if args.city == "all" else [args.city]
    for city_key in city_keys:
        update_city(city_key, args.limit)


if __name__ == "__main__":
    main()
