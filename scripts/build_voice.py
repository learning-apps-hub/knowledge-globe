"""Make the card voices: each topic's name and one line as a small MP3 clip, per language.

Owner 20 Nov: free voice program on our server first, tap the NAME on the card to hear it, no speaker button,
no auto-read, nothing leaves the server. Owner 1 Dec: English Cori, Chinese Chaowen, Polish Gosia; the name and
one line; no spend.

Piper (GPL-3.0) runs only here, to make the files; the app plays plain MP3. Voice data: Cori public domain
(LibriVox), Chaowen CC0, Gosia CC0.

The voices and g2pW (the Chinese reading data) are one shared read-only copy for every app on the server
(architecture, 2 Dec; SOP voice-piper.md): ~/.cache/piper/voices and ~/.cache/piper/g2pW. g2pW is read from the
working directory, so run from app/ with a g2pW symlink there (gitignored).

    venv/bin/pip install "piper-tts[zh]" lameenc
    ls ~/.cache/piper/voices/*.onnx      # there already? skip the download
    venv/bin/python -m piper.download_voices --data-dir ~/.cache/piper/voices \
        en_GB-cori-high zh_CN-chaowen-medium pl_PL-gosia-medium
    ln -s ~/.cache/piper/g2pW g2pW
    venv/bin/python scripts/build_voice.py [--only id,id] [--lang en,zh,pl] [--dry-run]

A clip is remade only when its words change (the index keeps a hash of the words read). Clips whose topic is
gone are deleted.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import geography, graph, language  # noqa: E402
from app.server import EARTH_DIR  # noqa: E402

OUT = ROOT / "app" / "static" / "voice"
VOICE_DIR = Path(os.path.expanduser(os.environ.get("KG_VOICE_DIR", "~/.cache/piper/voices")))
VOICES = {"en": "en_GB-cori-high", "zh": "zh_CN-chaowen-medium", "pl": "pl_PL-gosia-medium"}
STOP = {"en": ". ", "zh": "。", "pl": ". "}
KBPS = 40


def words_for(code, points):
    """The words each card says in this language, as the card shows them (explore.html cardIn)."""
    d = {"words": {}, "names": {}} if code == "en" else language.build(code)
    said = {}
    for p in points:
        name, line = p.get("name"), p.get("line")
        if not name:
            continue
        if code == "en":
            n, said_line = name, line
        else:
            n = d["names"].get(p["id"]) or d["words"].get(name)
            said_line = d["words"].get(line) if line else None
            if not n:
                continue   # no name in this language: the English would come out in a wrong voice
        n = n.rstrip(" .。")
        text = n + (STOP[code] + said_line.strip() if said_line else "")
        said[p["id"]] = text
    return said


def mp3(voice, text):
    import lameenc
    pcm = bytearray()
    rate = voice.config.sample_rate
    for chunk in voice.synthesize(text):
        pcm += chunk.audio_int16_bytes
        rate = chunk.sample_rate
    enc = lameenc.Encoder()
    enc.set_bit_rate(KBPS)
    enc.set_in_sample_rate(rate)
    enc.set_channels(1)
    enc.set_quality(2)
    return bytes(enc.encode(bytes(pcm)) + enc.flush())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default=",".join(VOICES))
    ap.add_argument("--only", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    points = graph.build(geography.load(EARTH_DIR))["points"]
    only = set(filter(None, a.only.split(",")))
    index_path = OUT / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    for code in a.lang.split(","):
        said = words_for(code, points)
        old = index.get(code, {})
        new = {pid: hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest()[:10] for pid, text in said.items()}
        todo = [pid for pid in said if (not only or pid in only)
                and (old.get(pid) != new[pid] or not (OUT / code / f"{pid}.mp3").exists())]
        gone = [pid for pid in old if pid not in said]
        print(f"{code}: {len(said)} clips, {len(todo)} to make, {len(gone)} to delete", flush=True)
        if a.dry_run:
            continue
        (OUT / code).mkdir(parents=True, exist_ok=True)
        from piper import PiperVoice
        voice = PiperVoice.load(str(VOICE_DIR / f"{VOICES[code]}.onnx"))
        t0 = time.time()
        for i, pid in enumerate(todo, 1):
            (OUT / code / f"{pid}.mp3").write_bytes(mp3(voice, said[pid]))
            if i % 50 == 0:
                print(f"  {code} {i}/{len(todo)} {time.time() - t0:.0f}s", flush=True)
        for pid in gone:
            (OUT / code / f"{pid}.mp3").unlink(missing_ok=True)
        keep = {pid: h for pid, h in old.items() if pid in said}
        keep.update({pid: new[pid] for pid in todo})
        index[code] = dict(sorted(keep.items()))
        index_path.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
