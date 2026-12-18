# shopperScout — notes for Claude

shopperScout compares this week's grocery offers from Lulu, Nesto and Safari (Muweilah, Sharjah, UAE). It also builds a shopping list. It uses only the Python standard library plus `curl`. Don't add dependencies. `anthropic` is optional and is only used by the flyer reader.

## Files

- `scouts.py`: the agents. Scouts find flyers, the reader turns flyers into rows, and `run_job` runs everything. It also has the CLI.
- `build.py`: the price analyst. It reads `data/*.psv`, matches items with the `GROUPS` regexes, works out unit prices, and writes `dashboard/data.js` and `dashboard/grocery-offers.html`.
- `app.py`: the web app on 127.0.0.1:8765 (`PORT` env to change). It streams agent progress over SSE and reloads `scouts`/`build` before each job.
- `dashboard/index.html`: the whole UI in vanilla JS. The shopping list is stored in localStorage `shopper.list.v1`.
- `data/flyers.json`: flyers already read, keyed by flyer id. The reader skips anything listed here.

All fetching goes through `scouts.curl()`, because the system Python may lack a CA bundle for urllib.

## Refreshing the week's offers

1. `python3 scouts.py run` runs every agent and prints progress. The summary includes `pending`.
2. `python3 scouts.py pending` lists grocery flyers that were found but not yet read.
3. For each pending flyer:
   - `python3 scouts.py pages <flyer-id>` saves page images to `cache/pages/<flyer-id>/`.
   - Read every page image. Large pages can be cropped into halves with `magick`/`sips` so small prices stay legible.
   - Write the rows to `data/<store>_<flyer-id>.psv` (format below).
   - Add the flyer to `data/flyers.json`:
     `{"store", "name", "rows", "read": "<ISO time>", "note"}`.
4. `python3 build.py` rebuilds the report. Mention any `no qty:` lines it prints; they are items whose size couldn't be parsed.
5. When a new flyer replaces an old one, delete the old flyer's rows from `data/`, so expired offers don't linger.

## Row format (`data/*.psv`)

```
store|item|size|price|was|category|promo|from|to|page
```

- `store`: `lulu`, `nesto` or `safari`.
- `item`: brand and product in English, e.g. `Al Rawabi Full Cream Milk`.
- `size`:
  - pack size as printed, e.g. `1kg`, `500g x2`, `1.5L x6`, `30 pcs`;
  - per-kg produce, meat and fish are `1kg`.
- `price`: AED offer price. The large digits are dirhams and the small ones are fils, so 13 with 75 is `13.75`.
- `was`: the struck-through old price, or empty.
- `category`: one of Vegetables, Fruits, Meat & Poultry, Fish & Seafood, Dairy, Eggs, Bakery, Rice & Grains, Pulses, Oil & Ghee, Sugar & Baking, Spices, Pantry, Breakfast, Beverages, Snacks, Frozen, Ready Meals, Nuts & Dates, Household, Personal Care, Baby.
- `promo`: badges and limits, e.g. `Thursday only`, `1 pc per customer`, `Member price`. Otherwise empty.
- `from` / `to`:
  - `YYYY-MM-DD`;
  - use the product's own dates for 1–3 day deals (e.g. "Fri & Sat only"), otherwise the flyer's dates.
- `page`: the flyer page number.

Skip electronics, clothing, toys, furniture and adverts. Don't guess a price you can't read: leave the item out.

## Store quirks

- **Lulu:**
  - catalogues come from wowdeals.me;
  - purple "Happiness" prices are member prices, so put `Member price` in promo;
  - some catalogues are Dubai and Northern Emirates editions, which is fine for Sharjah.
- **Nesto:**
  - the API is at `admin.nestooffers.com/api`;
  - the Muweilah branch often posts no flyer, so the scout walks branches by map distance and uses the nearest one with a grocery flyer (currently New Nesto Center, National Paint, 1.5 km);
  - each branch prints its own edition, so don't reuse another branch's rows.
- **Safari:** one PDF from safarimalls.com/offers-sharjah. Many fresh items are 2–4 day deals.

## Answering shopping questions

Read `dashboard/data.js` (the `window.OFFERS = {...}` object) or the `.psv` files.

- Compare by unit price, and respect the offer dates for the day the user means.
- Say which store and branch a price comes from.
- Remind the user that flyer prices should be checked in store.

## Adding a location

Add an entry to `LOCATIONS` in `scouts.py`, keyed `(country, emirate, area)`:

- `lulu`: a wowdeals catalogue URL;
- `nesto`: a branch slug from `POST /stores`, plus `country_id`/`location_id`;
- `safari`: an offers URL.

Then enable the area in `build.py`'s location list.
