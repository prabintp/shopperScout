"""Build dashboard data from the per-store offer files in data/*.psv.

Each .psv row: store|item|size|price|was|category|promo|from|to|page
Writes dashboard/data.js with offers, unit prices and cross-store comparison groups.
"""
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
OUT = ROOT / "dashboard" / "data.js"

STORES = {
    "lulu": {
        "name": "Lulu Hypermarket",
        "branch": "Muweilah, Sharjah",
        "color": "#d7262e",
        "source": "https://www.wowdeals.me/ae/lulu/sharjah/muweilah/catalogs",
        "flyers": [
            {"name": "Seasonal Delights", "from": "2026-12-15", "to": "2026-12-25",
             "note": "Fruit & veg till 25 Dec; butchery & seafood till 20 Dec"},
            {"name": "Lulu Savers", "from": "2026-12-10", "to": "2026-12-21", "note": ""},
            {"name": "Happiness Week (members)", "from": "2026-12-16", "to": "2026-12-31",
             "note": "Purple prices are for Lulu Happiness members"},
        ],
    },
    "nesto": {
        "name": "Nesto Hypermarket",
        "branch": "New Nesto Center, National Paint (1.5 km from Muweilah)",
        "color": "#1f4fa3",
        "source": "https://nestooffers.com/select-store?index",
        "flyers": [
            {"name": "Crazy Figures Deals (National Paint)", "from": "2026-12-17", "to": "2026-12-21",
             "note": "Nesto Muweilah has no flyer posted this week, so the scout uses the nearest "
                     "Nesto branch: New Nesto Center, National Paint, 1.5 km away. Fresh items are "
                     "1-3 day deals; baby milk offers end 20 Dec."},
        ],
    },
    "safari": {
        "name": "Safari Hypermarket",
        "branch": "Safari Mall, Muweilah, Sharjah",
        "color": "#0f8a5f",
        "source": "https://safarimalls.com/offers-sharjah/",
        "flyers": [
            {"name": "Merry Christmas Gift Grab", "from": "2026-12-17", "to": "2026-12-23",
             "note": "Many fresh/meat items are 2-4 day deals (17-20 Dec)"},
        ],
    },
}

# (key, label, emoji, regex on lowercase item name, basis) — first match wins
GROUPS = [
    ("small-onion", "Small onion (shallots)", "🧅", r"small onion|chittuli|shallot", "kg"),
    ("onion", "Onion", "🧅", r"\bonion\b", "kg"),
    ("tomato", "Tomato", "🍅", r"^tomato$|^tomato\b(?!.*(ketchup|sauce|paste))", "kg"),
    ("potato", "Potato", "🥔", r"^potato|potato pakistan", "kg"),
    ("carrot", "Carrot", "🥕", r"^carrot", "kg"),
    ("eggplant", "Eggplant", "🍆", r"eggplant", "kg"),
    ("lettuce", "Lettuce", "🥬", r"lettuce", "kg"),
    ("banana", "Banana", "🍌", r"banana", "kg"),
    ("apple", "Apple (Royal Gala)", "🍎", r"apple royal gala|royal gala", "kg"),
    ("mandarin", "Mandarin / Clementine", "🍊", r"mandarin|santra|clementine", "kg"),
    ("pomegranate", "Pomegranate", "🍎", r"pomegranate", "kg"),
    ("lychee", "Lychee", "🍒", r"lychee", "kg"),
    ("guava", "Guava", "🍐", r"guava", "pack"),
    ("grapes", "Grapes (box/pack)", "🍇", r"grapes", "pack"),
    ("fresh-chicken", "Fresh whole chicken", "🍗", r"^fresh chicken$", "kg"),
    ("chicken-griller", "Frozen chicken griller", "🍗", r"chicken griller|frozen chicken(?! breast)", "kg"),
    ("chicken-breast", "Chicken breast", "🍗", r"chicken breast|tender chicken breast", "kg"),
    ("chicken-drumstick", "Chicken drumstick / parts", "🍗", r"drumstick", "kg"),
    ("chicken-nuggets", "Chicken nuggets", "🍗", r"nuggets", "kg"),
    ("chicken-franks", "Chicken franks", "🌭", r"franks", "kg"),
    ("mutton", "Mutton (Kenyan / Indian)", "🥩", r"mutton(?! stew)", "kg"),
    ("beef", "Beef / buffalo / veal", "🥩", r"buffalo|veal|beef with bone|beef cube|beef cubes|beef slice|beef rump", "kg"),
    ("prawns", "Prawns / shrimps", "🦐", r"prawns|shrimps", "kg"),
    ("seabream", "Seabream", "🐟", r"seabream", "kg"),
    ("eggs", "Eggs", "🥚", r"\beggs?\b", "pc"),
    ("fresh-milk", "Fresh milk (full cream)", "🥛", r"fresh milk|full cream milk|milk full cream|marmum", "l"),
    ("milk-powder", "Milk powder", "🥛", r"^(?!.*coconut).*milk powder", "kg"),
    ("evaporated-milk", "Evaporated milk", "🥫", r"evaporated milk", "kg"),
    ("yoghurt", "Yoghurt", "🥣", r"yog(h)?urt", "kg"),
    ("mozzarella", "Mozzarella", "🧀", r"mozzarella", "kg"),
    ("feta", "Feta cheese", "🧀", r"feta", "kg"),
    ("cooking-cream", "Cooking / whipping cream", "🥛", r"cooking cream|mactop", "l"),
    ("basmati", "Basmati rice", "🍚", r"basmati", "kg"),
    ("matta-rice", "Matta rice", "🍚", r"matta", "kg"),
    ("sona-masoori", "Sona masoori / Ponni / Jaya rice", "🍚", r"sona masoori|ponni|jaya rice", "kg"),
    ("jeerakasala", "Jeerakasala rice", "🍚", r"jeerak", "kg"),
    ("atta", "Chakki atta (wheat flour)", "🌾", r"atta", "kg"),
    ("plain-flour", "Plain / all-purpose flour", "🌾", r"all purpose flour|plain flour|patent flour", "kg"),
    ("sugar", "Sugar", "🍬", r"sugar(?! free)\b", "kg"),
    ("sunflower-oil", "Sunflower / cooking oil", "🫒", r"sunflower|cooking oil|vegetable oil", "l"),
    ("canola-oil", "Canola / corn oil", "🫒", r"canola|corn oil", "l"),
    ("coconut-oil", "Coconut oil", "🥥", r"coconut (edible )?oil|kerala coconut oil", "l"),
    ("olive-oil", "Olive oil", "🫒", r"olive oil|pomace", "l"),
    ("ghee", "Ghee", "🧈", r"ghee", "l"),
    ("mustard-oil", "Mustard oil", "🫒", r"mustard oil", "l"),
    ("gingelly", "Gingelly / sesame oil", "🫒", r"gingelly|sesame", "l"),
    ("red-label", "Brooke Bond Red Label tea", "☕", r"red label", "kg"),
    ("nescafe-3in1", "Nescafe 3-in-1 / latte sticks", "☕", r"nescafe (creamy latte|3in1|classic 3in1)", "pc"),
    ("water", "Drinking water 1.5L x6", "💧", r"drinking water|aquafina|mai dubai drinking|al ain drinking", "pack"),
    ("mayonnaise", "Mayonnaise", "🥫", r"mayo", "kg"),
    ("ketchup", "Tomato ketchup", "🥫", r"ketchup", "kg"),
    ("toblerone", "Toblerone 35g x24", "🍫", r"toblerone milk chocolate", "pack"),
    ("dishwash", "Dishwashing liquid", "🧽", r"dish ?wash(ing)? liquid", "l"),
    ("detergent-powder", "Detergent powder", "🧺", r"detergent powder|washing powder", "kg"),
    ("bleach", "Bleach", "🧴", r"bleach", "l"),
    ("floor-cleaner", "Floor cleaner", "🧴", r"floor cleaner", "l"),
    ("ice-cream", "Ice cream tubs", "🍨", r"ice cream", "l"),
    ("french-fries", "French fries", "🍟", r"french fries", "kg"),
    ("frozen-veg", "Frozen peas / mixed veg", "🫛", r"green peas|mixed veg|mix veg", "kg"),
    ("paratha", "Frozen paratha", "🫓", r"^(?!achayan).*paratha", "kg"),
]

UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|gm|l|ltr|lt|ml|lbs|gal|gallon)\b", re.I)
MULT = re.compile(r"(?:x\s*(\d+))|(?:(\d+)\s*x)", re.I)


def parse_qty(size: str, item: str):
    """Return (quantity, basis) where basis is kg / l / pc, or (None, None)."""
    s = size.lower().replace("ltr", "l").replace("lt", "l")
    # pieces like "30 pcs", "20 pcs", "x10 sheets"
    m = re.match(r"^(\d+)\s*(pcs|pc|s)?$", s.strip())
    if m and ("egg" in item.lower() or "pcs" in s):
        return float(m.group(1)), "pc"
    # sticks/sachets counted as pieces
    m = re.search(r"(\d+)\s*\+\s*(\d+)\s*sticks", s)
    if m:
        return float(m.group(1)) + float(m.group(2)), "pc"
    m = re.search(r"(\d+(?:\.\d+)?)\s*g\s*x\s*(\d+)", s)  # "22.4g x20" stick packs
    if m and "nescafe" in item.lower():
        return float(m.group(2)), "pc"
    if "gallon" in s and "(3.78l)" in s:
        return 3.78, "l"
    total = 0.0
    basis = None
    # handle "2kg+1kg", "1.5L x2 + 500ml", "1kg+500g"
    for part in re.split(r"\+", s):
        um = UNIT.search(part)
        if not um:
            continue
        val, u = float(um.group(1)), um.group(2).lower()
        mult = 1
        mm = MULT.search(part.replace(um.group(0), " "))
        if mm:
            mult = int(mm.group(1) or mm.group(2))
        if u in ("g", "gm"):
            val, b = val / 1000, "kg"
        elif u == "kg":
            b = "kg"
        elif u == "lbs":
            val, b = val * 0.4536, "kg"
        elif u == "ml":
            val, b = val / 1000, "l"
        elif u in ("gal", "gallon"):
            val, b = val * 3.785, "l"
        else:
            b = "l"
        basis = basis or b
        if b == basis:
            total += val * mult
    if total:
        return round(total, 4), basis
    return None, None


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main(quiet=False):
    offers = []
    for f in sorted(DATA.glob("*.psv")):
        lines = f.read_text().strip().splitlines()
        head = lines[0].split("|")
        for i, line in enumerate(lines[1:]):
            row = dict(zip(head, line.split("|")))
            price, was = to_float(row["price"]), to_float(row["was"])
            qty, basis = parse_qty(row["size"], row["item"])
            unit_price = round(price / qty, 2) if qty else None
            if qty is None and re.search(r"\b(pack|box|pkt)\b", row["size"].lower()):
                qty, basis, unit_price = 1, "pack", price
            low = row["item"].lower()
            group = None
            for key, _label, _emoji, rx, gbasis in GROUPS:
                if re.search(rx, low):
                    group = key
                    break
            promo = row["promo"]
            offers.append({
                "id": f"{row['store']}-{i}",
                "store": row["store"],
                "item": row["item"],
                "size": row["size"],
                "price": price,
                "was": was,
                "save": round((1 - price / was) * 100) if was and was > price else None,
                "category": row["category"],
                "promo": promo,
                "member": "member" in promo.lower() or "club card" in promo.lower(),
                "limited": bool(re.search(r"day|only", promo.lower())),
                "from": row["from"],
                "to": row["to"],
                "page": row["page"],
                "qty": qty,
                "basis": basis,
                "unit": unit_price,
                "group": group,
            })

    groups = []
    for key, label, emoji, _rx, gbasis in GROUPS:
        members = [o for o in offers if o["group"] == key]
        if not members:
            continue
        groups.append({"key": key, "label": label, "emoji": emoji, "basis": gbasis,
                       "stores": sorted({o["store"] for o in members})})

    payload = {
        "generated": date.today().isoformat(),
        "week": {"from": "2026-12-17", "to": "2026-12-23"},
        "locations": [
            {"country": "UAE", "emirate": "Sharjah", "area": "Muweilah", "enabled": True},
        ],
        "stores": STORES,
        "groups": groups,
        "offers": offers,
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("window.OFFERS = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n")
    tpl = (OUT.parent / "index.html").read_text()
    inline = "<script>\n" + OUT.read_text() + "</script>"
    (OUT.parent / "grocery-offers.html").write_text(tpl.replace('<script src="data.js"></script>', inline))
    multi = [g for g in groups if len(g["stores"]) > 1]
    summary = {"offers": len(offers), "groups": len(groups), "multi": len(multi)}
    if quiet:
        return summary
    print(f"{len(offers)} offers, {len(groups)} groups ({len(multi)} in 2+ stores) -> {OUT}")
    for o in offers:
        if o["group"] and o["unit"] is None and o["basis"] is None:
            print("  no qty:", o["store"], o["item"], o["size"])
    return summary


if __name__ == "__main__":
    main()
