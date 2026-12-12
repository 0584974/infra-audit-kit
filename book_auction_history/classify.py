#!/usr/bin/env python3
"""Conservative title-based object-type triage; not bibliographic authentication."""
import csv, json, re, statistics
from pathlib import Path
from collections import Counter, defaultdict

ROOT=Path("book_auction_history/data")
FRAGMENT=re.compile(r"\b(?:single\s+(?:leaf|folio|page)|loose\s+(?:leaf|leaves|page)|fragment(?:s)?|feuillet(?:s)?|einzelblatt|einzelblätter|foglio\s+sciolto|leaf\s+from|blatt\s+aus)\b",re.I)
INCOMPLETE=re.compile(r"\b(?:incomplete|incomplet|unvollständig|mutilated|defective|missing\s+(?:leaves|pages|title\s*page)|lacks?\s+(?:leaves|pages|title\s*page))\b",re.I)
VOLUME=re.compile(r"\b(?:vol(?:ume|umen|\.|)\s*(?:[ivxlcdm]+|\d+)|tome\s+[ivxlcdm\d]+|band\s+[ivxlcdm\d]+|opera\s+[ivxlcdm\d]+|(?:pars|liber)\s+[ivxlcdm\d]+)\b",re.I)
OTHER=re.compile(r"\b(?:manuscript|manuscrit|handschrift|facsimile|faksimile|reprint|map\s+of|carte\s+de|engraving\s+of)\b",re.I)
COMPLETE=re.compile(r"\b(?:complete\s+(?:copy|set|text|work|edition)|exemplaire\s+complet|vollständiges\s+exemplar)\b",re.I)
def classify(title):
    if FRAGMENT.search(title):return "fragment_signal"
    if INCOMPLETE.search(title):return "incomplete_signal"
    if OTHER.search(title):return "other_or_reproduction_signal"
    if VOLUME.search(title):return "volume_signal"
    if COMPLETE.search(title):return "complete_claim_in_title"
    return "unverified"
def main():
    assert classify("Single leaf from an incunable")=="fragment_signal"
    assert classify("Opera Vol. IV")=="volume_signal"
    assert classify("Complete copy of a manuscript")=="other_or_reproduction_signal"
    assert classify("Sermones")=="unverified"
    with (ROOT/"lots.csv").open(encoding="utf-8",newline="") as f: rows=list(csv.DictReader(f))
    counts=Counter();groups=defaultdict(list)
    for r in rows:
        kind=classify(r["title"])
        r["object_type_signal"]=kind
        counts[kind]+=1
        if r["status"]=="sold" and r["year"].isdigit() and int(r["year"])<1800:
            try:price=float(r["archive_price_eur"])
            except (TypeError,ValueError):continue
            groups[(r["period"],kind)].append(price)
    with (ROOT/"classified_lots.csv").open("w",encoding="utf-8",newline="") as f:
        if rows:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    out={"counts":dict(counts),"groups":[{"period":p,"signal":k,"n":len(v),"median_eur":round(statistics.median(v),2),"min_eur":min(v),"max_eur":max(v)} for (p,k),v in sorted(groups.items())],"warning":"Title-based signals only; unverified is not complete. Public archive coverage is biased. Manual collation required before purchase."}
    (ROOT/"classification.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(out["counts"],ensure_ascii=False))
if __name__=="__main__":main()
