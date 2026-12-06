# storescore-lead-finder

A small tool that finds Indian Shopify stores with problems an AI shopping agent would hit, and decides which store owners are worth emailing.

**I picked the stores and verified every flagged result by hand.** Claude Code wrote the code; I decided what to check, chose the stores, and checked the output against the real pages.

## Why this check
General Machines' CartTrace-100k research found that AI shopping agents fail most at reading product facts, not at checkout, and it tested sandbox stores rather than live ones. This tool checks real Indian Shopify stores for the basics an agent needs to read a product.

## What it checks
| Script | Checks |
|---|---|
| `robots_ai_check.py` | Does robots.txt block AI bots (GPTBot, ClaudeBot, PerplexityBot and others) from product pages? |
| `product_jsonld_check.py` | On one product page: is there Product data (JSON-LD), does it include price, currency and availability, and does its URL use the store's own domain? |
| `lead_list.py` | Combines both, adds a description check (empty or under 50 characters), and sets `email = YES` if any check fails |

Plain rules, no AI model: every check is a yes/no that should give the same answer every time. Python standard library only.

## How to run
```
python robots_ai_check.py -f stores.txt
python product_jsonld_check.py -f stores.txt
python lead_list.py
```
Output: `lead_list.csv`, one row per store, with the product URL that was checked.

## Results (20 stores)
- 0 of 20 block AI bots.
- 20 of 20 have Product data with price, currency and availability.
- 5 flagged. I opened each product page by hand. Headphone Zone was dropped because the product checked was a demo unit.
- **4 leads:**
  - **gharsoaps.in**: product data points agents to gharsoaps.shop, a separate copy of the store, and the description is empty
  - **kyari.co**, **kreo-tech.com**, **chappers.in**: real, buyable products with no description, on the page or in the data

## False alarms I caught by hand
- **Bewakoof**: flagged as partly blocked on a path the site doesn't use
- **Suta, Chappers, Kreo**: "no price" was wrong. Prices were nested inside product variants (ProductGroup). Fixed.
- **Snitch, Third Wave Coffee**: the stores had moved domains, so the old address gave wrong results. Fixed the list.

## Limits
- Checks one product per store (the first in `/products.json`)
- Reads raw HTML only, like a simple agent. Data added by JavaScript isn't seen.
- Some cases haven't appeared in real data yet: blocked bots, missing URLs, stores that can't be checked

## What I'd do next
- Drop the basic schema checks as a lead filter. Shopify fills them in, so 20/20 passed.
- Check 5–10 products per store, not one
- Go deeper: product facts in search and collection results, pre-order stock status

Built with Claude Code.
