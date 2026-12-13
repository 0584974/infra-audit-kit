#!/usr/bin/env python3
"""Non-destructive audit of market evidence. Missing data is not a failed sale."""
import argparse,datetime,json,re
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlparse
from city_analysis import date_bounds
ROOT=Path(__file__).parent
def normalized(s):
    return re.sub(r"[\s\-./]+","",str(s or "").upper())
def audit(rows,as_of):
    keys=set();urls=defaultdict(list);serials=defaultdict(list);issues=[];errors=[]
    def ref(r):return {"auction_house":r["auction_house"],"sale_id":r["sale_id"],"lot_id":r["lot_id"],"url":r.get("url")}
    for r in rows:
        k=(r["auction_house"],r["sale_id"],r["lot_id"])
        if k in keys:errors.append(dict(ref(r),issue="duplicate_lot_key"))
        keys.add(k)
        u=r.get("url")
        if not u or urlparse(u).scheme!="https":errors.append(dict(ref(r),issue="missing_or_invalid_source_url"))
        else:urls[urlparse(u)._replace(query="",fragment="").geturl()].append(ref(r))
        if r["status"]=="sold" and (not isinstance(r.get("price"),(int,float)) or r["price"]<=0):
            errors.append(dict(ref(r),issue="invalid_sold_price"))
        if r["status"]=="unsold" and r.get("price") is not None:
            errors.append(dict(ref(r),issue="unsold_with_sale_price"))
        if r["status"]=="sold" and r.get("price_basis")=="asking":
            errors.append(dict(ref(r),issue="asking_misclassified_as_sale"))
        flags=[]
        b=date_bounds(r.get("sale_period"))
        if not b:flags.append("sale_period_unknown_or_unparsed")
        elif b[1]>as_of:flags.append("sale_period_future_review")
        if not r.get("pick") and not r.get("hellas") and not r.get("reference_catalogue"):
            flags.append("catalogue_id_missing")
        if not r.get("issuer"):flags.append("issuer_not_recorded")
        if not r.get("grade") or not r.get("grading_company"):flags.append("grade_incomplete")
        if not r.get("price_basis") or "unverified" in r["price_basis"] or "unknown" in r["price_basis"]:flags.append("fee_basis_unverified")
        if r["sale_id"].startswith("product-"):flags.append("auction_id_unresolved")
        if r.get("lot_quantity") is None:flags.append("lot_quantity_not_recorded")
        elif r["lot_quantity"]>1:flags.append("multi_item_lot_not_unit_price")
        if r.get("object_type") in ("proof","proof_pair","specimen","specimen_proof","remainder","note_fragments","local_payment_order_set"):flags.append("separate_object_class")
        if r.get("denomination") is None and not r.get("denominations"):flags.append("denomination_missing")
        if not r.get("serial") and not r.get("serials"):flags.append("serial_not_recorded")
        # No identity claim: exact serial text plus catalogue and denomination is a review signal only.
        values=list(r.get("serials") or [])+([r["serial"]] if r.get("serial") else [])
        for s in set(normalized(v) for v in values):
            if s and r.get("pick") and r.get("denomination") is not None:
                sk=(r.get("issuer") or "",r["pick"],r["denomination"],r["currency"],s)
                serials[sk].append(ref(r))
        if flags:issues.append(dict(ref(r),flags=flags))
    shared=[{"url":u,"references":v} for u,v in urls.items() if len(v)>1]
    repeated=[{"signature":list(k),"references":v} for k,v in serials.items() if len(v)>1]
    return {"as_of":as_of.isoformat(),"observations":len(rows),"errors":errors,"flag_counts":dict(Counter(f for r in issues for f in r["flags"])),"review_queue":issues,"shared_source_pages":shared,"possible_repeat_serials":repeated,"warning":"Flags are evidence gaps, not proof of inaccurate records. Shared archive pages may contain multiple distinct lots. Repeated serials may indicate repeat sales, transcription errors or separate issues; do not merge automatically. A date absent from the source is unknown, not invented."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    today=datetime.date.today()
    if a.self_test:
        r={"auction_house":"test","sale_id":"1","lot_id":"1","url":"https://example.com/lot","status":"sold","price":10,"price_basis":"hammer","pick":"S1","denomination":10,"currency":"drachmai","serial":"AB 123","issuer":"Bank","lot_quantity":1}
        x=audit([r,dict(r,lot_id="2",serial="AB-123")],today)
        assert not x["errors"] and len(x["possible_repeat_serials"])==1
        assert len(x["shared_source_pages"])==1
        assert audit([r,r],today)["errors"]
        assert audit([dict(r,status="unsold")],today)["errors"]
        assert audit([dict(r,price_basis="asking")],today)["errors"]
        print("Banknote audit self-test passed");return
    rows=json.loads((ROOT/"historical_sales.json").read_text(encoding="utf-8"))
    out=audit(rows,today);d=ROOT/"data";d.mkdir(exist_ok=True)
    (d/"quality_audit.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Paberrahaandmete kvaliteedikontroll","",out["warning"],"",f"Kirjeid: {out['observations']}; struktuurivigu: {len(out['errors'])}; korduva seerianumbri kandidaatrühmi: {len(out['possible_repeat_serials'])}.","","| Kontroll | Kirjeid |","|---|---:|"]
    for k,v in sorted(out["flag_counts"].items(),key=lambda x:(-x[1],x[0])):md.append(f"| {k} | {v} |")
    md+=["","## Kontrollijärjekord","","| Oksjon ja lot | Puuduvad või täpsustatavad andmed |","|---|---|"]
    for r in out["review_queue"]:md.append(f"| [{r['auction_house']} {r['sale_id']}/{r['lot_id']}]({r['url']}) | {', '.join(r['flags'])} |")
    md+=["","## Võimalikud korduvad seerianumbrid",""]
    for g in out["possible_repeat_serials"]:
        md.append("- "+str(g["signature"])+": "+", ".join(f"[{r['sale_id']}/{r['lot_id']}]({r['url']})" for r in g["references"]))
    (d/"QUALITY.md").write_text("\n".join(md)+"\n",encoding="utf-8")
    if out["errors"]:raise SystemExit("Structural data errors; inspect quality audit.")
if __name__=="__main__":main()
