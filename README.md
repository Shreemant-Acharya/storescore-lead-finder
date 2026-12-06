# StoreScore lead finder

Finds Indian Shopify stores with problems that AI shopping agents (ChatGPT, Claude, Perplexity and others) would hit, and decides which stores to email. Python standard library only, simple rules, no AI model.

## How to run

```
python robots_ai_check.py -f stores.txt       # which AI bots robots.txt blocks
python product_jsonld_check.py -f stores.txt  # Product JSON-LD on one product page
python lead_list.py                           # both checks + description -> lead_list.csv
```

`lead_list.py` sets email = YES if any check fails: an AI bot is blocked, Product JSON-LD is missing, price/currency/availability is missing, the url is on another domain, or the description is empty or under 50 characters. A store that can't be checked is noted, not failed.

## What I found on 20 stores

5 stores flagged, all for an empty product description: gharsoaps.in, chappers.in, kyari.co, kreo-tech.com and headphonezone.in. gharsoaps.in's url also points to a different domain (gharsoaps.shop). No store blocks AI bots.

## False alarms caught by hand

Checking by hand, I caught false alarms on Bewakoof, Suta, Chappers, Kreo, Snitch and Third Wave Coffee. Fixes now in the code:

- ProductGroup pages are graded on each variant's offer
- if a page has several Product blocks, the most complete one is graded
- relative urls and `www.` count as the same domain
- a missing url is a note, not a fail
- a robots.txt server error is "can't check", not "all bots blocked"

## Limits

- One product per store (the first in `/products.json`), and it can change between runs.
- Raw HTML only: JSON-LD added later by JavaScript is not seen.
- Some cases haven't come up on real data yet: blocked bots, stores that can't be checked, a missing url, and the "products.json description is longer" note.

Built with Claude Code.
