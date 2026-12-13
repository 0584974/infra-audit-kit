#!/usr/bin/env python3
"""Compare collector evidence with the curated register, without inferring identity or importing incomplete records."""
import argparse,json,re
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).parent
def lot(v):
    s=str(v or "")
    return str(int(s)) if s.isdigit() else s
def urlkey(v):
    u=urlparse(v or "")
    return (u.netloc.lower(),re.sub(r"^/el/","/",u.path).rstrip("/"))
def price(v):
    try:
        n=Decimal(str(v))
        return n if n.is_finite() and n>0 else None
    except (InvalidOperation,TypeError,ValueError):return None
def reconcile(candidates,history):
    direct=defaultdict(list);bylot=defaultdict(list);byurl=defaultdict(list)
    for r in history:
        if r["auction_house"]!="Karamitsos":continue
        direct[(str(r["sale_id"]),lot(r["lot_id"]))].append(r)
        bylot[lot(r["lot_id"])].append(r)
        byurl[urlkey(r["url"])].append(r)
    rows=[]
    for c in sorted(candidates,key=lambda x:x["url"]):
        p=price(c.get("catalogue_price"));n=lot(c.get("lot_id"));s=str(c.get("sale_id") or "")
        if c.get("catalogue_evidence")!="positive_realized_price_candidate" or not p or c.get("catalogue_price_currency")!="EUR" or not n or not s:
            state="no_positive_catalogue_evidence";hits=[]
        else:
            hits=direct[(s,n)] or byurl[urlkey(c["url"])]
            if hits:
                state="already_registered" if len(hits)==1 and hits[0]["status"]=="sold" and hits[0].get("price_currency")=="EUR" and price(hits[0].get("price"))==p else "conflicting_existing_record"
            else:
                hits=[r for r in bylot[n] if r.get("price_currency")=="EUR" and price(r.get("price"))==p]
                state="possible_cross_archive_duplicate" if hits else "needs_individual_lot_validation"
        rows.append({"url":c["url"],"sale_id":s or None,"lot_id":n or None,"catalogue_price":str(p) if p else None,"status":state,"history_refs":[{"sale_id":r["sale_id"],"lot_id":r["lot_id"],"url":r["url"]} for r in hits]})
    return {"observations":len(rows),"counts":dict(Counter(r["status"] for r in rows)),"rows":rows,"warning":"Matching auction and lot or direct URL plus price can identify an existing registry entry. Cross-archive lot/price matches are only duplicate candidates. No automatic import, deletion or merging."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        c={"url":"https://www.karamitsos.com/product/a/","sale_id":"25","lot_id":"06643","catalogue_price":"70.00","catalogue_price_currency":"EUR","catalogue_evidence":"positive_realized_price_candidate"}
        h={"auction_house":"Karamitsos","sale_id":"10623","lot_id":"6643","url":"https://other.invalid/lot/6643","price":70,"price_currency":"EUR","status":"sold"}
        assert reconcile([c],[h])["counts"]=={"possible_cross_archive_duplicate":1}
        assert reconcile([c],[dict(h,sale_id="25")])["counts"]=={"already_registered":1}
        assert reconcile([c],[dict(h,sale_id="25",price=75)])["counts"]=={"conflicting_existing_record":1}
        assert reconcile([c],[])["counts"]=={"needs_individual_lot_validation":1}
        print("Collector reconciliation self-test passed");return
    d=ROOT/"data";p=d/"collector_candidates.json";cs=json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    h=json.loads((ROOT/"historical_sales.json").read_text(encoding="utf-8"));out=reconcile(cs.values(),h)
    (d/"reconciliation.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Paberraha leidude võrdlus registriga","",out["warning"],"",f"Kirjeid: {out['observations']}.","","| Staatus | Arv |","|---|---:|"]
    for k,v in sorted(out["counts"].items()):md.append(f"| {k} | {v} |")
    md+=["","| Lot | Hind EUR | Kontroll |","|---|---:|---|"]
    for r in out["rows"]:md.append(f"| [{r['sale_id'] or '—'}/{r['lot_id'] or '—'}]({r['url']}) | {r['catalogue_price'] or '—'} | {r['status']} |")
    (d/"RECONCILIATION.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
