"""lead_list.py - Combine robots_ai_check and product_jsonld_check into lead_list.csv.
Usage: python lead_list.py   (reads stores.txt). email = YES if any check fails;
a store that can't be checked is noted, not failed. Simple rules, no AI."""
import csv, json, re
import robots_ai_check as rac
import product_jsonld_check as pjc

MIN_DESC = 50  # a description shorter than this fails
COLS = ["store", "product_url", "ai_bots_blocked", "jsonld", "price_currency_availability",
        "url_same_domain", "description_length", "notes", "email"]


def text_len(s):
    """Number of characters once HTML tags and extra spaces are removed."""
    return len(" ".join(re.sub(r"<[^>]+>", " ", str(s or "")).split()))


def check(store):
    domain = pjc.bare_domain(store)
    row = dict.fromkeys(COLS, "-") | {"store": domain}
    notes, fails = [], []
    # 1) AI bots blocked in robots.txt (BLOCKED + PARTIAL)
    site = rac.check_site(domain, rac.DEFAULT_PATHS, 15)
    if site.http_status is None or site.http_status >= 500:
        notes.append(f"robots.txt can't check ({site.note})")
    else:
        statuses = [a["status"] for a in site.agents]
        partial = statuses.count("PARTIAL")
        row["ai_bots_blocked"] = statuses.count("BLOCKED") + partial
        notes += [f"{partial} partial"] if partial else []
        fails += ["bots"] if row["ai_bots_blocked"] else []
    # 2) Product JSON-LD, price/currency/availability, url domain
    r = pjc.check_store(domain)
    row["jsonld"], row["product_url"] = r["jsonld"], r["product_url"]
    if r["jsonld"] != "YES":  # "-" = not Shopify / page down (no fail), "NO" = fail
        notes.append(r["notes"] if r["jsonld"] == "NO" else f"can't check: {r['notes']}")
        fails += ["jsonld"] if r["jsonld"] == "NO" else []
    else:
        price, url = r["price_cur_avail"], r["url_same_domain"]
        row["price_currency_availability"] = "YES" if price == "YES" else "NO"
        if price != "YES":
            fails.append("price")
            notes.append(price.removeprefix("NO ").strip("()"))
        if url == "no url":
            notes.append("no url in JSON-LD")
        else:
            row["url_same_domain"] = "YES" if url.startswith("YES") else "NO"
            if url.startswith("NO"):
                fails.append("url")
                notes.append(f"url on {url.removeprefix('NO ').strip('()')}")
        # 3) Description length (the JSON-LD one, which AI bots see)
        _, products = pjc.find_products((pjc.HTML_DIR / f"{domain}.html").read_text(encoding="utf-8"))
        product = min(products, key=lambda p: len(pjc.missing_of(p)))  # same pick as pjc
        n = row["description_length"] = text_len(product.get("description"))
        if n < MIN_DESC:
            fails.append("description")
            notes.append("description empty" if n == 0 else "description short")
            try:
                body = json.loads(pjc.fetch(f"https://{domain}/products.json?limit=1"))["products"][0]["body_html"]
                if text_len(body) > n:
                    notes.append(f"products.json description is {text_len(body)} chars")
            except Exception:
                pass
    return row | {"notes": "; ".join(notes), "email": "YES" if fails else "NO"}


with open("stores.txt", encoding="utf-8") as fh:
    rows = [check(s.strip()) for s in fh if s.strip() and not s.strip().startswith("#")]
with open("lead_list.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)
for r in rows:
    print(f"{r['store']:<24} email={r['email']:<4} {r['notes']}")
print(f"\nSaved lead_list.csv ({len(rows)} stores)")
