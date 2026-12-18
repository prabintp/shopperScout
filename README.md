<img src="dashboard/logo.svg" width="64" alt="shopperScout logo">

# shopperScout — Grocery Offers Compare

**Compare this week's supermarket offers side by side, then build a shopping list.**

A small team of named agents finds this week's flyers for **Lulu, Nesto and Safari** hypermarkets (Muweilah, Sharjah, UAE), reads them, and builds a price-comparison report. The report shows the cheapest store for each item, price per kg/litre, promotions, and offer end dates. You can tick items into a shopping list, add notes, then print or share it.

It works with **Claude** in two ways:

- **Claude Code.** Open the repo and say *"refresh this week's offers"*. Claude runs the scouts. When a store posts a new flyer, Claude reads the pages itself and adds the prices. No API key is needed.
- **Claude API.** Install the `anthropic` package and sign in. The built-in *Flyer reader* agent then reads new flyers automatically with Claude vision whenever you press **Run scout job**.

![shopperScout dashboard](docs/screenshot.png)

---

## Quick start

You need Python 3.9+ and `curl`. There are no other dependencies.

```bash
git clone https://github.com/prabintp/shopperScout.git
cd shopperScout
python3 app.py
```

Open **http://127.0.0.1:8765** and press **▶ Run scout job**. Each agent works in turn, and the report reloads when they finish.

To just look at the report, open `dashboard/grocery-offers.html` in a browser. It's a standalone copy with the data built in.

## What you get

- **Price comparison:** like-for-like items across the three stores, by price per kg, litre or piece. The cheapest offer for your shopping date is highlighted.
- **Promotions:** discount %, member prices, one-day and weekend deals, and offers ending soon.
- **Shopping date:** pick a day, and only offers valid that day count. Many fresh deals run 1–3 days.
- **Best basket:** the cheapest single store, or a split shop across stores.
- **Shopping list:** add offers with **+**, or add your own items. Change quantities, tick items off, add notes. Print, copy, or share it. The list stays in your browser.
- **Agent room:** watch the agents work live.

## The agents

| Agent | Job |
|---|---|
| **Layla** · Lulu scout | Lists the Muweilah catalogues on wowdeals.me, with dates and page images |
| **Nasser** · Nesto scout | Asks Nesto's offer API. If Muweilah posts no flyer, uses the **nearest branch that does** (by map distance) and says which one |
| **Sara** · Safari scout | Finds the flyer PDF on Safari's Sharjah offers page |
| **Rafi** · Flyer reader | Skips flyers already read (`data/flyers.json`). Reads **new** flyers with Claude vision when credentials exist, otherwise marks them *waiting* |
| **Ana** · Price analyst | Groups matching items and works out unit prices (`build.py`) |
| **Rhea** · Report writer | Publishes `dashboard/data.js`, which the page reloads |

## Using it with Claude

### Claude Code (no API key)

```bash
cd shopperScout
claude
```

Then ask, for example:

- `/refresh-offers`, or *"refresh this week's offers"*
- *"what's the cheapest place for chicken and onions on Saturday?"*
- *"make me a shopping list for a family of four under AED 200"*
- *"add Al Nahda as a location"*

`CLAUDE.md` tells Claude how the project works. When a scout finds a flyer that isn't read yet, Claude:

1. runs `python3 scouts.py pages <flyer-id>` to save its pages as images;
2. reads them;
3. writes the items to `data/<store>_<flyer-id>.psv`;
4. rebuilds the report.

### Claude API (automatic reading in the app)

```bash
pip install anthropic
ant auth login            # browser sign-in to the Claude Console, or set ANTHROPIC_API_KEY
brew install poppler      # pdftoppm, to split PDF flyers into pages
python3 app.py
```

The reader sends each page image to `claude-opus-5-5` and gets the items back as JSON (item, size, price, was-price, category, promo, valid dates). API usage is billed to your Claude Console account. A typical week is a few flyers of 10–40 pages each.

## Command line

```bash
python3 scouts.py run            # run a scout job without the web app
python3 scouts.py pending        # flyers found but not yet read
python3 scouts.py pages <id>     # save a flyer's pages to cache/pages/<id>/
python3 build.py                 # rebuild the report from data/*.psv
PORT=9000 python3 app.py         # use another port
```

## Project layout

```
app.py              web app: agent room + live progress (standard library only)
scouts.py           the agents: scouts, flyer reader, job pipeline, CLI
build.py            price analyst: matching, unit prices, report data
dashboard/
  index.html        the app page (vanilla JS)
  data.js           report data written by build.py
  grocery-offers.html  standalone report with data built in
  logo.svg
data/
  lulu.psv, nesto.psv, safari.psv   offers, one row each
  flyers.json       flyers already read (so they aren't read twice)
```

Every offer is one line of `data/*.psv`:

```
store|item|size|price|was|category|promo|from|to|page
nesto|Tomato|1kg|4||Vegetables|Fri & Sat only|2026-12-18|2026-12-19|2
```

## Adding a location

Locations live in `LOCATIONS` in `scouts.py`, keyed by `(country, emirate, area)`. Each store needs its source:

- **Lulu:** a wowdeals.me catalogue page;
- **Nesto:** a branch slug from Nesto's store list;
- **Safari:** an offers page.

Add the area to the location list in `build.py` too. Or ask Claude Code to do it.

## Notes

- **Unofficial.** shopperScout isn't affiliated with Lulu, Nesto, Safari or wowdeals. It reads their public offer pages.
- **Check prices in store.** Flyers are transcribed by Claude or by hand and can contain mistakes. Stores also change offers, limit quantities, and run branch-specific deals.
- **Nesto Muweilah** has posted no flyer recently. The report then uses the nearest Nesto branch's flyer (New Nesto Center, National Paint, 1.5 km), and says so on the page.
- The included data covers **17–23 Dec 2026**. Run a scout job to get the current week.
