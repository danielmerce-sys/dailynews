"""Prueba las fuentes candidatas (candidates.txt) y escribe probe.json."""
import json, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin
from html import unescape
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build

now = datetime.now(timezone.utc)

def get(u):
    r = urllib.request.Request(u, headers={"User-Agent": "DailyNewsPanel/1.0"})
    with urllib.request.urlopen(r, timeout=20) as f:
        return f.read(5_000_000), f.geturl()

def test(u, name):
    res = {"url": u}
    try:
        raw, final = get(u)
        if final != u:
            res["final"] = final
        try:
            it = build.parse_feed(raw, {"name": name})
        except Exception as e:
            return {**res, "error": f"XML: {e}", "head": raw[:120].decode("utf8", "replace")}
        d = [i["date"] for i in it if i["date"]]
        res.update(items=len(it), dated=len(d), recent=sum(now - x <= timedelta(hours=30) for x in d),
                   newest=max(d).isoformat() if d else None,
                   summary=round(sum(len(i["summary"]) for i in it) / max(len(it), 1)),
                   sample=[i["title"] for i in it[:4]])
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {e}"
    return res

def discover(home):
    try:
        raw, final = get(home)
    except Exception as e:
        return [], f"{type(e).__name__}: {e}"
    out = []
    for tag in re.findall(r"<link\b[^>]*>", raw.decode("utf8", "replace"), re.I):
        if re.search(r"application/(rss|atom)\+xml", tag, re.I):
            m = re.search(r"href=[\"']?([^\"'\s>]+)", tag, re.I)
            if m:
                out.append(urljoin(final, unescape(m[1])))
    return [u for u in dict.fromkeys(out) if "comments" not in u][:4], None

def run(line):
    sec, name, home, urls = line.split("|", 3)
    urls = urls.split()
    r = {"section": sec, "name": name, "tests": [test(u, name) for u in urls]}
    if home and not any(t.get("items") for t in r["tests"]):
        found, err = discover(home)
        r["home_error"] = err
        r["tests"] += [test(u, name) for u in found if u not in urls]
    return r

lines = [l for l in Path("candidates.txt").read_text(encoding="utf8").splitlines() if l and l[0] != "#"]
with ThreadPoolExecutor(12) as ex:
    Path("probe.json").write_text(json.dumps(list(ex.map(run, lines)), ensure_ascii=False, indent=1), encoding="utf8")
