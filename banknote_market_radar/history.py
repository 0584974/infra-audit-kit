#!/usr/bin/env python3
"""Offline analysis of curated, permitted banknote sale observations."""
import argparse,json,statistics
from pathlib import Path
from collections import defaultdict,Counter
ROOT=Path(__file__).parent
def analyze(rows,targets):
    seen=set();groups=defaultdict(list);regions=defaultdict(Counter)
    for r in rows:
        key=(r["auction_house"],r["sale_id"],r["lot_id"])
        if key in seen:raise ValueError("Duplicate observation: "+str(key))
        seen.add(key)
        if r["status"]=="unsold" and r["price"] is not None:raise ValueError("Unsold lot has sale price")
        if r["status"]=="sold" and (r["price"] is None or r["price"]<=0):raise ValueError("Missing sale price")
        regions[r["territory"]][r["status"]]+=1
        if not r.get("pick"):continue
        # Exact comparison strata preserve variant, grade, quality and price basis.
        k=tuple(r.get(x) for x in ("territory","pick","hellas","object_type","grading_company","grade","quality","price_currency","price_basis","year","denomination","currency","issue_date","grabowski","stamp_variant","lot_quantity"))
        groups[k].append(r)
    results=[]
    for k,rs in groups.items():
        sold=[r["price"] for r in rs if r["status"]=="sold"]
        results.append({"territory":k[0],"pick":k[1],"hellas":k[2],"object_type":k[3],"grading_company":k[4],"grade":k[5],"quality":k[6],"currency":k[7],"price_basis":k[8],"year":k[9],"denomination":k[10],"denomination_currency":k[11],"issue_date":k[12],"grabowski":k[13],"stamp_variant":k[14],"lot_quantity":k[15],"observed":len(rs),"sold":len(sold),"median":statistics.median(sold) if len(sold)>=3 and all(k[i] is not None for i in (0,1,3,4,5,7,8,9,10,11)) else None,"min":min(sold) if sold else None,"max":max(sold) if sold else None,"observations":rs})
    comparisons=[]
    for t in targets:
        matches=[r for r in rows if r.get("pick") and r["pick"].casefold()==t["pick"].casefold() and r["year"]==t["year"] and r["denomination"]==t["denomination"] and r["currency"]==t["currency"] and r["territory"]=="Greece" and r["object_type"]=="issued_note"]
        comparisons.append({"target":t,"same_catalogue_candidates":matches,"warning":"No exact grade comparison if target grade is unverified. No valuation or bid limit."})
    return {"observations":len(rows),"statuses":dict(Counter(r["status"] for r in rows)),"regions":{k:dict(v) for k,v in regions.items()},"strata":results,"watchlist_comparisons":comparisons,"warning":"Curated sample, not market coverage. Missing grade, quality or variety is unknown, not equivalent. Reported realized prices may include fees; no currency conversion. No automation retrieves data from NumisBids."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        r=dict(auction_house="test",sale_id="1",lot_id="1",status="sold",price=28,territory="Greece",pick="110a",hellas=None,object_type="issued_note",grading_company="PMG",grade="65",quality="EPQ",price_currency="EUR",price_basis="test")
        o=analyze([r,dict(r,lot_id="2",grade="58"),dict(r,lot_id="3",status="unsold",price=None)],[])
        assert len(o["strata"])==2 and o["statuses"]=={"sold":2,"unsold":1}
        assert all(g["median"] is None for g in o["strata"])
        print("Banknote history self-test passed");return
    rows=json.loads((ROOT/"historical_sales.json").read_text())
    targets=json.loads((ROOT/"sources_and_targets.json").read_text())["watchlist"]
    out=analyze(rows,targets);d=ROOT/"data";d.mkdir(exist_ok=True)
    (d/"history_summary.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
    md=["# Kreeka paberrahade ajaloolised müügid","",out["warning"],"",f"Vaatlusi: {out['observations']}; müüdud: {out['statuses'].get('sold',0)}; müümata: {out['statuses'].get('unsold',0)}.","","| Piirkond | Aasta | Nimiväärtus | Pick / Hellas | Säilivus | Tulemus |","|---|---:|---|---|---|---|"]
    for r in sorted(rows,key=lambda x:(x["territory"],x["year"] if x["year"] is not None else 9999,x["lot_id"])):
        grade=" ".join(str(r[k]) for k in ("grading_company","grade","quality") if r.get(k)) or "—"
        price=str(r["price"])+" "+r["price_currency"] if r["status"]=="sold" else "müümata"
        md.append(f"| {r['territory']} | {r['year'] or '—'} | {r['denomination']} {r['currency']} | {r.get('pick') or '—'} / {r.get('hellas') or '—'} | {grade} | [{price}]({r['url']}) |")
    md+=["","## Jälgimisnimekirja võrdlused",""]
    for c in out["watchlist_comparisons"]:
        t=c["target"];md.append(f"- [{t['year']} — {t['denomination']} {t['currency']}, Pick {t['pick']}]({t['url']}): {len(c['same_catalogue_candidates'])} ajaloolist kataloogikandidaati. {c['warning']}")
    (d/"HISTORY.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
