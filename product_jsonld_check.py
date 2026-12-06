#!/usr/bin/env python3
"""
product_jsonld_check.py - Check one product page per Shopify store for Product JSON-LD.

Usage:
    python product_jsonld_check.py gharsoaps.in brownliving.in bombaysweetshop.com
    python product_jsonld_check.py -f stores.txt

Steps per store: /products.json -> first product page -> save raw HTML ->
find Product JSON-LD -> check price/currency/availability -> check url domain.
Results are printed as a table and saved to product_jsonld_results.csv.
Standard library only, simple rules, no AI.
"""
import argparse, csv, json, re, urllib.request
from pathlib import Path
from urllib.parse import urlparse

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
HTML_DIR = Path("html")
CSV_FILE = "product_jsonld_results.csv"
COLS = ["store", "shopify", "jsonld", "price_cur_avail", "url_same_domain", "product_url", "notes"]


def bare_domain(s):
    """'https://www.Store.com/x' -> 'store.com' (www. removed)."""
    host = urlparse(s if "//" in s else "//" + s).hostname or ""
    return host.lower().removeprefix("www.")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", errors="replace")


PRODUCT_TYPES = {"Product", "ProductGroup"}
NEEDED = ("price", "priceCurrency", "availability")


def find_product(data):
    """Search JSON-LD (dicts, lists, @graph) for a Product or ProductGroup."""
    if isinstance(data, list):
        return next((p for p in map(find_product, data) if p), None)
    if isinstance(data, dict):
        t = data.get("@type")
        if PRODUCT_TYPES & set(t if isinstance(t, list) else [t]):
            return data
        return find_product(data.get("@graph", []))
    return None


def first_offer(item):
    o = (item.get("offers") or {}) if isinstance(item, dict) else {}
    return (o[0] if o else {}) if isinstance(o, list) else o


def offers_to_grade(p):
    """A ProductGroup is graded on each variant's offer (falling back to the
    group's own offer); a plain Product on its own first offer."""
    variants = p.get("hasVariant") or []
    variants = variants if isinstance(variants, list) else [variants]
    return [first_offer(v) or first_offer(p) for v in variants] or [first_offer(p)]


def missing_of(p):
    """Fields missing from at least one graded offer."""
    return [k for k in NEEDED if any(not o.get(k) for o in offers_to_grade(p))]


def find_products(html):
    """Return (number of JSON-LD blocks, list of Product dicts) found in a page."""
    blocks = re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
                        html, re.S | re.I)
    products = []
    for b in blocks:
        try:
            p = find_product(json.loads(b))
        except ValueError:
            continue
        if p:
            products.append(p)
    return len(blocks), products


def check_store(store):
    domain = bare_domain(store)
    row = dict.fromkeys(COLS, "-") | {"store": domain, "notes": ""}
    # 1) Shopify? Ask for /products.json
    try:
        products = json.loads(fetch(f"https://{domain}/products.json?limit=1"))["products"]
        handle = products[0]["handle"]
    except Exception as e:  # reason goes to notes: 404, timeout, not JSON, no products...
        return row | {"shopify": "not Shopify", "notes": f"products.json failed: {e}"[:120]}
    row["shopify"] = "yes"
    row["product_url"] = f"https://{domain}/products/{handle}"
    # 2) Download raw HTML of one product page
    try:
        html = fetch(row["product_url"])
    except Exception as e:
        return row | {"notes": f"page fetch failed: {e}"}
    HTML_DIR.mkdir(exist_ok=True)
    (HTML_DIR / f"{domain}.html").write_text(html, encoding="utf-8")
    # 3) Collect JSON-LD blocks and look for a Product
    n_blocks, products = find_products(html)
    if not products:
        return row | {"jsonld": "NO", "notes": f"{n_blocks} JSON-LD block(s), no Product"}
    row["jsonld"] = "YES"
    # Check 2: price, currency, availability (variants too, for a ProductGroup).
    # If the page has several Product blocks, grade the most complete one.
    product = min(products, key=lambda p: len(missing_of(p)))
    offer, missing = offers_to_grade(product)[0], missing_of(product)
    row["price_cur_avail"] = f"NO (missing {', '.join(missing)})" if missing else "YES"
    notes = [f"{len(products)} Product block(s)"] if len(products) > 1 else []
    if product.get("hasVariant"):
        notes.append(f"ProductGroup, {len(offers_to_grade(product))} variants")
    row["notes"] = "; ".join(notes)
    # Check 3: url domain matches store domain
    url = product.get("url") or offer.get("url")
    if not url:
        row["url_same_domain"] = "no url"
    elif url.startswith("/") and not url.startswith("//"):
        row["url_same_domain"] = "YES (relative)"
    else:
        found = bare_domain(url)
        row["url_same_domain"] = "YES" if found == domain else f"NO ({found})"
    return row


def main():
    ap = argparse.ArgumentParser(description="Check Product JSON-LD on Shopify stores.")
    ap.add_argument("stores", nargs="*", help="store domains")
    ap.add_argument("-f", "--file", help="file with one store per line (# = comment)")
    args = ap.parse_args()
    stores = list(args.stores)
    if args.file:
        with open(args.file, encoding="utf-8") as fh:
            stores += [ln.strip() for ln in fh if ln.strip() and not ln.strip().startswith("#")]
    if not stores:
        ap.error("give store domains and/or -f stores.txt")
    rows = [check_store(s) for s in stores]
    show = COLS[:5]
    widths = [max(len(c), *(len(str(r[c])) for r in rows)) for c in show]
    print("  ".join(c.ljust(w) for c, w in zip(show, widths)))
    for r in rows:
        print("  ".join(str(r[c]).ljust(w) for c, w in zip(show, widths)))
    with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nSaved {CSV_FILE} (raw HTML in {HTML_DIR}/)")


if __name__ == "__main__":
    main()
