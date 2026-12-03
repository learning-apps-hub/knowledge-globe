#!/usr/bin/env python3
"""Start Knowledge Globe on a scratch port and verify the released Explore app."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


PORT = int(os.environ.get("PORT", 8110))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSED = []
FAILED = []


def check(label, ok, detail=""):
    target = PASSED if ok else FAILED
    target.append(label)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{'' if ok or not detail else ' — ' + detail}")


def get(path):
    try:
        response = urllib.request.urlopen(f"http://localhost:{PORT}{path}", timeout=5)
        return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, str(error).encode()
    except Exception as error:
        return None, str(error).encode()


def wait_for_server(timeout=15):
    for _ in range(timeout * 2):
        if get("/")[0] == 200:
            return True
        time.sleep(.5)
    return False


process = None
try:
    print(f"Smoke test — Knowledge Globe (port {PORT})")
    try:
        urllib.request.urlopen(f"http://localhost:{PORT}/", timeout=1)
        check(f"Port {PORT} is free", False, "another process is listening")
        sys.exit(1)
    except Exception:
        pass

    # Questions the test sends are kept in a throwaway folder, never in the real list.
    ask_dir = tempfile.mkdtemp(prefix="kg-ask-test-")
    process = subprocess.Popen(
        ["python3", "run.py"], cwd=ROOT, env={**os.environ, "KG_ASK_DIR": ask_dir},
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    check("Server process starts", process.poll() is None)
    ready = wait_for_server()
    check(f"Server ready on port {PORT}", ready)

    if ready:
        print("\n--- Viewer and assets ---")
        status, viewer = get("/")
        check("GET / → 200", status == 200, f"got {status}")
        check("GET / serves Explore", b"Knowledge Globe \xe2\x80\x94 Explore" in viewer and b"api/graph" in viewer)
        status, alias = get("/explore")
        check("GET /explore remains an alias", status == 200 and alias == viewer, f"got {status}")

        for path, marker in (
            ("/static/vendor/three.module.min.js", b"WebGLRenderer"),
            ("/static/vendor/three.core.min.js", b"REVISION"),
            ("/static/sky.js", b"sunDir"),
        ):
            status, body = get(path)
            check(f"GET {path} → 200", status == 200 and marker in body, f"got {status}")

        print("\n--- One graph ---")
        status, body = get("/api/graph")
        check("GET /api/graph → 200", status == 200, f"got {status}")
        graph = json.loads(body) if status == 200 else {"points": [], "links": [], "kinds": {}, "starts": []}
        ids = {point["id"] for point in graph["points"]}
        check("graph has at least 500 topics", len(ids) >= 500, str(len(ids)))
        check("graph has at least 2,000 links", len(graph["links"]) >= 2000, str(len(graph["links"])))
        check("every link joins known topics with a known kind", all(
            link["from"] in ids and link["to"] in ids and link["kind"] in graph["kinds"]
            for link in graph["links"]
        ))
        check("every starting topic exists", all(point_id in ids for point_id in graph["starts"]))
        check("every link kind asks a question from both ends", all(
            kind.get("out") and kind.get("back") for kind in graph["kinds"].values()
        ))
        check("the old dummy subjects are gone", not ({"water", "singapore-oceanarium"} & ids))
        check("core geography is present", {
            "north-pole", "south-pole", "equator", "prime-meridian", "date-line",
            "asia", "pacific-ocean", "northern-hemisphere", "japan", "tokyo",
        } <= ids)
        pinned = [point["visual"] for point in graph["points"] if isinstance(point.get("visual"), dict)]
        check("pinned pictures carry Commons page, credit and licence", all(
            visual.get("page", "").startswith("https://commons.wikimedia.org/wiki/File:")
            and visual.get("credit") and visual.get("licence") for visual in pinned
        ))

        facts = [fact for point in graph["points"] for fact in point.get("facts", [])]
        check("at least 1,000 facts on topics", len(facts) >= 1000, str(len(facts)))
        check("every fact has a key, words to read and a Wikidata or World Bank source", all(
            fact.get("key") and fact.get("text")
            and fact.get("source", "").startswith(("https://www.wikidata.org/wiki/Q", "https://query.wikidata.org/#",
                                                   "https://data.worldbank.org/indicator/"))
            for fact in facts
        ))
        check("a World Bank fact names the World Bank and its licence", all(
            (fact.get("from"), fact.get("licence")) == ("World Bank", "CC BY 4.0")
            for fact in facts if fact.get("source", "").startswith("https://data.worldbank.org/")
        ))
        dated = [fact for fact in facts if fact.get("by_year")]
        check("at least 500 facts hold their values through the years", len(dated) >= 500, str(len(dated)))
        check("a fact through the years has a number for each year it names", all(
            year.isdigit() and isinstance(value, (int, float))
            for fact in dated for year, value in fact["by_year"].items()
        ))
        money = [fact for fact in facts if fact["key"] in ("gdp", "gdp-each") and fact.get("by_year")]
        check("GDP and GDP for each person follow the years for at least 150 countries each", all(
            sum(fact["key"] == key and len(fact["by_year"]) >= 20 for fact in money) >= 150
            for key in ("gdp", "gdp-each")
        ), str(len(money)))
        heads = [fact for fact in facts if fact["key"] == "head" and fact.get("spans")]
        check("at least 150 countries hold their heads of state through the years", len(heads) >= 150, str(len(heads)))
        check("a head-of-state span is [first year, last year or none, name, Wikidata item]", all(
            isinstance(span[0], int) and (span[1] is None or isinstance(span[1], int) and span[1] >= span[0])
            and span[2] and str(span[3]).startswith("Q") and span[4:] in ([], ["P39"])
            for fact in heads for span in fact["spans"]
        ))
        check("a head of state still in office is today's head of state", all(
            span[2] in fact["value"] or span[4:] == ["P39"]
            for fact in heads for span in fact["spans"] if span[1] is None
        ))
        check("the facts theme doors compare are there (GDP, highest point, government)", all(
            sum(fact["key"] == key for fact in facts) >= 150 for key in ("gdp", "highest", "government", "began")
        ))
        check("every flag picture carries Commons page, credit and licence", all(
            fact.get("src") and fact.get("page", "").startswith("https://commons.wikimedia.org/wiki/File:")
            and fact.get("credit") and fact.get("licence") for fact in facts if fact["key"] == "flag"
        ))
        by_id = {point["id"]: point for point in graph["points"]}
        doors = [door for point in graph["points"] for door in point.get("themes", [])]
        check("at least 800 theme doors on topics", len(doors) >= 800, str(len(doors)))
        check("every theme door has words, a title and its Wikipedia page", all(
            door.get("key") in ("geography", "history", "culture", "economy") and door.get("title")
            and door.get("text") and door.get("source", "").startswith("https://en.wikipedia.org/wiki/")
            for door in doors
        ))
        check("every theme picture has a credit, a licence and its Commons page", all(
            door["picture"].get("src") and door["picture"].get("credit") and door["picture"].get("licence")
            and door["picture"].get("page", "").startswith("https://commons.wikimedia.org/wiki/File:")
            for door in doors if door.get("picture")
        ))
        subs = [(point, door) for point in graph["points"] for door in point.get("subs", [])]
        check("every sub-theme door names its theme, has words, a title and its Wikipedia page", all(
            door.get("under") in ("facts", "geography", "history", "culture", "economy") and door.get("key")
            and door.get("title") and door.get("text")
            and door.get("source", "").startswith("https://en.wikipedia.org/wiki/") for _, door in subs
        ), str(len(subs)))
        check("sub-theme doors sit only on topics with theme doors", all(point.get("themes") for point, _ in subs))
        check("theme doors sit only on countries and territories", all(
            point.get("status") for point in graph["points"] if point.get("themes")
        ))
        check("facts sit only on countries and territories", all(
            point.get("status") for point in graph["points"] if point.get("facts")
        ))
        check("held flags stay off (Owner decides each)", not any(
            fact["key"].startswith("flag") for held in ("afghanistan", "new-caledonia", "spratly-islands")
            for fact in by_id.get(held, {}).get("facts", [])
        ))

        print("\n--- Hardening (audit R11) ---")
        page = urllib.request.urlopen(f"http://localhost:{PORT}/", timeout=5)
        check("pages carry X-Content-Type-Options: nosniff", page.headers.get("X-Content-Type-Options") == "nosniff")
        check("the viewer declares a Content-Security-Policy",
              b'http-equiv="Content-Security-Policy"' in page.read())

        print("\n--- Removed content and traversal guards ---")
        for path in (
            "/api/subjects", "/api/subjects/water", "/api/subjects/singapore-oceanarium",
            "/api/subjects/..%2f..%2fetc%2fpasswd", "/static/../server.py", "/earth/../../run.py",
        ):
            status, _ = get(path)
            check(f"GET {path} → 404", status == 404, f"got {status}")

        print("\n--- Earth bundle ---")
        status, body = get("/earth/manifest.json")
        check("GET /earth/manifest.json → 200", status == 200, f"got {status}")
        manifest = json.loads(body) if status == 200 else {"files": {}, "layers": []}
        check("every Earth layer carries credit and licence", all(
            layer.get("credit") and layer.get("licence") for layer in manifest["layers"]
        ))
        for key in ("day4096", "pack4096", "stars", "moon", "areas", "geo"):
            status, asset = get(f"/earth/{manifest['files'].get(key, 'missing')}")
            check(f"Earth asset {key} is served", status == 200 and len(asset) > 1000, f"got {status}")

        # Other languages (Owner, 2026-11-17): Chinese and Polish, each one file; any other code is refused.
        for code, brazil in (("zh", "巴西"), ("pl", "Brazylia")):
            status, body = get(f"/api/lang/{code}.json")
            said = json.loads(body) if status == 200 else {}
            check(f"language {code} is served with names and words",
                  said.get("names", {}).get("brazil") == brazil and len(said.get("words", {})) > 500,
                  f"got {status}, {len(said.get('words', {}))} words")
            check(f"language {code} names the heads of state through the years",
                  len(said.get("people", {})) >= (500 if code == "zh" else 20)
                  and all(item.startswith("Q") and name for item, name in said.get("people", {}).items()),
                  f"{len(said.get('people', {}))} people")
        status, _ = get("/api/lang/xx.json")
        check("an unknown language is refused", status == 404, f"got {status}")

        print("\n--- Ask box: the one write (Owner, 2026-11-19) ---")

        def post(path, body, kind="application/json", origin=None):
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            headers = {"Content-Type": kind}
            if origin:
                headers["Origin"] = origin
            request = urllib.request.Request(f"http://localhost:{PORT}{path}", data=data, headers=headers)
            try:
                answer = urllib.request.urlopen(request, timeout=5)
                return answer.status, answer.read()
            except urllib.error.HTTPError as error:
                return error.code, error.read()

        kept_file = os.path.join(ask_dir, "questions.jsonl")
        status, body = post("/api/ask", {
            "q": "  what did\tT-Rex sound like?\n", "lang": "en", "thing": "tyrannosaurus", "ask": "sound",
            "name": "must not be kept", "ua": "must not be kept"})
        check("a question is kept", status == 200 and json.loads(body) == {"kept": True}, f"got {status} {body!r}")
        lines = open(kept_file, encoding="utf-8").read().splitlines() if os.path.exists(kept_file) else []
        line = json.loads(lines[0]) if lines else {}
        check("kept line holds only day, words, language, thing, question",
              len(lines) == 1 and sorted(line) == ["ask", "day", "lang", "q", "thing"]
              and line["q"] == "what did T-Rex sound like?" and len(line["day"]) == 10, str(line))
        check("the list is readable by its owner only", lines and oct(os.stat(kept_file).st_mode & 0o777) == "0o600")
        status, _ = post("/api/ask", {"q": "x" * 5000})
        check("an over-long request is refused", status == 413, f"got {status}")
        status, _ = post("/api/ask", {"q": "y" * 400})
        long_line = json.loads(open(kept_file, encoding="utf-8").read().splitlines()[-1])
        check("a long question is cut to 200 characters", status == 200 and len(long_line["q"]) == 200)
        for label, args in (
            ("no question", ({"lang": "en"},)), ("an empty question", ({"q": " "},)),
            ("a body that is not JSON", (b"q=hello",)), ("a list", (["hello"],)),
        ):
            status, _ = post("/api/ask", *args)
            check(f"{label} is refused", status == 400, f"got {status}")
        status, _ = post("/api/ask", b"q=hello", kind="application/x-www-form-urlencoded")
        check("a form post is refused", status == 415, f"got {status}")
        status, _ = post("/api/ask", {"q": "from elsewhere"}, origin="http://example.org")
        check("a post from another site is refused", status == 403, f"got {status}")
        status, _ = post("/api/ask", {"q": "same site"}, origin=f"http://localhost:{PORT}")
        check("a post from this site's own page is taken", status == 200, f"got {status}")
        status, _ = post("/api/graph", {"q": "hello"})
        check("no other address takes a post", status == 404, f"got {status}")
        status, _ = get("/api/ask")
        check("the kept questions cannot be read back", status == 404, f"got {status}")
        check("nothing else was kept", len(open(kept_file, encoding="utf-8").read().splitlines()) == 3)
finally:
    if process:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        stderr = process.stderr.read().decode(errors="replace") if process.stderr else ""
        if stderr.strip():
            print(f"\n--- Server stderr ---\n{stderr.strip()}")

print(f"\nResults: {len(PASSED)} passed, {len(FAILED)} failed")
if FAILED:
    print(f"Failed: {', '.join(FAILED)}")
    sys.exit(1)
print("All checks passed.")
