"""Scout jobs: find this week's flyers for each store, read them, rebuild the report.

Every job reports progress through `emit(agent, **fields)` so the web app can show
each named agent working. Network calls go through curl (the system Python here has
no CA bundle for urllib).
"""
import base64
import glob
import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
CACHE = ROOT / "cache"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"

AGENTS = [
    {"id": "lulu", "name": "Layla", "role": "Lulu scout", "store": "lulu"},
    {"id": "nesto", "name": "Nasser", "role": "Nesto scout", "store": "nesto"},
    {"id": "safari", "name": "Sara", "role": "Safari scout", "store": "safari"},
    {"id": "reader", "name": "Rafi", "role": "Flyer reader", "store": None},
    {"id": "analyst", "name": "Ana", "role": "Price analyst", "store": None},
    {"id": "reporter", "name": "Rhea", "role": "Report writer", "store": None},
]

LOCATIONS = {
    ("UAE", "Sharjah", "Muweilah"): {
        "lulu": "https://www.wowdeals.me/ae/lulu/sharjah/muweilah/catalogs",
        "nesto": {"country_id": 6, "location_id": 7, "branch": "Nesto-Hypermarket-Muweilah"},
        "safari": "https://safarimalls.com/offers-sharjah/",
    },
}

# Flyer catalogues that are not groceries: scouts list them but the reader skips them.
NON_GROCERY = re.compile(r"toy|baby|tech|fashion|super products|great outdoor|let.?s get fit|wellness|electronics", re.I)

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def curl(url, out=None, data=None, headers=(), timeout=60):
    cmd = ["curl", "-sSL", "--max-time", str(timeout), "-A", UA]
    for h in headers:
        cmd += ["-H", h]
    if data is not None:
        cmd += ["-X", "POST", "-H", "Content-Type: application/json", "-d", json.dumps(data)]
    if out:
        cmd += ["-o", str(out)]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
    if r.returncode != 0:
        raise RuntimeError(f"fetch failed ({r.returncode}): {url}")
    return None if out else r.stdout.decode("utf-8", "ignore")


def parse_day(text, year_hint):
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*,?\s*(\d{4})?", text)
    if not m:
        return None
    y = int(m.group(3) or year_hint)
    return date(y, MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()


# ---------------------------------------------------------------- Lulu
def scout_lulu(url, emit):
    a = "lulu"
    emit(a, status="working", task="Opening Lulu Muweilah catalogue list", progress=0.05)
    page = curl(url)
    cards = re.findall(
        r'class="product-name">\s*<a href="(https://www\.wowdeals\.me/ae/lulu/catalogs/[^"]+)">\s*(.*?)\s*</a>.*?'
        r'class="catalog-date">\s*(.*?)\s*</span>.*?class="product-price">(.*?)</span>\s*</div>',
        page, re.S)
    live = [(u, html.unescape(n), d) for u, n, d, lab in cards if "Expired" not in lab]
    emit(a, log=f"Found {len(cards)} catalogues on page 1, {len(live)} still running", progress=0.2)
    flyers = []
    for i, (u, name, _d) in enumerate(live):
        emit(a, task=f"Checking “{name}”", progress=0.2 + 0.75 * i / max(1, len(live)))
        cat = curl(u).replace("\\/", "/")
        text = html.unescape(re.sub(r"<[^>]+>", " ", cat))
        start = re.search(r"Start Date\s+(\d{1,2} \w{3} \d{4})", text)
        end = re.search(r"End Date\s+(\d{1,2} \w{3} \d{4})", text)
        pages = []
        for p in re.findall(r"https://cdn\.wowdeals\.me/uploads/catalogues/issues/\d+/\d+/(?:pages/[\d-]+|1800x1800/\d+)\.(?:jpg|png|webp)", cat):
            if p not in pages:
                pages.append(p)
        issue = re.search(r"/issues/\d+/(\d+)/", cat)
        f = {
            "store": "lulu", "id": f"lulu-{issue.group(1) if issue else u.rsplit('/', 1)[-1]}",
            "name": name, "url": u, "kind": "images", "pages": pages,
            "from": parse_day(start.group(1), date.today().year) if start else None,
            "to": parse_day(end.group(1), date.today().year) if end else None,
            "grocery": not NON_GROCERY.search(name),
        }
        flyers.append(f)
        emit(a, log=f"{name}: {f['from']} → {f['to']}, {len(pages)} pages{'' if f['grocery'] else ' (not groceries, skipped)'}")
    emit(a, status="done", task=f"{sum(f['grocery'] for f in flyers)} grocery catalogues ready for reading", progress=1)
    return flyers


# ---------------------------------------------------------------- Nesto
NESTO_API = "https://admin.nestooffers.com/api"
NESTO_HDR = ("Accept: application/json", "Origin: https://nestooffers.com")


def nesto_offers(slug):
    raw = curl(f"{NESTO_API}/get-offers/{slug}?lang_id=1", headers=NESTO_HDR)
    d = json.loads(raw)
    return (d.get("offers") or {}).get("data", []) if d.get("success") else []


def _map_point(store):
    """Latitude/longitude from the Google Maps embed Nesto publishes for each branch."""
    m = re.search(r"!2d([\d.]+)!3d([\d.]+)", store.get("map") or "")
    return (float(m.group(2)), float(m.group(1))) if m else None


def _km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def _nice(store):
    return store["name"].replace("Nesto Hypermarket, ", "").replace("Nesto Hypermarket - ", "")


def scout_nesto(cfg, emit):
    a = "nesto"
    emit(a, status="working", task="Listing Nesto branches in Sharjah", progress=0.05)
    stores = json.loads(curl(f"{NESTO_API}/stores", data={"lang_id": 1, "country_id": cfg["country_id"], "location_id": cfg["location_id"]}, headers=NESTO_HDR)).get("data", [])
    home = next(s for s in stores if s["slug"] == cfg["branch"])
    here = _map_point(home)
    for s in stores:
        pt = _map_point(s)
        s["_km"] = _km(here, pt) if here and pt else 99.0
    stores.sort(key=lambda s: s["_km"])
    emit(a, log=f"{len(stores)} Nesto branches in Sharjah, sorted by distance from {_nice(home)}", progress=0.15)

    chosen, offers = None, []
    for i, s in enumerate(stores):
        emit(a, task=f"Checking {_nice(s)}" + (f" ({s['_km']:.1f} km away)" if s is not home else ""),
             progress=0.15 + 0.7 * i / len(stores))
        o = [x for x in nesto_offers(s["slug"]) if not NON_GROCERY.search(x["name"]) and "winter" not in x["name"].lower()]
        if o:
            chosen, offers = s, o
            break
        if s is home:
            emit(a, log=f"{_nice(home)} has no flyer posted this week — trying the nearest branches instead")
    if not chosen:
        emit(a, status="error", progress=1, task="No Nesto branch in Sharjah has a grocery flyer right now")
        return []

    flyers = []
    for o in offers:
        for p in o.get("pdfs", []):
            flyers.append({
                "store": "nesto", "id": f"nesto-{p['id']}", "name": o["name"], "url": p["pdf_url"],
                "kind": "pdf", "pages": [p["pdf_url"]], "from": o["start_date"][:10], "to": o["end_date"][:10],
                "branch": chosen["name"], "km": round(chosen["_km"], 1), "grocery": True,
            })
            emit(a, log=f"{o['name']} at {_nice(chosen)}: {o['start_date'][:10]} → {o['end_date'][:10]}")
    where = "Muweilah's own flyer" if chosen is home else f"{_nice(chosen)}, the nearest branch ({chosen['_km']:.1f} km) — Muweilah posts none"
    emit(a, status="done", progress=1, task=f"{len(flyers)} grocery flyer(s): {where}")
    return flyers


# ---------------------------------------------------------------- Safari
def scout_safari(url, emit):
    a = "safari"
    emit(a, status="working", task="Opening Safari Mall Sharjah offers page", progress=0.1)
    page = curl(url)
    pdfs = list(dict.fromkeys(re.findall(r"https://safarimalls\.com/wp-content/uploads/[^\"' ]+\.pdf", page)))
    emit(a, log=f"Found {len(pdfs)} flyer PDF(s)", progress=0.5)
    flyers = []
    for u in pdfs:
        name = re.sub(r"[-_]+", " ", u.rsplit("/", 1)[-1][:-4]).title()
        flyers.append({"store": "safari", "id": "safari-" + hashlib.md5(u.encode()).hexdigest()[:10], "name": name,
                       "url": u, "kind": "pdf", "pages": [u], "from": None, "to": None, "grocery": True})
        emit(a, log=f"Main flyer: {name}")
    emit(a, status="done", task=f"{len(flyers)} flyer(s) ready for reading", progress=1)
    return flyers


# ---------------------------------------------------------------- Reader
READ_PROMPT = """This is one page of a UAE supermarket promotional flyer ({store}, “{flyer}”).
List every grocery or household product on the page with its offer price in AED.
Read prices carefully: the big number is dirhams, the small digits beside it are fils (e.g. 13 with 75 = 13.75).
A struck-through number is the old price. Copy any limits printed near the product ("2 days only Dec 17-18", "member price").
Skip electronics, clothing, toys, furniture and ads. If the page has no products, return an empty list.
The flyer runs {start} to {end} unless a product says otherwise."""

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "item": {"type": "string", "description": "Brand and product name in English"},
                "size": {"type": "string", "description": "Pack size, e.g. 1kg, 1.5L x2, 30 pcs"},
                "price": {"type": "number"},
                "was": {"type": ["number", "null"]},
                "category": {"type": "string", "enum": [
                    "Vegetables", "Fruits", "Meat & Poultry", "Fish & Seafood", "Dairy", "Eggs", "Bakery",
                    "Rice & Grains", "Pulses", "Oil & Ghee", "Sugar & Baking", "Spices", "Pantry", "Breakfast",
                    "Beverages", "Snacks", "Frozen", "Ready Meals", "Nuts & Dates", "Household", "Personal Care", "Baby"]},
                "promo": {"type": "string", "description": "Limits or badges, empty if none"},
                "from": {"type": ["string", "null"], "description": "YYYY-MM-DD if the product has its own start date"},
                "to": {"type": ["string", "null"], "description": "YYYY-MM-DD if the product has its own end date"},
            },
            "required": ["item", "size", "price", "was", "category", "promo", "from", "to"],
            "additionalProperties": False,
        }},
    },
    "required": ["items"],
    "additionalProperties": False,
}


def claude_client():
    """Return an Anthropic client if the SDK and a credential are available, else None."""
    try:
        import anthropic  # noqa: WPS433
    except ImportError:
        return None, "the `anthropic` package is not installed"
    try:
        client = anthropic.Anthropic()
        client.models.retrieve("claude-opus-5-5")
        return client, None
    except Exception as e:  # missing credential or network
        return None, f"no Claude credential ({type(e).__name__})"


def read_page_with_claude(client, img_path, flyer, store_name):
    data = base64.standard_b64encode(Path(img_path).read_bytes()).decode()
    resp = client.beta.messages.create(
        model="claude-opus-5-5",
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": ITEM_SCHEMA}},
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
            {"type": "text", "text": READ_PROMPT.format(store=store_name, flyer=flyer["name"],
                                                        start=flyer["from"] or "this week", end=flyer["to"] or "this week")},
        ]}],
    )
    if resp.stop_reason == "refusal":
        return []
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)["items"]


def pages_to_images(flyer, workdir):
    """Download a flyer and return a list of page image paths."""
    if flyer["kind"] == "images":
        out = []
        for i, u in enumerate(flyer["pages"], 1):
            p = Path(workdir) / f"{i:02d}.jpg"
            curl(u, out=p)
            out.append(str(p))
        return out
    pdf = Path(workdir) / "flyer.pdf"
    curl(flyer["url"], out=pdf, timeout=180)
    if not shutil.which("pdftoppm"):
        raise RuntimeError("pdftoppm (poppler) is needed to split PDF flyers into pages")
    subprocess.run(["pdftoppm", "-r", "110", "-jpeg", str(pdf), str(Path(workdir) / "p")], check=True)
    return sorted(glob.glob(str(Path(workdir) / "p-*.jpg")))


def load_known():
    f = DATA / "flyers.json"
    return json.loads(f.read_text()) if f.exists() else {}


def run_reader(flyers, emit, stores):
    a = "reader"
    known = load_known()
    todo = [f for f in flyers if f["grocery"]]
    emit(a, status="working", task=f"{len(todo)} grocery flyers to read", progress=0.02)
    client, why = None, None
    need_reading = [f for f in todo if f["id"] not in known]
    if need_reading:
        client, why = claude_client()
    read_rows = {}
    pending = []
    for n, f in enumerate(todo):
        base = n / max(1, len(todo))
        if f["id"] in known:
            k = known[f["id"]]
            emit(a, log=f"{f['name']} ({stores[f['store']]['name']}): already read — {k.get('note') or str(k['rows']) + ' items'}",
                 progress=base + 0.9 / len(todo))
            continue
        if not client:
            pending.append(f)
            emit(a, status="warn", log=f"{f['name']}: new flyer, can't read it — {why}")
            continue
        emit(a, task=f"Reading “{f['name']}” ({stores[f['store']]['name']})", progress=base)
        rows = []
        with tempfile.TemporaryDirectory() as tmp:
            imgs = pages_to_images(f, tmp)
            for i, img in enumerate(imgs, 1):
                emit(a, task=f"{f['name']}: page {i}/{len(imgs)}", progress=base + (i / len(imgs)) / len(todo))
                for it in read_page_with_claude(client, img, f, stores[f["store"]]["name"]):
                    rows.append({**it, "page": i})
                emit(a, log=f"{f['name']} p{i}: {len(rows)} items so far")
        read_rows[f["id"]] = (f, rows)
        known[f["id"]] = {"store": f["store"], "name": f["name"], "rows": len(rows), "read": datetime.now().isoformat(timespec="seconds")}
    # write newly read flyers into the store's data file
    for fid, (f, rows) in read_rows.items():
        out = DATA / f"{f['store']}_{fid}.psv"
        lines = ["store|item|size|price|was|category|promo|from|to|page"]
        for r in rows:
            clean = lambda v: str(v if v is not None else "").replace("|", "/")  # noqa: E731
            lines.append("|".join(clean(x) for x in [f["store"], r["item"], r["size"], r["price"], r["was"], r["category"],
                                                       r["promo"], r["from"] or f["from"], r["to"] or f["to"], r["page"]]))
        out.write_text("\n".join(lines) + "\n")
    (DATA / "flyers.json").write_text(json.dumps(known, indent=1))
    if pending:
        emit(a, status="warn", progress=1,
             task=f"{len(pending)} new flyer(s) waiting — set up Claude access so I can read them")
    else:
        emit(a, status="done", progress=1, task=f"All {len(todo)} grocery flyers transcribed")
    return pending


# ---------------------------------------------------------------- Pipeline
def run_job(location, emit):
    """Run every agent for a location. `emit(agent, **fields)` streams progress."""
    import build  # local module

    cfg = LOCATIONS.get(tuple(location))
    if not cfg:
        raise ValueError(f"No scouts set up for {' / '.join(location)} yet")
    stores = build.STORES
    flyers = []
    for aid, fn, arg in (("lulu", scout_lulu, cfg["lulu"]), ("nesto", scout_nesto, cfg["nesto"]), ("safari", scout_safari, cfg["safari"])):
        try:
            flyers += fn(arg, emit)
        except Exception as e:  # keep the other scouts going
            emit(aid, status="error", task=f"Stopped: {e}")
    pending = run_reader(flyers, emit, stores)

    emit("analyst", status="working", task="Matching like-for-like items across stores", progress=0.2)
    summary = build.main(quiet=True)
    emit("analyst", log=f"{summary['offers']} offers, {summary['groups']} item groups, {summary['multi']} in 2+ stores", progress=0.8)
    emit("analyst", status="done", task="Unit prices and cheapest store worked out", progress=1)

    emit("reporter", status="working", task="Writing the comparison report", progress=0.5)
    (ROOT / "cache").mkdir(exist_ok=True)
    (ROOT / "cache" / "last_run.json").write_text(json.dumps({
        "at": datetime.now().isoformat(timespec="seconds"), "location": location,
        "flyers": flyers, "pending": [f["id"] for f in pending]}, indent=1))
    emit("reporter", status="done" if not pending else "warn", progress=1,
         task="Report ready" + (f" — {len(pending)} new flyer(s) not yet in it" if pending else ""))
    return {"flyers": len(flyers), "pending": len(pending), **summary}


# ---------------------------------------------------------------- Command line
def _print_event(agent, **f):
    bits = [f.get("status", ""), f.get("task", ""), f.get("log", "")]
    print(f"[{agent:>8}] " + " · ".join(b for b in bits if b))


def _cli(argv):
    """python3 scouts.py run            run a scout job without the web app
       python3 scouts.py pending        list flyers found but not yet transcribed
       python3 scouts.py pages <id>     save a flyer's pages as images in cache/pages/<id>/"""
    import build
    cmd = argv[1] if len(argv) > 1 else "help"
    if cmd == "run":
        print(json.dumps(run_job(["UAE", "Sharjah", "Muweilah"], _print_event), indent=1))
    elif cmd in ("pending", "pages"):
        last = CACHE / "last_run.json"
        if not last.exists():
            raise SystemExit("No scout job has run yet: python3 scouts.py run")
        run = json.loads(last.read_text())
        if cmd == "pending":
            known = load_known()
            todo = [f for f in run["flyers"] if f["grocery"] and f["id"] not in known]
            for f in todo:
                print(f"{f['id']}  {build.STORES[f['store']]['name']}: {f['name']} ({f['from']} → {f['to']})")
            print(f"{len(todo)} flyer(s) waiting to be read" if todo else "Every grocery flyer is already read.")
        else:
            fid = argv[2] if len(argv) > 2 else ""
            f = next((x for x in run["flyers"] if x["id"] == fid), None)
            if not f:
                raise SystemExit(f"No flyer {fid!r} in the last scout job. Try: python3 scouts.py pending")
            out = CACHE / "pages" / fid
            out.mkdir(parents=True, exist_ok=True)
            for p in pages_to_images(f, out):
                print(p)
    else:
        print(_cli.__doc__)


if __name__ == "__main__":
    import sys
    _cli(sys.argv)
