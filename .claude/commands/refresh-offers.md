---
description: Run the shopperScout agents, read any new flyers, and rebuild the report
---

Refresh this week's grocery offers. Follow "Refreshing the week's offers" in CLAUDE.md:

1. Run `python3 scouts.py run`.
2. Read every pending flyer page by page into `data/<store>_<flyer-id>.psv`, and register it in `data/flyers.json`.
3. Drop rows from flyers that have expired.
4. Run `python3 build.py`.

Finish with a short summary:
- which flyers were found, and their dates;
- how many offers are in the report;
- the five best deals this week (biggest discount on everyday groceries);
- anything that needs a look, such as a store with no flyer or an unreadable page.

$ARGUMENTS
