import json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
cfg = json.loads(Path("sources.json").read_text(encoding="utf8")); now = datetime.now(timezone.utc)
out = {"now": now.isoformat()}
for k, v in cfg.items():
    it, er = build.collect(v, now)
    out[k] = {"items": [{**i, "date": i["date"] and i["date"].isoformat()} for i in it], "errors": er}
Path("items.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf8")
