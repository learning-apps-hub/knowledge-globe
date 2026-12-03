#!/usr/bin/env python3
"""Dinosaur finds and silhouettes for deep time (B3 contract §2.5, agreed by Owner 2026-11-22).

PREVIEW (disposable until Owner approves the B3 previews). Input: data/dinos.json, the hand-checked dates table.
Three open sources, checked live when this runs (licence rule, REFERENCE.md §5):
  - Paleobiology Database (CC0): every certain find (`idqual=certain`) with its place today and its rock's age.
    A find is kept when its age overlaps the animal's dates in the table (PBDB's own ranges are stretched by old
    identifications; audit 2026-11-21 trap 1). The viewer moves each find back with our plate model (pick 8).
  - PhyloPic: one silhouette per animal, CC0 / public domain first, then CC BY, then CC BY-SA; never NC/ND.
    Saved next to the maps (the viewer fetches nothing from the internet).
  - Wikidata (CC0): names in zh / pl and the picture (P18), with its Commons credit and licence.

Run (stdlib only):  python3 scripts/build_dinos.py [--dir ../earth-data/derived/paleo]
Writes DIR/dinos.json:
    {"what", "credit", "licence", "checked",
     "animals": {id: {"from", "to", "finds": [[lat, lon, oldest Ma, youngest Ma, "CC"], ...],
                      "sil": "sil/<id>.svg", "sil_w_h": w / h, "sil_credit", "sil_licence", "sil_page"}}}
and DIR/sil/<id>.svg, plus data/dinos-wikidata.json (names + pictures for the topics in graph_extra.json).
"""
import argparse
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
TABLE = os.path.join(ROOT, "data", "dinos.json")
WIKIDATA_OUT = os.path.join(ROOT, "data", "dinos-wikidata.json")
DIR = os.path.join(ROOT, "..", "earth-data", "derived", "paleo")
UA = {"User-Agent": "knowledge-globe-build/1.0 (educational globe for children)"}
PBDB = "https://paleobiodb.org/data1.2/occs/list.json"
PHYLOPIC = "https://api.phylopic.org"
# PhyloPic licences we may use, best first (licence rule: never NonCommercial or NoDerivs).
LICENCES = [
    ("publicdomain/zero", "CC0 1.0"),
    ("publicdomain/mark", "Public domain"),
    ("licenses/by/4.0", "CC BY 4.0"),
    ("licenses/by/3.0", "CC BY 3.0"),
    ("licenses/by-sa", "CC BY-SA"),
]


def get(url, raw=False, tries=6):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as response:  # nosec B310
                body = response.read()
            return body if raw else json.loads(body)
        except urllib.error.HTTPError as error:   # a busy source (Wikimedia: 429 + Retry-After): wait as asked
            if attempt == tries - 1 or error.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(float(error.headers.get("Retry-After") or 5) + 1)
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(2 + attempt * 3)


def finds(animal):
    """PBDB's certain finds of the animal whose rock age overlaps the table's dates: [lat, lon, old, young, cc]."""
    query = {"base_name": animal["pbdb"], "idqual": "certain", "show": "coords,loc,class", "limit": "all"}
    records = get(f"{PBDB}?{urllib.parse.urlencode(query)}")["records"]
    drop = [d.lower() for d in animal.get("drop", [])]
    kept, seen = [], set()
    for record in records:
        name = (record.get("tna") or "").lower()
        if any(d in name for d in drop) or record.get("lat") is None:
            continue
        old, young = float(record["eag"]), float(record["lag"])
        if young > animal["from"] or old < animal["to"]:
            continue
        lat, lon = round(float(record["lat"]), 2), round(float(record["lng"]), 2)
        key = (lat, lon, old, young)
        if key in seen:   # several finds of one place and rock: one find for the map
            continue
        seen.add(key)
        kept.append([lat, lon, old, young, record.get("cc2", "")])
    return kept, len(records)


def silhouette(animal, out_dir):
    """The best-licensed PhyloPic silhouette under the animal's name: saved as sil/<id>.svg."""
    # Without `page`, PhyloPic answers with its current build (a page needs one).
    build = get(f"{PHYLOPIC}/images?{urllib.parse.urlencode({'filter_name': animal['phylopic'].lower()})}")["build"]
    query = {"build": build, "filter_name": animal["phylopic"].lower(), "page": 0, "embed_items": "true"}
    items = get(f"{PHYLOPIC}/images?{urllib.parse.urlencode(query)}").get("_embedded", {}).get("items", [])
    best = None
    for item in items:
        href = item["_links"]["license"]["href"]
        rank = next((i for i, (part, _) in enumerate(LICENCES) if part in href), None)
        vector = item["_links"].get("vectorFile", {})
        if rank is None or not vector.get("href"):
            continue
        if best is None or rank < best[0]:
            best = (rank, item, vector)
    if best is None:
        return None
    rank, item, vector = best
    svg = get(vector["href"], raw=True).decode("utf-8")
    svg = re.sub(r"<\?xml.*?\?>|<!--.*?-->", "", svg, flags=re.S).strip()
    os.makedirs(os.path.join(out_dir, "sil"), exist_ok=True)
    with open(os.path.join(out_dir, "sil", f"{animal['id']}.svg"), "w", encoding="utf-8") as fh:
        fh.write(svg)
    w, h = (float(x) for x in vector["sizes"].split("x"))
    uuid = item["_links"]["self"]["href"].split("/")[2].split("?")[0]
    return {"sil": f"sil/{animal['id']}.svg", "sil_w_h": round(w / h, 3),
            "sil_credit": item.get("attribution") or "PhyloPic contributor",
            "sil_licence": LICENCES[rank][1], "sil_page": f"https://www.phylopic.org/images/{uuid}"}


def wikidata(animal):
    """Names (zh, pl) and the picture (P18, with its Commons credit and licence) of the animal's Wikidata item."""
    query = {"action": "wbgetentities", "sites": "enwiki", "titles": animal["name"], "props": "labels|claims",
             "languages": "en|zh-hans|zh-cn|zh|pl", "format": "json"}
    entity = next(iter(get(f"https://www.wikidata.org/w/api.php?{urllib.parse.urlencode(query)}")["entities"].values()))
    labels = {k: v["value"] for k, v in entity.get("labels", {}).items()}
    zh = labels.get("zh-hans") or labels.get("zh-cn") or labels.get("zh")
    out = {"qid": entity["id"], "zh": zh, "pl": labels.get("pl")}
    pictures = entity.get("claims", {}).get("P18", [])
    if pictures:
        name = pictures[0]["mainsnak"]["datavalue"]["value"]
        info = {"action": "query", "titles": f"File:{name}", "prop": "imageinfo", "iiprop": "url|extmetadata",
                "iiurlwidth": 500, "format": "json"}
        page = next(iter(get(f"https://commons.wikimedia.org/w/api.php?{urllib.parse.urlencode(info)}")
                         ["query"]["pages"].values()))
        meta = page["imageinfo"][0]
        ext = meta.get("extmetadata", {})
        artist = re.sub(r"<[^>]+>", "", ext.get("Artist", {}).get("value", "")).strip()
        out["visual"] = {"src": (meta.get("thumburl") or meta["url"]).split("?")[0], "page": meta["descriptionurl"],
                         "credit": artist or "Wikimedia Commons",
                         "licence": ext.get("LicenseShortName", {}).get("value", "")}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dir", default=DIR)
    args = parser.parse_args()
    with open(TABLE, encoding="utf-8") as fh:
        table = json.load(fh)
    animals, names = {}, {}
    for animal in table["animals"]:
        kept, asked = finds(animal)
        entry = {"from": animal["from"], "to": animal["to"], "finds": kept}
        try:
            sil = silhouette(animal, args.dir)
        except urllib.error.HTTPError as error:   # PhyloPic has no image under that name: none, said below
            print(f"  {animal['id']}: no silhouette under {animal['phylopic']!r} ({error.code})")
            sil = None
        if sil:
            entry.update(sil)
        animals[animal["id"]] = entry
        names[animal["id"]] = wikidata(animal)
        print(f"{animal['id']:17} finds {len(kept):4} of {asked:4}  silhouette {sil and sil['sil_licence']}"
              f" ({sil and sil['sil_credit']})  zh {names[animal['id']]['zh']}  pl {names[animal['id']]['pl']}"
              f"  picture {names[animal['id']].get('visual', {}).get('licence')}")
        time.sleep(.5)
    out = {"what": "Dinosaur fossil finds (certain identifications) and silhouettes",
           "credit": "Paleobiology Database (paleobiodb.org); silhouettes PhyloPic (phylopic.org), each credited",
           "licence": "PBDB data CC0; silhouettes per image", "checked": time.strftime("%Y-%m-%d"),
           "animals": animals}
    with open(os.path.join(args.dir, "dinos.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    with open(WIKIDATA_OUT, "w", encoding="utf-8") as fh:
        json.dump(names, fh, ensure_ascii=False, indent=1)
    print("wrote", os.path.join(args.dir, "dinos.json"), os.path.getsize(os.path.join(args.dir, "dinos.json")), "bytes")


if __name__ == "__main__":
    main()
