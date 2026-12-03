#!/usr/bin/env python3
"""What readers asked that the app could not answer (Ask box v1; Owner, 2026-11-19).

Reads the list the server keeps on the home network (`<KG_ASK_DIR>/questions.jsonl`, default `../ask-data/`)
and prints it grouped, most asked first, so Larry can bring Owner a batch ("12 asked what dinosaurs eat") and
she can decide what to add next. Reads only; run it on the server.

    python3 scripts/ask_report.py                 # everything kept
    python3 scripts/ask_report.py --since 2026-11-20
"""
import argparse
import collections
import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASK_DIR = os.environ.get("KG_ASK_DIR") or os.path.join(os.path.dirname(REPO), "ask-data")


def read(path, since=None):
    """The kept lines, oldest first; a line that is not a kept question is skipped."""
    lines = []
    if not os.path.exists(path):
        return lines
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            kept = isinstance(line, dict) and isinstance(line.get("q"), str)
            if kept and (not since or line.get("day", "") >= since):
                lines.append(line)
    return lines


def report(lines):
    """Text: one block per (thing, question) the matcher found, most asked first, with the words typed."""
    groups = collections.defaultdict(list)
    for line in lines:
        key = (line.get("thing") or "(no thing found)", line.get("ask") or "(no question word found)")
        groups[key].append(line["q"])
    out = [f"{len(lines)} question(s) kept, {len(groups)} group(s)"]
    for (thing, ask), asked in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        out.append(f"\n{len(asked)} x  {thing} / {ask}")
        for words, count in collections.Counter(asked).most_common(8):
            out.append(f"      {count} x  {words}")
    return "\n".join(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--since", metavar="YYYY-MM-DD", help="only questions kept on or after this day")
    args = parser.parse_args()
    print(report(read(os.path.join(ASK_DIR, "questions.jsonl"), args.since)))
