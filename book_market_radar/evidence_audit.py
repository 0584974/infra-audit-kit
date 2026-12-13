#!/usr/bin/env python3
"""Audit evidence provenance without silently repairing or promoting claims."""
import argparse,datetime,json,re
from collections import Counter
from decimal import Decimal,InvalidOperation
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).parent
def audit(offers,as_of):
    issues=[];errors=[];seen=set()
    for x in offers:
        r=x["offer"];u=r["url"];flags=[]
        if u in seen:errors.append({"url":u,"issue":"duplicate_url"})
        seen.add(u)
        if urlparse(u).scheme!="https":flags.append("source_url_review")
        y=r.get("year");candidate=r.get("year_candidate")
        if not y:flags.append("publication_year_missing")
        if not y and candidate:flags.append("candidate_year_unverified")
        if y and candidate and str(y)!=str(candidate):flags.append("conflicting_year_evidence")
        if r.get("metadata_evidence","").startswith("cached"):flags.append("cached_metadata_review")
        if r.get("metadata_url") and r["metadata_url"]!=u:flags.append("metadata_from_other_listing")
        if not r.get("seller"):flags.append("seller_missing")
        if not r.get("seller_ref"):flags.append("stock_reference_missing")
        if not r.get("author") and not r.get("listing_author"):flags.append("author_missing")
        if r.get("listing_author") and not r.get("author"):flags.append("listing_heading_not_verified_author")
        if r.get("status") in ("indexed_unverified","discovered_unverified"):flags.append("availability_unverified")
        if r.get("status")=="listed_subject_to_prior_sale" and not str(r.get("evidence","")).startswith("direct_http"):flags.append("stock_claim_evidence_review")
        if r.get("price") is not None:
            try:price=Decimal(str(r["price"]))
            except (InvalidOperation,ValueError):price=Decimal(0)
            if not price.is_finite() or price<=0:errors.append({"url":u,"issue":"invalid_price"})
            if not r.get("currency"):errors.append({"url":u,"issue":"missing_price_currency"})
        if r.get("status")=="sold" and r.get("price_type") in ("asking","current_bid"):errors.append({"url":u,"issue":"sold_price_type_conflict"})
        try:
            age=(as_of-datetime.date.fromisoformat(r["last_observed"][:10])).days
            if age>3 or age<0:flags.append("observation_age_review")
        except (ValueError,TypeError,KeyError):flags.append("observation_date_missing")
        if flags:issues.append({"url":u,"title":r["title"],"flags":flags})
    return {"as_of":as_of.isoformat(),"observations":len(offers),"errors":errors,"flag_counts":dict(Counter(f for r in issues for f in r["flags"])),"review_queue":issues,"warning":"Flags are review signals, not proof of false data. Seller-reported year and availability do not authenticate an edition or physical copy."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    today=datetime.date.today()
    if a.self_test:
        r={"url":"https://example.com/a","title":"Test","status":"sold","price_type":"asking","price":"10","currency":"EUR"}
        assert audit([{"offer":r}],today)["errors"]
        r.update(status="indexed_unverified",year=1500,year_candidate=1510)
        out=audit([{"offer":r}],today)
        assert not out["errors"] and out["flag_counts"]["conflicting_year_evidence"]==1
        print("Book evidence audit self-test passed");return
    d=ROOT/"data";offers=json.loads((d/"offer_analysis.json").read_text(encoding="utf-8"))["items"]
    out=audit(offers,today);(d/"evidence_audit.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Raamatute andmetõendite kontroll","",out["warning"],"",f"Kirjeid: {out['observations']}; struktuurivigu: {len(out['errors'])}.","","| Kontroll | Kirjeid |","|---|---:|"]
    for k,v in sorted(out["flag_counts"].items(),key=lambda x:(-x[1],x[0])):md.append(f"| {k} | {v} |")
    md+=["","## Kontrollijärjekord","","| Teos | Kontroll |","|---|---|"]
    for r in out["review_queue"]:md.append(f"| [{r['title'].replace('|','/').replace(chr(10),' ')}]({r['url']}) | {', '.join(r['flags'])} |")
    (d/"EVIDENCE.md").write_text("\n".join(md)+"\n",encoding="utf-8")
    if out["errors"]:raise SystemExit("Structural evidence errors; inspect report.")
if __name__=="__main__":main()
