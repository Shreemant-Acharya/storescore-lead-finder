#!/usr/bin/env python3
"""
robots_ai_check.py - Report which AI agents a store's robots.txt blocks.

Usage:
    python robots_ai_check.py example-store.com
    python robots_ai_check.py https://shop.example.com another-store.com
    python robots_ai_check.py -f stores.txt --json > results.json
    python robots_ai_check.py example.com --paths / /products/ /collections/all

Status per agent:
    BLOCKED  - every checked path is disallowed
    PARTIAL  - some checked paths are disallowed
    ALLOWED  - no checked path is disallowed

"Source" says where the decision came from: a group naming the agent
("explicit"), the "User-agent: *" group ("wildcard"), or nothing ("default").

Parsing follows RFC 9309: groups are merged per agent, the longest matching
rule wins, Allow wins a tie, and '*' / '$' wildcards are supported.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field, asdict
from urllib.parse import urlparse

# Crawlers and fetchers operated by AI companies (product tokens as they
# appear in robots.txt). Edit freely.
AI_AGENTS: dict[str, str] = {
    "GPTBot": "OpenAI (training)",
    "OAI-SearchBot": "OpenAI (ChatGPT search)",
    "ChatGPT-User": "OpenAI (user-triggered fetch)",
    "ClaudeBot": "Anthropic (training)",
    "Claude-SearchBot": "Anthropic (search)",
    "Claude-User": "Anthropic (user-triggered fetch)",
    "anthropic-ai": "Anthropic (legacy token)",
    "Claude-Web": "Anthropic (legacy token)",
    "Google-Extended": "Google (Gemini training)",
    "GoogleOther": "Google (R&D crawler)",
    "Google-CloudVertexBot": "Google (Vertex AI agents)",
    "Applebot-Extended": "Apple (AI training)",
    "PerplexityBot": "Perplexity (search index)",
    "Perplexity-User": "Perplexity (user-triggered fetch)",
    "meta-externalagent": "Meta (AI training)",
    "meta-externalfetcher": "Meta (user-triggered fetch)",
    "FacebookBot": "Meta (legacy AI token)",
    "Amazonbot": "Amazon (Alexa / AI)",
    "Bytespider": "ByteDance (AI training)",
    "CCBot": "Common Crawl (used for LLM datasets)",
    "cohere-ai": "Cohere",
    "cohere-training-data-crawler": "Cohere (training)",
    "MistralAI-User": "Mistral (user-triggered fetch)",
    "DuckAssistBot": "DuckDuckGo (DuckAssist)",
    "YouBot": "You.com",
    "AI2Bot": "Allen Institute for AI",
    "Diffbot": "Diffbot",
    "Timpibot": "Timpi",
    "omgili": "Webz.io",
    "Webzio-Extended": "Webz.io (AI training)",
    "ImagesiftBot": "ImageSift",
    "PanguBot": "Huawei (PanGu)",
    "img2dataset": "img2dataset scraper",
}

# Paths checked by default: the homepage plus typical store catalogue paths.
DEFAULT_PATHS = ["/", "/products/", "/collections/"]

FETCH_UA = "Mozilla/5.0 (compatible; robots-ai-check/1.0)"


# ----------------------------------------------------------------- parsing --

@dataclass
class Rule:
    allow: bool
    pattern: str
    regex: re.Pattern = field(repr=False)


def _compile(pattern: str) -> re.Pattern:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    body = ".*".join(re.escape(part) for part in pattern.split("*"))
    return re.compile(body + ("$" if anchored else ""))


def parse_robots(text: str) -> dict[str, list[Rule]]:
    """Return {lowercased user-agent token: [rules]}, groups merged."""
    groups: dict[str, list[Rule]] = {}
    current_agents: list[str] = []
    in_rules = False  # seen a rule since the last user-agent line?

    for raw in text.lstrip("﻿").splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (s.strip() for s in line.split(":", 1))
        key = key.lower()

        if key == "user-agent":
            if in_rules:  # a user-agent after rules starts a new group
                current_agents, in_rules = [], False
            token = value.lower()
            current_agents.append(token)
            groups.setdefault(token, [])
        elif key in ("allow", "disallow"):
            in_rules = True
            if not current_agents:
                continue  # rule before any user-agent: ignore
            if key == "disallow" and value == "":
                continue  # "Disallow:" (empty) means allow everything
            rule = Rule(key == "allow", value, _compile(value))
            for agent in current_agents:
                groups[agent].append(rule)
        # sitemap, crawl-delay, host, etc. don't affect grouping

    return groups


def find_group(groups: dict[str, list[Rule]], agent: str) -> tuple[str, list[Rule]]:
    """Pick the group that applies to `agent`: explicit > wildcard > default."""
    agent_l = agent.lower()
    for token, rules in groups.items():
        # Exact token match; also tolerate "GPTBot/1.0"-style version suffixes.
        if token == agent_l or token.split("/")[0] == agent_l.split("/")[0]:
            return "explicit", rules
    if "*" in groups:
        return "wildcard", groups["*"]
    return "default", []


def is_allowed(rules: list[Rule], path: str) -> bool:
    if path == "/robots.txt":
        return True
    best: Rule | None = None
    for rule in rules:
        if rule.regex.match(path):
            if (best is None
                    or len(rule.pattern) > len(best.pattern)
                    or (len(rule.pattern) == len(best.pattern) and rule.allow)):
                best = rule
    return best is None or best.allow


# ---------------------------------------------------------------- fetching --

@dataclass
class SiteResult:
    site: str
    robots_url: str
    http_status: int | None
    note: str
    agents: list[dict]


def robots_url_for(site: str) -> str:
    if "://" not in site:
        site = "https://" + site
    parsed = urlparse(site)
    return f"{parsed.scheme}://{parsed.netloc}/robots.txt"


def fetch(url: str, timeout: float) -> tuple[int | None, str, str]:
    """Return (status, body, final_url). status None = network failure."""
    req = urllib.request.Request(url, headers={"User-Agent": FETCH_UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(512_000)  # RFC 9309: parse at least 500 KiB
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.status, body.decode(charset, errors="replace"), resp.geturl()
    except urllib.error.HTTPError as e:
        return e.code, "", url
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        return None, str(reason), url


def check_site(site: str, paths: list[str], timeout: float) -> SiteResult:
    url = robots_url_for(site)
    status, body, final_url = fetch(url, timeout)

    if status is None:
        return SiteResult(site, url, None, f"fetch failed: {body}", [])

    # RFC 9309 semantics for non-200 responses.
    if 200 <= status < 300:
        if "<html" in body[:1000].lower():
            note = "robots.txt returned HTML (treated as empty)"
            groups = {}
        else:
            note = "ok" if final_url == url else f"ok (redirected to {final_url})"
            groups = parse_robots(body)
    elif 400 <= status < 500:
        note = f"HTTP {status}: no robots.txt, everything allowed"
        groups = {}
    else:
        note = f"HTTP {status}: server error, crawlers must assume full block"
        groups = {"*": [Rule(False, "/", _compile("/"))]}

    agents = []
    for agent, owner in AI_AGENTS.items():
        source, rules = find_group(groups, agent)
        blocked = [p for p in paths if not is_allowed(rules, p)]
        if len(blocked) == len(paths):
            verdict = "BLOCKED"
        elif blocked:
            verdict = "PARTIAL"
        else:
            verdict = "ALLOWED"
        agents.append({
            "agent": agent,
            "owner": owner,
            "status": verdict,
            "source": source,
            "blocked_paths": blocked,
        })
    return SiteResult(site, url, status, note, agents)


# ------------------------------------------------------------------ output --

def print_report(result: SiteResult, show_all: bool) -> None:
    print(f"\n=== {result.site} ===")
    print(f"robots.txt: {result.robots_url}  [{result.note}]")
    if not result.agents:
        return

    counts = {s: sum(a["status"] == s for a in result.agents)
              for s in ("BLOCKED", "PARTIAL", "ALLOWED")}
    print(f"AI agents: {counts['BLOCKED']} blocked, {counts['PARTIAL']} partial, "
          f"{counts['ALLOWED']} allowed (of {len(result.agents)})\n")

    rows = [a for a in result.agents if show_all or a["status"] != "ALLOWED"]
    if not rows:
        print("  No AI agents are blocked.")
        return
    order = {"BLOCKED": 0, "PARTIAL": 1, "ALLOWED": 2}
    rows.sort(key=lambda a: (order[a["status"]], a["agent"].lower()))
    w = max(len(a["agent"]) for a in rows)
    for a in rows:
        extra = ""
        if a["status"] == "PARTIAL":
            extra = "  blocked: " + ", ".join(a["blocked_paths"])
        print(f"  {a['status']:<8} {a['agent']:<{w}}  {a['source']:<8}  {a['owner']}{extra}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Report which AI agents a site's robots.txt blocks.")
    ap.add_argument("sites", nargs="*", help="domains or URLs, e.g. example-store.com")
    ap.add_argument("-f", "--file", help="file with one site per line")
    ap.add_argument("--paths", nargs="+", default=DEFAULT_PATHS,
                    help=f"paths to test (default: {' '.join(DEFAULT_PATHS)})")
    ap.add_argument("--all", action="store_true", help="also list allowed agents")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a report")
    ap.add_argument("--timeout", type=float, default=15.0, help="seconds per request")
    args = ap.parse_args()

    sites = list(args.sites)
    if args.file:
        with open(args.file, encoding="utf-8") as fh:
            sites += [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
    if not sites:
        ap.error("give at least one site or --file")

    results = [check_site(s, args.paths, args.timeout) for s in sites]

    if args.json:
        json.dump([asdict(r) for r in results], sys.stdout, indent=2)
        print()
    else:
        for r in results:
            print_report(r, args.all)
    return 0 if all(r.http_status is not None for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
