#!/usr/bin/env python3
"""Each country's time zones (`data/zones.json`), so the clock can say the chosen place's own time.

The clock shows the time where the chosen topic is ("Brazil 03:05"; Owner, 2026-11-20). A country can have
several zones; each zone is kept with the place it is named after, and app/geography.py gives a topic the
zone nearest to it: a country the one nearest its capital (no capital: the zone the tz database lists
first, where most of its people live), a city the one nearest the city. A topic with
no country (an ocean, a line, a continent) has no zone: the page then uses the Sun's time at its middle.

    which zones    the system's time zone list (IANA tz database, `zone.tab`: country code, the zone's
                   main place, zone name); nothing is fetched
    which country  Natural Earth admin-0 ISO_A2 (ISO_A2_EH when ISO_A2 is -99, as for France and Norway),
                   matched to the areas of the Earth data's geo JSON in the same order build_earth.py uses
    no match       (Kosovo, Northern Cyprus, Somaliland …) the zone whose main place is nearest the capital

    python3 scripts/build_zones.py            # needs ../earth-data (source + derived)

Standard library only.
"""
import json
import math
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EARTH = os.environ.get("KG_EARTH_DIR") or os.path.join(os.path.dirname(REPO), "earth-data")
OUT = os.path.join(REPO, "data", "zones.json")
ZONE_TAB = "/usr/share/zoneinfo/zone.tab"


def _coord(text, degrees):
    """'+0123' / '-012345' (±DDMM[SS] or ±DDDMM[SS]) → degrees."""
    sign = -1 if text[0] == "-" else 1
    body = text[1:]
    d, rest = int(body[:degrees]), body[degrees:]
    m = int(rest[:2])
    s = int(rest[2:4]) if len(rest) > 2 else 0
    return sign * (d + m / 60 + s / 3600)


def zones_by_country():
    out = {}
    with open(ZONE_TAB, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#") or not line.strip():
                continue
            code, where, name = line.split("\t")[:3]
            split = max(where.rfind("+"), where.rfind("-"))
            lat, lon = _coord(where[:split], 2), _coord(where[split:], 3)
            out.setdefault(code, []).append((name.strip(), round(lat, 3), round(lon, 3)))
    return out


def distance(a_lat, a_lon, b_lat, b_lon):
    """Angle between two places (radians): enough to say which is nearer."""
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dl = math.radians(b_lon - a_lon)
    return math.acos(max(-1.0, min(1.0, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl))))


def nearest(zones, lat, lon):
    return min(zones, key=lambda z: distance(lat, lon, z[1], z[2]))


def main():
    with open(os.path.join(EARTH, "derived", "manifest.json"), encoding="utf-8") as fh:
        geo_name = json.load(fh)["files"]["geo"]
    with open(os.path.join(EARTH, "derived", geo_name), encoding="utf-8") as fh:
        geo = json.load(fh)
    with open(os.path.join(EARTH, "source", "ne_10m_admin_0_countries.geojson"), encoding="utf-8") as fh:
        features = json.load(fh)["features"]
    # The same order build_earth.py numbers the areas in (code = position + 1).
    features.sort(key=lambda f: (f["properties"]["ADM0_A3"], f["properties"]["NAME"]))
    assert len(features) == len(geo["areas"]), "the geo JSON was built from another Natural Earth file"
    by_cc = zones_by_country()
    every = [z for zones in by_cc.values() for z in zones]
    capitals = {p["area"]: p for p in geo["places"] if p["capital"]}

    areas, guessed = {}, []
    for area in geo["areas"]:
        props = features[area["code"] - 1]["properties"]
        assert props["NAME_EN"] == area["name"] or props["NAME"] in (area["name"], props["NAME"]), area["name"]
        if area["status"] == "unowned":
            continue                              # Antarctica: the continent's topic, no zone of its own
        cc = props["ISO_A2"] if props["ISO_A2"] not in ("-99", None) else props.get("ISO_A2_EH")
        capital = capitals.get(area["code"])
        lat, lon = (capital["lat"], capital["lon"]) if capital else (area["label"][1], area["label"][0])
        mine = by_cc.get(cc)
        if not mine:
            mine = [nearest(every, lat, lon)]
            guessed.append(f"{area['name']} ({cc}) → {mine[0][0]}")
        # No capital (a territory, an island): the zone the tz database lists first for the country, which
        # is the one most of its people live in (Greenland: Nuuk, not the empty east coast nearest its middle).
        main = nearest(mine, lat, lon) if capital else mine[0]
        areas[area["id"]] = {"zone": main[0], "zones": [list(z) for z in mine]}

    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"_source": "IANA tz database zone.tab (system copy) + Natural Earth admin-0 ISO codes",
                   "areas": areas}, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print(f"zones: {len(areas)} areas, {sum(len(a['zones']) > 1 for a in areas.values())} with several zones")
    for line in guessed:
        print("  nearest zone (no country match):", line)


if __name__ == "__main__":
    sys.exit(main())
