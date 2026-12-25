mkdir -p shots; python3 scripts/probe.py; mv probe.json shots/
sed -i 's/, now)$/, now, 168 if k == "local" else 1)/;s/for k, v in cfg.items()/for k, v in [("local", cfg["local"])]/;s#Path("items.json")#Path("shots/items.json")#' scripts/dump.py
sed -i 's/^MAX_PER_SOURCE = .*/MAX_PER_SOURCE = 200/' scripts/build.py; python3 scripts/dump.py
