#!/usr/bin/env python3
"""Maaritsa public register monitor: control-document validation before alerts."""
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
STATE = ROOT / "state.json"
REPORT = ROOT / "report.json"
CONTROLS = {"kanepi": ("7-6/2026/139-1", "7-6/2026/139-2"), "maru": ("6-8/25/4159-5",)}
WORDS = ("maaritsa", "kiriku tee 5", "28401:001:0376", "6-8/25/4159", "7-6/2026/139")


def normalize(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def relevant(value):
    return any(s in normalize(value).casefold() for s in WORDS)


def get(session, method, url, **kwargs):
    last = None
    for attempt in range(2):
        try:
            r = session.request(method, url, timeout=(8, 15), **kwargs)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            last = e
            if attempt < 1:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{method} {url}: {type(last).__name__}: {last}")


def kanepi(session):
    endpoint = "https://adr.novian.ee/kanepi_vald/kiirotsing"
    found, links, errors, answered, preview, blocked = set(), {}, [], 0, [], False
    for query in ("7-6/2026/139", "Maaritsa", "Kiriku tee 5", "28401:001:0376"):
        try:
            r = get(session, "POST", endpoint, data={"input": query, "pageNumber": "1"},
                    headers={"Referer": "https://adr.novian.ee/kanepi_vald"})
            if "<" not in r.text[:200]:
                raise ValueError("Non-HTML response")
            soup = BeautifulSoup(r.text, "html.parser")
            for tag in soup(("script", "style", "noscript")):
                tag.decompose()
            visible = normalize(soup.get_text(" ", strip=True))
            if "Anubis" in visible or "Kontrollime, et sa ei ole bott" in visible:
                blocked = True
                preview.append({"query":query,"block":"Anubis anti-bot challenge"})
                continue
            preview.append({"query": query, "first_chars": visible[:300]})
            answered += 1
            for control in CONTROLS["kanepi"]:
                if control.casefold() in visible.casefold():
                    found.add(control)
            for a in soup.select("a[href]"):
                title = normalize(a.get_text(" ", strip=True))
                url = urljoin(r.url, a["href"])
                if title and (relevant(title) or relevant(url)):
                    links[url] = {"url": url, "title": title[:160]}
        except Exception as e:
            errors.append(f"{query}: {type(e).__name__} {e}"[:320])
    return {"health": "verified" if found else ("blocked_antibot" if blocked else ("control_not_found" if answered else "request_failed")),
            "controls": sorted(found), "answered": answered, "links": list(links.values())[:90],
            "errors": errors, "preview": preview}


def find_org(data):
    candidates = []
    def walk(v):
        if isinstance(v, dict):
            if any("maa- ja ruumi" in normalize(x).casefold() for x in v.values() if isinstance(x, str)):
                candidates.append(v)
            for x in v.values(): walk(x)
        elif isinstance(v, list):
            for x in v: walk(x)
    walk(data)
    for c in candidates:
        for k in ("id", "value", "orgId", "organizationId", "code"):
            if k in c and str(c[k]).isdigit():
                return str(c[k])
    return None


def relevant_maru(row):
    title = normalize(row.get("title") or row.get("name")).casefold()
    raw = json.dumps(row, ensure_ascii=False).casefold()
    return ("28401:001:0376" in raw or
            ("kiriku tee 5" in title and ("kanepi" in title or "maaritsa" in title)) or
            ("maaritsa" in title and ("issandamuutmise" in title or "õigeusu kirik" in title or ("maareform" in title and "kiriku tee 5" in title))))


def maru(session):
    base = "https://adr.envir.ee"
    # Shared PDR radar uses org 71; use it only as a fallback and still require
    # the known control document before marking the channel verified.
    org = None
    option_error = None
    try:
        opts = get(session, "GET", base + "/api/v1/options/name/organization.json").json()
        org = find_org(opts)
    except Exception as e:
        option_error = str(e)[:200]
    if not org:
        org = "71"
        option_error = option_error or "Organization lookup did not return an ID"
    found, links, errors, answered, preview, keys = set(), {}, [], 0, [], set()
    if option_error:
        preview.append({"organization_lookup": "fallback_control_required", "error": option_error})
    for query in ("Kiriku tee 5", "Maaritsa", "6-8/25/4159"):
        try:
            r = get(session, "GET", base + "/api/v1/documents.json",
                    params={"orgId": org, "title": query, "limit": 50, "offset": 0})
            data = r.json()
            rows = data.get("data") or data.get("documents") or []
            filtered, total = data.get("recordsFiltered"), data.get("recordsTotal")
            if not isinstance(rows, list) or filtered is None:
                raise ValueError("PDR response missing data / recordsFiltered")
            if total is not None and int(total) > 5 and int(filtered) == int(total):
                raise ValueError("Search filter possibly ignored")
            answered += 1
            preview.append({"query": query, "filtered": filtered, "returned": len(rows)})
            for row in rows:
                text = json.dumps(row, ensure_ascii=False)
                for control in CONTROLS["maru"]:
                    if control in text:
                        found.add(control)
                if relevant_maru(row):
                    keys.update(row.keys())
                    docid = row.get("id") or row.get("guid") or row.get("documentId")
                    if docid:
                        url = f"{base}/et/document.html?id={docid}"
                        links[url] = {"url": url,
                                      "title": normalize(row.get("title") or row.get("name"))[:160],
                                      "number": normalize(row.get("regCode") or row.get("registrationNumber") or row.get("regNumber") or row.get("number"))[:80],
                                      "date": normalize(row.get("regDate") or row.get("registeredAt") or row.get("registrationDate") or row.get("date"))[:40]}
        except Exception as e:
            errors.append(f"{query}: {type(e).__name__} {e}"[:320])
    return {"health": "verified" if found else ("control_not_found" if answered else "request_failed"),
            "orgId": org, "controls": sorted(found), "answered": answered,
            "links": list(links.values())[:100], "errors": errors, "preview": preview, "sample_field_names": sorted(keys)}


def main():
    before = json.loads(STATE.read_text()) if STATE.exists() else {"health": {}, "seen": {}}
    s = requests.Session()
    s.headers.update({"User-Agent": "MaaritsaPublicRecordsMonitor/1.0 (public register monitoring)",
                      "Accept-Language": "et-EE,et;q=0.9,en;q=0.6"})
    sources = {}
    for key, check in (("kanepi", kanepi), ("maru", maru)):
        try:
            sources[key] = check(s)
        except Exception as e:
            sources[key] = {"health": "request_failed", "errors": [f"{type(e).__name__}: {e}"[:400]]}
    future = {"health": dict(before.get("health", {})), "seen": dict(before.get("seen", {}))}
    events = []
    for key, info in sources.items():
        health = info["health"]
        old = before.get("health", {}).get(key)
        future["health"][key] = health
        if health != old:
            events.append({"kind": "health_change", "source": key, "from": old, "to": health})
        if health != "verified":
            continue
        urls = {x["url"] for x in info.get("links", []) if x.get("url")}
        previous = set(before.get("seen", {}).get(key, []))
        if key not in before.get("seen", {}):
            future["seen"][key] = sorted(urls)  # only first successful observation is baseline
        else:
            newly_seen = urls - previous
            if newly_seen:
                events.append({"kind": "new_documents", "source": key,
                               "documents": [x for x in info["links"] if x["url"] in newly_seen]})
            future["seen"][key] = sorted(urls | previous)
    good = sources["maru"]["health"] == "verified" and sources["kanepi"]["health"] == "verified"
    partial = sources["maru"]["health"] == "verified" and not good
    report = {"time_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "overall_health": "verified" if good else ("partial_verified" if partial else "unverified"),
              "sources": sources, "events": events}
    future["last_checked_utc"] = report["time_utc"]
    future["overall_health"] = report["overall_health"]
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    STATE.write_text(json.dumps(future, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False)[:12000])
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as out:
            out.write("## Maaritsa registrikontroll\n\n")
            for name, info in sources.items():
                out.write(f"- **{name}**: {info['health']}; controls: {', '.join(info.get('controls', [])) or 'none'}\n")
            out.write(f"\n**Overall:** {'VERIFIED' if good else ('PARTIAL VERIFIED (MaRu)' if partial else 'UNVERIFIED')}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
