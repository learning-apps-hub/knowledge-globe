#!/usr/bin/env python3
"""Borders by year (row 8187-af3a): borders by year, 1960 to 2019, from CShapes 2.0.

One area-code picture per stretch of years in which no border moved. Each is today's picture
(Natural Earth codes, today's coasts) with only the ground that belonged to someone else that year
repainted: with that holder's code of today, or a new code (259 up) for a state that is gone.
So nothing moves where nothing changed, and the years after 2019 are today's picture.

Source: CShapes 2.0 (Schvitz et al. 2022, ETH Zürich), CC BY-NC-SA 4.0: the pictures made here carry
the same licence and may not be used commercially.

Run with the build venv:  ../earth-data/.venv/bin/python scripts/build_borders.py [--out DIR]
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from build_earth import _fill, _geom_area  # noqa: E402
from border_holders import HOLDERS  # noqa: E402

FIRST, LAST = 1960, 2019
W, H = 4096, 2048
VERSION = "v1"
FREE_FROM, FREE_TO = 259, 299      # codes no country of today uses (300 up are the oceans)
LEAST = 40                         # pixels: a smaller change is the two sources' pencil lines disagreeing

# What a state was called while it stood (CShapes keeps one code for a state through its renamings).
# (gwcode, last year the name held): name. Anything else: the CShapes name without its brackets.
THEN = {
    (365, 1990): "the Soviet Union", (345, 2005): "Yugoslavia", (315, 1992): "Czechoslovakia",
    (265, 1990): "East Germany", (260, 1989): "West Germany", (816, 1974): "North Vietnam",
    (817, 1975): "South Vietnam", (678, 1989): "North Yemen", (680, 1990): "South Yemen",
    (550, 1963): "the Federation of Rhodesia and Nyasaland", (511, 1964): "Zanzibar",
    (521, 1960): "British Somaliland", (5200, 1960): "Italian Somaliland", (472, 1961): "British Cameroons",
    (515, 1962): "Ruanda-Urundi", (609, 1976): "Spanish Sahara", (823, 1963): "North Borneo",
    (824, 1963): "Sarawak", (851, 1963): "Dutch New Guinea", (681, 1963): "Aden",
    (6801, 1967): "the Federation of South Arabia", (6812, 1967): "the East Aden Protectorate",
    (6511, 2019): "Gaza", (6631, 2019): "the West Bank",
}


def then_name(gw, year, raw):
    for (code, until), name in THEN.items():
        if code == gw and year <= until:
            return name
    return None


def alive(props, year):
    start = (props["gwsyear"], props["gwsmonth"], props["gwsday"])
    end = (props["gweyear"], props["gwemonth"], props["gweday"])
    return start <= (year, 12, 31) and end >= (year, 12, 30)


def main():
    import numpy as np
    from PIL import Image, ImageDraw

    # (a worktree sits one folder deeper than the app, so its earth-data is two folders up)
    home = ROOT if os.path.isdir(os.path.join(os.path.dirname(ROOT), "earth-data")) else os.path.dirname(ROOT)
    earth = os.path.join(os.path.dirname(home), "earth-data")
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=os.path.join(earth, "source", "cshapes", "CShapes-2.0.geojson"))
    parser.add_argument("--today", default=os.path.join(earth, "derived"))
    parser.add_argument("--out", default=os.path.join(earth, "derived", "borders"))
    parser.add_argument("--names-only", action="store_true",
                        help="v2: only (re)write the holders' names into borders.json; the pictures stay")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    if args.names_only:
        return write_names(args)

    with open(args.source, encoding="utf-8") as fh:
        features = json.load(fh)["features"]
    with open(os.path.join(args.today, "manifest.json"), encoding="utf-8") as fh:
        files = json.load(fh)["files"]
    with open(os.path.join(args.today, files["geo"]), encoding="utf-8") as fh:
        geo = json.load(fh)
    today = np.asarray(Image.open(os.path.join(args.today, files["areas"])).convert("RGB")).astype(np.int32)
    assert today.shape[:2] == (H, W)
    now = today[..., 0] + 256 * today[..., 1]
    name_now = {a["code"]: a["name"] for a in geo["areas"]}
    assert max(name_now) < FREE_FROM

    def to_px(ring):
        return [((lon + 180.0) / 360.0 * W, (90.0 - lat) / 180.0 * H) for lon, lat, *_ in ring]

    def draw(year):
        """Who held each pixel at the end of that year, as a gwcode (0 = nobody in the source)."""
        image = Image.new("I", (W, H), 0)
        pen = ImageDraw.Draw(image)
        live = [f for f in features if alive(f["properties"], year)]
        for feature in sorted(live, key=lambda f: -_geom_area(f["geometry"])):
            _fill(pen, feature["geometry"], feature["properties"]["gwcode"], to_px)
        names = {f["properties"]["gwcode"]: f["properties"]["cntry_name"] for f in live}
        return np.asarray(image, np.int32).copy(), names

    # Stretches of years with the same set of shapes.
    sets = {y: frozenset(i for i, f in enumerate(features) if alive(f["properties"], y))
            for y in range(FIRST, LAST + 1)}
    spans = []
    for year in range(FIRST, LAST + 1):
        if spans and sets[spans[-1][0]] == sets[year]:
            spans[-1][1] = year
        else:
            spans.append([year, year])

    last, _ = draw(LAST)
    land = now > 0
    # Each state of 2019 is one of today's areas: the one most of its ground is.
    code_of = {}
    for gw in np.unique(last[land]):
        if gw:
            code_of[int(gw)] = int(np.bincount(now[land & (last == gw)]).argmax())
    free = iter(range(FREE_FROM, FREE_TO + 1))
    gone_code = {}

    eras, credit_names = [], {}
    for first, until in spans:
        if until == LAST:
            continue                                   # as today: no picture needed
        held, names = draw(until)
        moved = land & (held != last) & (held > 0)
        out = now.copy()
        then = {}                                      # code -> what it was called then (only where it differs)
        for gw in np.unique(held[moved]):
            gw = int(gw)
            where = moved & (held == gw)
            if int(where.sum()) < LEAST:
                continue
            if gw in code_of:
                code = code_of[gw]
            else:
                code = gone_code.get(gw)
                if code is None:
                    code = gone_code[gw] = next(free)
            out[where] = code
            name = then_name(gw, until, names[gw])
            if name or code >= FREE_FROM:
                then[code] = name or names[gw].split(" (")[0]
        # A state of today that kept its ground but had another name (West Germany, North Vietnam).
        for gw, raw in names.items():
            name = then_name(gw, until, raw)
            if gw in code_of and name:
                then[code_of[gw]] = name
        # Whose ground each of today's areas mostly was, when not its own.
        part_of = {}
        silent = {gone_code[gw] for gw in (6511, 6631) if gw in gone_code}
        counts_now = np.bincount(now.ravel(), minlength=FREE_TO + 1)
        for code in np.unique(now[out != now]):
            code = int(code)
            mine = now == code
            holders = np.bincount(out[mine], minlength=FREE_TO + 1)
            top = int(holders.argmax())
            # (not where the area still stands on part of its ground, and no sentence for the West Bank and Gaza)
            if top != code and holders[top] > .5 * counts_now[code] and holders[code] < .1 * counts_now[code] \
                    and top not in silent:
                part_of[code] = top
        rgb = np.stack([out & 255, out >> 8, today[..., 2]], 2).astype(np.uint8)
        name = f"borders-{first}.{VERSION}.png"
        Image.fromarray(rgb, "RGB").save(os.path.join(args.out, name), optimize=True)
        size = os.path.getsize(os.path.join(args.out, name))
        eras.append({"from": first, "to": until, "file": f"borders/{name}",
                     "then": {str(k): v for k, v in sorted(then.items())},
                     "partOf": {str(k): v for k, v in sorted(part_of.items())}})
        credit_names.update(then)
        print(f"{first}-{until}: {int((out != now).sum())} px differ, {len(then)} names, "
              f"{len(part_of)} areas inside another, {size // 1024} KB", flush=True)

    index = {
        "version": VERSION, "size": [W, H], "first": FIRST, "last": LAST, "eras": eras,
        "what": "Country borders as they were each year",
        "credit": "CShapes 2.0 (G. Schvitz and others, ETH Zürich, 2022)",
        "licence": "CC BY-NC-SA 4.0 (not for commercial use)",
        "link": "https://icr.ethz.ch/data/cshapes/",
    }
    with open(os.path.join(args.out, "borders.json"), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, separators=(",", ":"))
    write_names(args)
    total = sum(os.path.getsize(os.path.join(args.out, e["file"].split("/")[1])) for e in eras)
    print(f"{len(eras)} pictures, {total / 1e6:.1f} MB, {len(gone_code)} states that are gone")


def write_names(args):
    """v2: every year from 1960 names who held each of today's countries, where that was not the country
    itself under today's name (scripts/border_holders.py). Checked against the pictures: every area another
    state held in some year (partOf), or that wore another name (then), must have words for those years."""
    with open(os.path.join(args.today, "manifest.json"), encoding="utf-8") as fh:
        files = json.load(fh)["files"]
    with open(os.path.join(args.today, files["geo"]), encoding="utf-8") as fh:
        code_of = {a["name"]: a["code"] for a in json.load(fh)["areas"]}
    missing = sorted(set(HOLDERS) - set(code_of))
    assert not missing, f"names not in today's areas: {missing}"
    holders = {}
    for name, spans in HOLDERS.items():
        for first, last, words in spans:
            assert FIRST <= first <= last <= LAST and words, (name, first, last)
        holders[str(code_of[name])] = [list(span) for span in sorted(spans)]
    path = os.path.join(args.out, "borders.json")
    with open(path, encoding="utf-8") as fh:
        index = json.load(fh)
    index["holders"] = holders
    name_of = {str(code): name for name, code in code_of.items()}
    gaps = []
    for era in index["eras"]:
        for code in set(era["partOf"]) | {c for c in era["then"] if int(c) < FREE_FROM}:
            for year in range(era["from"], era["to"] + 1):
                if not any(a <= year <= b for a, b, _ in holders.get(code, [])):
                    gaps.append((name_of.get(code, code), year))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, separators=(",", ":"))
    spans = sum(len(v) for v in holders.values())
    print(f"holders: {len(holders)} countries, {spans} spans; years the pictures change hands with no words: "
          f"{len(gaps)}")
    for name, year in gaps:
        print(f"  no words: {name} {year}")


if __name__ == "__main__":
    main()
