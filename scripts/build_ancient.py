#!/usr/bin/env python3
"""Ancient continents and oceans for deep time (B3 contract §2.4, agreed by Owner 2026-11-22).

PREVIEW (disposable until Owner approves the B3 previews). One source for where they are: the same PALEOMAP
atlas we already ship (Scotese 2016, CC BY 4.0). Its plate model names every plate (`PALEOMAP_PlateModel.rot`:
101 North America, 201 South America, 301 Eurasia, 501 India, 701 Africa, 801 Australia, 802 East Antarctica...),
and deep.json already carries a plate map per age. A continent at an age = the land of a list of plates on that
age's map. The age ranges are English Wikipedia's (each page's lead), written in RANGES with the page.

Run (earth venv: numpy + Pillow):
    ../earth-data/.venv/bin/python scripts/build_ancient.py [--dir ../earth-data/derived/paleo]
Writes DIR/ancient.json:
    {"continents": [{id, name, sea, from, to, page}], "whole": [ids, most whole first],
     "ages": {"200": {"pangaea": {"k": [plate codes on that map], "at": [lat, lon]}, "panthalassa": {"at": ...}}}}
A plate code k is the k-th plate of deep.json `plates.ids` (as the plate maps store it).
"""
import argparse
import json
import os

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "..", "..", "earth-data", "derived", "paleo")

# (id, name, sea, from Ma, to Ma, Wikipedia page). "from" = formed (or the atlas's oldest map), "to" = split.
RANGES = [
    ("rodinia", "Rodinia", False, 900, 700, "https://en.wikipedia.org/wiki/Rodinia"),
    ("laurentia", "Laurentia", False, 700, 420, "https://en.wikipedia.org/wiki/Laurentia"),
    ("gondwana", "Gondwana", False, 550, 130, "https://en.wikipedia.org/wiki/Gondwana"),
    ("pangaea", "Pangaea", False, 335, 175, "https://en.wikipedia.org/wiki/Pangaea"),
    ("laurasia", "Laurasia", False, 175, 55, "https://en.wikipedia.org/wiki/Laurasia"),
    ("panthalassa", "Panthalassa", True, 335, 150, "https://en.wikipedia.org/wiki/Panthalassa"),
    ("tethys", "Tethys", True, 250, 35, "https://en.wikipedia.org/wiki/Tethys_Ocean"),
]
# A land point belongs to the most whole landmass standing then (contract §2.4): this order.
WHOLE = ["rodinia", "pangaea", "laurasia", "gondwana", "laurentia"]


def group(plate):
    """Which part of today's world a PALEOMAP plate is, by its id (the model's own numbering)."""
    if 190 <= plate <= 192:
        return None                      # peri-Laurentian / peri-Avalonian arcs
    if plate == 198:
        return "sam"                     # Precordillera terrane, South America
    if 100 <= plate < 200:
        return "nam"
    if 204 <= plate <= 259:
        return None                      # the Caribbean blocks (Chortis, Yucatan, Cuba...)
    if 200 <= plate < 300:
        return "sam"
    if 300 <= plate < 400:
        return "eur"
    if 400 <= plate < 500:
        return "sib"
    if plate in (501, 502):
        return "ind"
    if plate in (503, 508, 530, 531):
        return "arb"
    if 500 <= plate < 600:
        return "cim"                     # Turkey, Iran, Afghanistan blocks
    if 600 <= plate < 700:
        return "eas"                     # China, Indochina, Japan...
    if 700 <= plate < 800:
        return "afr"
    if 800 <= plate < 900:
        return "aus"                     # Australia, Antarctica, New Zealand, New Guinea
    return None                          # 9xx: ocean plates


GONDWANA = {"sam", "ind", "arb", "afr", "aus"}
MEMBERS = {
    "rodinia": GONDWANA | {"nam", "eur", "sib", "eas", "cim"},
    "laurentia": {"nam"},
    "gondwana": GONDWANA,
    "pangaea": GONDWANA | {"nam", "eur", "sib"},            # the China blocks joined after it broke up
    "laurasia": {"nam", "eur", "sib", "eas", "cim"},
}


def land_of(pic):
    """Land on a painted map: the sea is blue (deep 27,69,107; shallow 133,204,226)."""
    r, g, b = (pic[..., i].astype(int) for i in range(3))
    return ~((b > r + 25) & (b >= g))


def latlon(h, w):
    lat = 90 - (np.arange(h) + .5) / h * 180
    lon = (np.arange(w) + .5) / w * 360 - 180
    return np.meshgrid(lat, lon, indexing="ij")


def centre(mask, lat, lon):
    """The spherical mean of the pixels in mask, as [lat, lon] (area-weighted)."""
    wt = np.cos(np.radians(lat))[mask]
    la, lo = np.radians(lat[mask]), np.radians(lon[mask])
    x, y, z = (wt * np.cos(la) * np.cos(lo)).sum(), (wt * np.cos(la) * np.sin(lo)).sum(), (wt * np.sin(la)).sum()
    return [round(float(np.degrees(np.arctan2(z, np.hypot(x, y)))), 2), round(float(np.degrees(np.arctan2(y, x))), 2)]


def nearest_sea(sea, lat, lon, at):
    """The pixel of `sea` (any mask) nearest to [lat, lon]."""
    la, lo = np.radians(at[0]), np.radians(at[1])
    d = np.sin(np.radians(lat)) * np.sin(la) + np.cos(np.radians(lat)) * np.cos(la) * np.cos(np.radians(lon) - lo)
    d = np.where(sea, d, -2)
    y, x = np.unravel_index(np.argmax(d), d.shape)
    return [round(float(lat[y, x]), 2), round(float(lon[y, x]), 2)]


def unit(at):
    la, lo = np.radians(at[0]), np.radians(at[1])
    return np.array([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)])


def midpoint(a, b):
    m = unit(a) + unit(b)
    return [float(np.degrees(np.arctan2(m[2], np.hypot(m[0], m[1])))), float(np.degrees(np.arctan2(m[1], m[0])))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=DIR)
    args = ap.parse_args()
    deep = json.load(open(os.path.join(args.dir, "deep.json"), encoding="utf-8"))
    ids = deep["plates"]["ids"]
    groups = np.array([None] + [group(p) for p in ids], dtype=object)   # code k -> group (k = index + 1)
    out = {"what": "Ancient continents and oceans: where each one's land (or name) is on every deep-time map",
           "credit": "Plates and maps: PALEOMAP, C. R. Scotese 2016 (CC BY 4.0). Ages: English Wikipedia.",
           "preview": True,
           "continents": [{"id": i, "name": n, "sea": s, "from": f, "to": t, "page": p} for i, n, s, f, t, p in RANGES],
           "whole": WHOLE, "ages": {}}
    span = {i: (f, t) for i, _, _, f, t, _ in RANGES}
    for era in deep["eras"]:
        age = era["age"]
        if age == 0:
            continue
        plates = np.asarray(Image.open(os.path.join(args.dir, os.path.basename(era["smallPlates"]))))
        pic = np.asarray(Image.open(os.path.join(args.dir, os.path.basename(era["small"]))).convert("RGB"))
        land = land_of(pic) & (plates > 0)
        lat, lon = latlon(*plates.shape)
        row = {}
        codes = np.unique(plates[plates > 0])
        for cid, members in MEMBERS.items():
            f, t = span[cid]
            if not (t <= age <= f):
                continue
            ks = [int(k) for k in codes if groups[k] in members]
            mask = land & np.isin(plates, ks)
            if mask.sum() < 40:
                continue
            # Its name: at the middle of all its land, moved onto its nearest land (steady from map to map;
            # the largest piece alone jumped between Asia and North America for Laurasia).
            row[cid] = {"k": ks, "at": nearest_sea(mask, lat, lon, centre(mask, lat, lon))}
        sea = ~land
        if span["panthalassa"][1] <= age <= span["panthalassa"][0]:
            c = centre(land, lat, lon)   # the world ocean: across the globe from the middle of all the land
            row["panthalassa"] = {"at": nearest_sea(sea, lat, lon, [-c[0], c[1] + 180 if c[1] <= 0 else c[1] - 180])}
        if span["tethys"][1] <= age <= span["tethys"][0]:
            def land_centre(gs):
                ks = [int(k) for k in codes if groups[k] in gs]
                m = land & np.isin(plates, ks)
                return centre(m, lat, lon) if m.sum() > 20 else None
            north, south = land_centre({"eur", "cim"}), land_centre({"ind", "arb"})
            if north and south:
                row["tethys"] = {"at": nearest_sea(sea, lat, lon, midpoint(north, south))}
        out["ages"][str(age)] = row
        print(age, ", ".join(f"{k} {v['at']}" for k, v in row.items()))
    path = os.path.join(args.dir, "ancient.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    print("wrote", path, os.path.getsize(path), "bytes")


if __name__ == "__main__":
    main()
