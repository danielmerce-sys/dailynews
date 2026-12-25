#!/usr/bin/env python3
"""Genera docs/data.json: agrupa noticias iguales de distintos medios y elige la mejor.

Solo usa la librería estándar (coste cero). Los criterios de elección son
explícitos para poder explicar al lector por qué se eligió cada noticia.
"""
import gzip, json, math, re, sys, time, unicodedata, urllib.error, urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOP = set("""el la los las un una unos unas de del al y e o u a en con por para que se su sus lo le les es son
ha han fue ser como mas pero sus este esta estos estas ese esa tras sobre entre sin ya no si hay muy
el els les un una uns unes i o amb per que es son del dels al als ha han com mes pero seu seva aquest aquesta
sobre entre sense ja no hi molt""".split())
CLICKBAIT = re.compile(r"\b(increible|brutal|alucinante|no te vas a creer|asi es|te contamos|lo que no sabias|"
                       r"viral|impactante|escandalo|bomba|sorpresa)\b")


# Municipios del Maresme y Barcelona, para filtrar los medios de ámbito catalán en la sección local.
PLACES = re.compile(r"\b(barcelona|barcelones[ae]?s?|bcn|maresme|mataro|mataroni\w*|alella|arenys|argentona|cabrera de mar|"
                    r"cabrils|caldes d.estrac|caldetes|caldetas|calella|canet de mar|dosrius|malgrat|masnou|montgat|orrius|"
                    r"palafolls|pineda de mar|premia|sant andreu de llavaneres|llavaneres|sant cebria|sant iscle|"
                    r"sant pol de mar|sant vicenc de montalt|santa susanna|teia|tiana|tordera|vilassar|"
                    r"eixample|raval|poblenou|sagrada familia|montjuic|sants|nou barris|badalona|rodalies|r1)\b")
FOOTBALL = re.compile(r"\b(barca|fc barcelona|futbol|fichajes?|fitxatges?|laliga|champions|flick|camp nou|copa del rey|"
                      r"copa del rei|gol(es|s)?|lamine|pedri|raphinha|laporta|espanyol|delantero|davanter|partido|partit)\b")
MAX_PER_SOURCE = 60

# Zonas de la sección local, de la más concreta a la más amplia. Lo que no encaja en otra va a Barcelona.
ZONES = ("viles", "mataro", "maresme", "barcelona")
ZONE_HOURS = {"viles": 168, "mataro": 48, "maresme": 48, "barcelona": 30}  # en los pueblos se publica menos
ZONE_PLACES = {
    "viles": re.compile(r"\b(llavaneres|sant vicenc de montalt|san vicente de montalt|caldes d.estrac|caldetes|caldetas)\b"),
    "mataro": re.compile(r"\b(mataro|mataroni\w*)\b"),
    "maresme": re.compile(r"\b(maresme|alella|arenys|argentona|cabrera de mar|cabrils|calella(?! de palafrugell)|canet de mar|"
                          r"dosrius|malgrat de mar|masnou|montgat|orrius|palafolls|pineda de mar|premia de (mar|dalt)|"
                          r"sant cebria de vallalta|sant iscle de vallalta|sant pol de mar|santa susanna|teia|tiana|tordera|"
                          r"vilassar)\b"),
    "barcelona": re.compile(r"\b(barcelona|barceloni\w*|bcn|badalona|eixample|raval|poblenou|sagrada familia|montjuic|"
                            r"sants|nou barris)\b"),
}
# Páginas automáticas que devuelve el buscador y no son noticias.
NOT_NEWS = re.compile(r"^resultados elecciones|resultados de las elecciones|^el tiempo\b|marcador en directo|\bvs\.?\s|"
                      r"\bfcf\b|\b(fotocasa|idealista|habitaclia|pisos\.com)\b|federaci\w* catalana de futbol|\bh2h\b")


def zone_of(item):
    """Zona de una noticia local: manda el titular, luego el resumen, la dirección y, por último, el medio."""
    for text in (item["title"], item["summary"]):
        t = norm(text)
        for zone in ZONES:
            if ZONE_PLACES[zone].search(t):
                return zone
    if "/mataro/" in item["link"]:
        return "mataro"
    return item.get("zone") or "barcelona"


def is_local(item):
    t = norm(item["title"] + " " + item["summary"])
    return bool(PLACES.search(t)) and not FOOTBALL.search(t)


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def clean(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def tokens(text):
    return [w for w in re.findall(r"[a-z0-9]+", norm(text)) if w not in STOP and len(w) > 2]


def parse_date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def find_image(item):
    """Foto que el medio incluye en su RSS (la más ancha), o None."""
    found = []
    for e in item.iter():
        ns, _, tag = e.tag.rpartition("}")
        url = e.get("url") or ""
        kind = (e.get("type") or "") + (e.get("medium") or "")
        path = url.split("?")[0].lower()
        photo = "image" in kind or (not kind and path.endswith((".jpg", ".jpeg", ".png", ".webp")))
        if tag == "thumbnail" or (tag in ("content", "enclosure") and photo):
            width = e.get("width") or ""
            found.append((int(width) if width.isdigit() else 0, url))
    if not found:
        for e in item.iter():
            m = re.search(r"<img\b[^>]*?\ssrc=[\"']([^\"']+)", e.text or "", re.I)
            if m and not re.search(r"\b(width|height)=[\"']?1\b", m[0]):
                found.append((0, unescape(m[1])))
                break
    for _, url in sorted(found, key=lambda f: -f[0]):
        if re.match(r"https?://", url):
            return re.sub(r"^http:", "https:", url)
    return None


def parse_feed(xml_bytes, source):
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        # Las etiquetas propias del RSS mandan sobre las de extensiones con el mismo nombre:
        # <media:title>, por ejemplo, es el pie de la foto y no el titular.
        g = {}
        for c in it:
            ns, _, tag = c.tag.rpartition("}")
            native = ns in ("", "{http://www.w3.org/2005/Atom", "{http://purl.org/rss/1.0/")
            if tag not in g or (native and not g[tag][0]):
                g[tag] = (native, c)
        g = {k: c for k, (_, c) in g.items()}
        title = clean(g["title"].text) if "title" in g else ""
        link = (g["link"].text or g["link"].get("href")) if "link" in g else ""
        desc = ""
        for k in ("description", "summary", "encoded", "content"):
            if k in g and g[k].text:
                desc = clean(g[k].text)
                break
        date = None
        for k in ("pubDate", "published", "updated", "date"):
            if k in g:
                date = parse_date(g[k].text)
                break
        name = source["name"]
        if source.get("per_item_source") and "source" in g and g["source"].text:
            name = clean(g["source"].text)
            title = re.sub(r"\s+-\s+" + re.escape(name) + r"$", "", title)
        if title and link:
            items.append({"source": name, "weight": source.get("weight", 1.0), "title": title,
                          "link": link.strip(), "summary": desc if len(desc) <= 400 else desc[:400].rsplit(" ", 1)[0] + "…", "date": date, "image": find_image(it),
                          "zone": source.get("zone")})
    return items


def fetch(source, timeout=20, retry=True):
    req = urllib.request.Request(source["url"], headers={"User-Agent": "DailyNewsPanel/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        if e.code != 429 or not retry:
            raise
        time.sleep(10)  # demasiadas peticiones seguidas: se prueba una vez más
        return fetch(source, timeout, retry=False)
    return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw


def vec(item):
    c = Counter(tokens(item["title"]))
    for w, n in Counter(tokens(item["summary"])).items():
        c[w] += 0.4 * n
    return c


def cosine(a, b, idf):
    num = sum(a[w] * b[w] * idf.get(w, 1) ** 2 for w in a if w in b)
    da = math.sqrt(sum((v * idf.get(w, 1)) ** 2 for w, v in a.items()))
    db = math.sqrt(sum((v * idf.get(w, 1)) ** 2 for w, v in b.items()))
    return num / (da * db) if da and db else 0.0


def cluster(items, threshold=0.38):
    vecs = [vec(i) for i in items]
    df = Counter(w for v in vecs for w in v)
    n = len(items)
    idf = {w: math.log((n + 1) / (c + 0.5)) + 1 for w, c in df.items()}
    groups = []  # cada grupo: lista de índices
    for i, v in enumerate(vecs):
        best, best_s = None, 0
        for g in groups:
            if any(items[j]["source"] == items[i]["source"] for j in g):
                continue  # un medio no se repite dentro de la misma noticia
            s = max(cosine(v, vecs[j], idf) for j in g)
            if s > best_s:
                best, best_s = g, s
        if best is not None and best_s >= threshold:
            best.append(i)
        else:
            groups.append([i])
    return [[items[i] for i in g] for g in groups]


def score(item, now):
    """Devuelve (puntuación, lista de motivos legibles)."""
    pts, why = 0.0, {}
    t, s = item["title"], item["summary"]
    ln = len(s)
    detail = min(ln / 300, 1.0)
    pts += 3 * detail
    why["detalle"] = detail
    nums = len(re.findall(r"\d", t + " " + s)) > 0
    pts += 1 if nums else 0
    why["datos"] = nums
    sens = bool(CLICKBAIT.search(norm(t))) or t.count("!") > 0 or t.count("?") > 1 or \
        sum(w.isupper() and len(w) > 3 for w in t.split()) > 1
    pts -= 2 if sens else 0
    why["sensacionalismo"] = sens
    good_len = 40 <= len(t) <= 120
    pts += 1 if good_len else 0
    why["titular_claro"] = good_len
    age = (now - item["date"]).total_seconds() / 3600 if item["date"] else 24
    fresh = max(0.0, 1 - age / 24)
    pts += 1.5 * fresh
    pts *= item["weight"]
    return pts, why


def explain(best, why, others):
    parts = []
    if why["detalle"] >= 0.6:
        parts.append("ofrece un resumen más completo")
    if why["datos"]:
        parts.append("incluye datos concretos")
    if why["titular_claro"] and not why["sensacionalismo"]:
        parts.append("tiene un titular claro y sobrio")
    if not parts:
        parts.append("fue la versión mejor valorada según nuestros criterios")
    txt = f"Elegimos {best['source']} porque " + ", ".join(parts) + "."
    if others:
        sens = [o["source"] for o in others if o["_why"]["sensacionalismo"]]
        if sens:
            txt += " " + ", ".join(sens[:3]) + (" usa" if len(sens) == 1 else " usan") + " un tono más sensacionalista."
        weak = [o["source"] for o in others if o["_why"]["detalle"] < 0.3]
        if weak:
            txt += " " + ", ".join(weak[:3]) + " aporta" + ("" if len(weak) == 1 else "n") + " menos detalle."
    return txt


def build_section(items, now, limit=None):
    """Agrupa las noticias iguales y elige la mejor versión de cada una."""
    groups = cluster(items)
    stories = []
    for g in groups:
        for it in g:
            it["_score"], it["_why"] = score(it, now)
        g.sort(key=lambda x: -x["_score"])
        best, others = g[0], g[1:]
        # relevancia: cuántos medios la cubren pesa más que la calidad individual
        rank = len(g) * 3 + best["_score"]
        photo = next((i for i in g if i.get("image")), None)  # la del medio elegido o, si no tiene, la de otro
        stories.append({"rank": rank, "title": best["title"], "summary": best["summary"], "source": best["source"],
                        "link": best["link"], "why": explain(best, best["_why"], others),
                        "covered_by": len(g), "date": best["date"].isoformat() if best["date"] else None,
                        "image": photo and photo["image"], "image_source": photo and photo["source"],
                        "others": [{"source": o["source"], "title": o["title"], "link": o["link"]} for o in others]})
        if best.get("zone"):  # en caso de empate, la zona más concreta
            votes = Counter(i["zone"] for i in g)
            stories[-1]["zone"] = max(ZONES, key=lambda z: votes[z])
    stories.sort(key=lambda s: -s["rank"])
    return stories[:limit]


# Sección "internacional" en la dirección del artículo: .../internacional/..., .../mundo/...
FOREIGN_URL = re.compile(r"^https?://[^/]+/(?:[^?#]*/)?(internacional|mundo|international)/", re.I)
FRONT_QUOTA = {"national": 5, "international": 4, "local": 3}  # 12 noticias: llena la cuadrícula
PER_SECTION = 24  # se ven 9; el resto entra al marcar noticias como leídas o con «Ver más»


def split_foreign(national, international):
    """Pasa a internacional las noticias que las portadas nacionales publican en esa sección."""
    moved = [i for i in national if FOREIGN_URL.match(i["link"])]
    seen = {i["link"] for i in international} | {(i["source"], norm(i["title"])) for i in international}
    extra = [i for i in moved if i["link"] not in seen and (i["source"], norm(i["title"])) not in seen]
    return [i for i in national if not FOREIGN_URL.match(i["link"])], international + extra


def story_similarity(stories):
    """Función que compara dos noticias por su posición en la lista."""
    vecs = [vec(s) for s in stories]
    df = Counter(w for v in vecs for w in v)
    idf = {w: math.log((len(stories) + 1) / (c + 0.5)) + 1 for w, c in df.items()}
    return lambda i, j: cosine(vecs[i], vecs[j], idf)


def absorb(story, twin):
    """Suma a `story` los medios de `twin`, que cuenta la misma noticia en otra sección."""
    have = {story["source"]} | {o["source"] for o in story["others"]}
    new = [o for o in [{k: twin[k] for k in ("source", "title", "link")}] + twin["others"] if o["source"] not in have]
    # El panel reconoce las noticias ya leídas por sus enlaces: se guardan también los que no se muestran.
    shown = {story["link"]} | {o["link"] for o in story["others"] + new}
    links = [twin["link"]] + [o["link"] for o in twin["others"]] + twin.get("also", [])
    story["also"] = story.get("also", []) + [u for u in links if u not in shown]
    story["others"] = story["others"] + new
    story["covered_by"] += len(new)
    story["rank"] += 3 * len(new)
    if not story.get("image"):
        story["image"], story["image_source"] = twin.get("image"), twin.get("image_source")


def separate(national, international, threshold=0.38):
    """Deja cada noticia solo en la sección donde la cubren más medios."""
    pool, n = national + international, len(national)
    similar, gone = story_similarity(pool), set()
    for i in range(n):
        for j in range(n, len(pool)):
            if i in gone:
                break
            if j not in gone and similar(i, j) >= threshold:
                win, lose = (i, j) if pool[i]["covered_by"] > pool[j]["covered_by"] else (j, i)
                absorb(pool[win], pool[lose])
                gone.add(lose)
    keep = lambda idx: sorted((pool[i] for i in idx if i not in gone), key=lambda s: -s["rank"])
    return keep(range(n)), keep(range(n, len(pool)))


def group_vec(story):
    """Palabras de todos los titulares del grupo, recortadas a su raíz para que casen castellano y catalán."""
    roots = lambda text: {w if w.isdigit() else w[:5] for w in tokens(text)}
    c = Counter(roots(story["title"]))
    for o in story["others"]:
        c.update({w: 0.5 for w in roots(o["title"])})
    c.update({w: 0.4 for w in roots(story["summary"])})
    return c


def one_per_story(sections, threshold=0.32, depth=40):
    """Quita las noticias repetidas en toda la página: se queda la más relevante, con los medios de todas."""
    pool = sorted(((name, s) for name, ss in sections.items() for s in ss[:depth]), key=lambda x: -x[1]["rank"])
    vecs = [group_vec(s) for _, s in pool]
    df = Counter(w for v in vecs for w in v)
    idf = {w: math.log((len(pool) + 1) / (c + 0.5)) + 1 for w, c in df.items()}
    kept = []
    for i, (_, s) in enumerate(pool):
        twin = next((k for k in kept if cosine(vecs[i], vecs[k], idf) >= threshold), None)
        if twin is None:
            kept.append(i)
        else:
            absorb(pool[twin][1], s)
    return {name: sorted((pool[k][1] for k in kept if pool[k][0] == name), key=lambda s: -s["rank"])
            for name in sections}


def take_front(sections):
    """Portada: lo más cubierto de cada sección. Lo que sube a portada sale de su sección."""
    pools = {}
    for name, stories in sections.items():
        pools.setdefault("local" if name in ZONES else name, []).extend((name, s) for s in stories)
    front = []
    for pool, stories in pools.items():
        front += sorted(stories, key=lambda x: -x[1]["covered_by"])[:FRONT_QUOTA[pool]]
    rest = {name: [s for s in stories if not any(s is t for _, t in front)] for name, stories in sections.items()}
    return [{**s, "section": name} for name, s in sorted(front, key=lambda x: -x[1]["covered_by"])], rest


def by_zone(stories):
    """Reparte las noticias locales en un apartado por zona."""
    return {z: [s for s in stories if s["zone"] == z] for z in reversed(ZONES)}


def collect(sources, now, hours=30, zones=False):
    items, errors = [], []
    with ThreadPoolExecutor(12) as pool:  # a la vez, para que el lector espere menos
        feeds = [(s, pool.submit(fetch, s)) for s in sources]
    for s, feed in feeds:
        try:
            got = parse_feed(feed.result(), s)
        except Exception as e:
            errors.append(f"{s['name']}: {e}")
            continue
        dates = [i["date"] for i in got if i["date"]]
        if not got or (dates and now - max(dates) > timedelta(days=7)):
            errors.append(f"{s['name']}: la fuente responde pero no publica noticias recientes")
            continue
        if s.get("only_places"):
            got = [i for i in got if is_local(i)]
        if s.get("per_item_source"):
            got = [i for i in got if not NOT_NEWS.search(norm(i["title"] + " " + i["source"]))]
        for i in got:
            i["zone"] = zone_of(i) if zones else None
        limit = lambda i: timedelta(hours=ZONE_HOURS[i["zone"]] if zones else hours)
        got = [i for i in got if i["date"] is None or timedelta(hours=-1) <= now - i["date"] <= limit(i)]
        seen = {i["link"] for i in items} | {norm(i["title"]) for i in items}
        items += [i for i in got if i["link"] not in seen and norm(i["title"]) not in seen][:MAX_PER_SOURCE]
    return items, errors


def list_sources(section, sources, errors):
    """Medios de cada apartado, para el botón de información; `failed` marca los que no han respondido.

    Los locales van por su zona y los que cubren toda Cataluña, de los que solo se toma lo local, en «catalonia».
    """
    failed = {e.split(":")[0] for e in errors}
    groups = {}
    for s in sources:
        group = section if section != "local" else \
            s.get("zone") or ("catalonia" if s.get("only_places") else "barcelona")
        groups.setdefault(group, []).append({"name": s["name"], **({"failed": True} if s["name"] in failed else {})})
    return groups


def main():
    cfg = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    out = {"generated": now.isoformat(), "sections": {}, "sources": {}, "errors": []}
    items = {}
    for name in ("national", "international", "local"):
        items[name], errs = collect(cfg[name], now, zones=name == "local")
        out["errors"] += errs
        for group, sources in list_sources(name, cfg[name], errs).items():
            out["sources"][group] = sources
    items["national"], items["international"] = split_foreign(items["national"], items["international"])
    stories = {name: build_section(items[name], now) for name in items}
    stories["national"], stories["international"] = separate(stories["national"], stories["international"])
    stories.update(by_zone(stories.pop("local")))
    front, rest = take_front(one_per_story(stories))
    out["sections"] = {"front": front, **{name: s[:PER_SECTION] for name, s in rest.items()}}
    for s in (s for section in out["sections"].values() for s in section):
        del s["rank"]
        s.pop("zone", None)
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "data.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for e in out["errors"]:
        print("AVISO:", e, file=sys.stderr)
    print({k: len(v) for k, v in out["sections"].items()})


if __name__ == "__main__":
    main()
