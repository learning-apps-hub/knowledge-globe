#!/usr/bin/env python3
"""The public site's live pictures: the last day's real clouds and yesterday's sea ice.

The public site is static (GitHub Pages): nothing there can fetch a new cloud
picture every hour. So a scheduled job in the public repo (.github/workflows/live.yml)
runs this every hour and keeps the result on that repo's `live` branch, apart
from the site itself. The viewer reads it from there (the address build_pages.py
writes into the page), and keeps the one-day clouds whenever it cannot.

    python3 scripts/build_live.py --out live

`--out` holds what the last run left (the job puts the `live` branch there), so
only the new hour is downloaded. It ends up holding

    clouds/clouds.json, clouds-<hour>.jpg, flow-<hour>.png    as scripts/build_clouds.py makes them
    clouds/clouds-<hour>-1024.jpg                             half-width copies, for phones (a quarter of the bytes)
    ice/ice-now-<day>.png, ice/now.json                       yesterday's sea ice (scripts/build_ice.py)

Needs Pillow, numpy and h5py, like build_clouds.py. Prints `changed=yes` or
`changed=no` as its last line, so the job only pushes when there is something new.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_clouds  # noqa: E402
import build_ice  # noqa: E402

SMALL_WIDTH, SMALL_HEIGHT = 1024, 512


def listing(out_dir):
    """Every file held with its size and, for the two lists, its content: what a change means."""
    digest = hashlib.sha256()
    for folder, _, names in sorted(os.walk(out_dir)):
        if ".git" in folder.split(os.sep):
            continue
        for name in sorted(names):
            path = os.path.join(folder, name)
            digest.update(f"{os.path.relpath(path, out_dir)}:{os.path.getsize(path)}\n".encode())
            if name.endswith(".json"):
                with open(path, "rb") as fh:
                    digest.update(fh.read())
    return digest.hexdigest()


def small_copies(clouds_dir):
    """A half-width copy of each hour for phones, listed as `small`; copies of dropped hours go."""
    from PIL import Image

    index_path = os.path.join(clouds_dir, "clouds.json")
    with open(index_path, encoding="utf-8") as fh:
        index = json.load(fh)
    wanted = set()
    for hour in index.get("hours", []):
        name = os.path.basename(hour["file"])[:-len(".jpg")] + "-1024.jpg"
        wanted.add(name)
        target = os.path.join(clouds_dir, name)
        if not os.path.isfile(target):
            with Image.open(os.path.join(clouds_dir, os.path.basename(hour["file"]))) as picture:
                picture.resize((SMALL_WIDTH, SMALL_HEIGHT), Image.LANCZOS).save(
                    target + ".part", "JPEG", quality=80, optimize=True)
            os.replace(target + ".part", target)
        hour["small"] = f"clouds/{name}"
    for name in os.listdir(clouds_dir):
        if name.endswith("-1024.jpg") and name not in wanted:
            os.remove(os.path.join(clouds_dir, name))
    with open(index_path + ".part", "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
    os.replace(index_path + ".part", index_path)
    return len(wanted)


def ice_now(ice_dir):
    """Yesterday's sea ice and the one line that names it. The months stay with the site itself."""
    os.makedirs(ice_dir, exist_ok=True)
    name = build_ice.build_now(ice_dir, dt.datetime.now(dt.timezone.utc).date())
    if not name:
        return None
    stamp = name[8:16]
    now = {"day": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}", "file": f"ice/{name}"}
    with open(os.path.join(ice_dir, "now.json.part"), "w", encoding="utf-8") as fh:
        json.dump(now, fh)
    os.replace(os.path.join(ice_dir, "now.json.part"), os.path.join(ice_dir, "now.json"))
    return now["day"]


def build(out_dir):
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    before = listing(out_dir)
    # build_clouds.py writes <earth>/derived/clouds and downloads into <earth>/source: give it a
    # throwaway <earth> whose `derived` is the live folder.
    with tempfile.TemporaryDirectory() as earth_dir:
        os.symlink(out_dir, os.path.join(earth_dir, "derived"))
        result = build_clouds.build(earth_dir)
    if result == 0:
        print(f"Phone copies: {small_copies(os.path.join(out_dir, 'clouds'))}")
    try:
        print(f"Sea ice now: {ice_now(os.path.join(out_dir, 'ice'))}")
    except Exception as error:   # NSIDC late or a bad file: the next hour tries again, the clouds still go out
        print(f"Sea ice: not this time ({error})")
    print(f"changed={'yes' if listing(out_dir) != before else 'no'}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, help="the live folder (what the last run left, if anything)")
    args = parser.parse_args()
    return build(args.out)


if __name__ == "__main__":
    sys.exit(main())
