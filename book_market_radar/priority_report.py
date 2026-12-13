#!/usr/bin/env python3
"""Prioritized reading list, not purchase recommendations or proof of market value."""
import argparse,json,datetime
from collections import Counter
from decimal import Decimal,InvalidOperation
from pathlib import Path
ROOT=Path(__file__).parent
def date(v):
    try:return datetime.date.fromisoformat(str(v)[:10])
    except (ValueError,TypeError):return None
def amount(v):
    try:
        n=Decimal(str(v));return n if n.is_finite() and n>0 else None
    except (InvalidOperation,ValueError):return None
def year(v):
    try:
        y=int(v);return y if 1400<=y<=2100 else None
    except (ValueError,TypeError):return None
def classify(x,today):
    r=x["offer"];y=year(r.get("year"));candidate=year(x.get("year_candidate"))
    price=amount(r.get("price"));status=r.get("status")
    stamp=date(r.get("last_observed"));age=(today-stamp).days if stamp else None
    freshness="unknown" if age is None or age<0 else "recent_observation" if age<=3 else "recheck_required"
    priority=min([m["priority"] for m in x.get("matches",[])]+[99])
    target=priority<99
    if status=="sold":group="historical_only"
    elif status in ("not_listed_as_in_stock","availability_unknown"):group="availability_review"
    elif r.get("object_type")=="ecclesiastical_document":group="documents"
    elif y and y<1600:group="early_prints"
    elif y and y<=1700:group="seventeenth_century"
    elif not y and candidate and candidate<=1700:group="early_year_candidates"
    elif not y and target:group="target_year_unknown"
    elif y and target and y<=1900:group="supporting_collection"
    elif not y:group="other_year_unknown"
    else:group="other"
    return {"group":group,"title":r["title"],"url":r["url"],"source":r.get("source"),
        "year":y,"year_candidate":candidate if y is None else None,"status":status,
        "price":str(price) if price else None,"currency":r.get("currency"),
        "price_type":r.get("price_type"),"last_observed":r.get("last_observed"),
        "freshness":freshness,"target_priority":priority if target else None,
        "targets":[m["label"] for m in x.get("matches",[])],
        "affordable_asking_example":bool(price and price<=500 and r.get("currency")=="EUR" and r.get("price_type")=="asking" and status=="listed_subject_to_prior_sale" and freshness=="recent_observation"),
        "historical_lot_candidates":sorted({s["lot"] for m in x.get("matches",[]) for s in m.get("sales",[]) if s.get("lot") and not s.get("same_lot")})}
def analyze(data,today):
    items=[classify(x,today) for x in data["items"]]
    groups=dict(Counter(x["group"] for x in items))
    return {"as_of":today.isoformat(),"observations":len(items),"groups":groups,
            "known_year":sum(x["year"] is not None for x in items),
            "candidate_year":sum(x["year_candidate"] is not None for x in items),
            "items":items,"warning":"Rühmad on kontrollimise järjekord, mitte ostusoovitused ega turuväärtus. Müüja hinnad ja oksjoni hetkepakkumised on eri hinnaliigid. Viimane vaatlus ei kinnita praegust saadavust. Aasta kandidaat ei ole kinnitatud trükiaasta. 500 EUR on näitlik filter, mitte ostupiir; transport ja tasud pole arvestatud."}
LABELS={"early_prints":"Enne 1600","seventeenth_century":"1600–1700","early_year_candidates":"Võimalikud varased trükid – aasta kontrollimata","target_year_unknown":"Sihtteosed – trükiaasta teadmata","supporting_collection":"Hilisemad sihtteosed","documents":"Kiriklikud dokumendid","availability_review":"Saadavus kontrollimata","historical_only":"Müüdud – ainult ajalugu","other_year_unknown":"Muud dateerimata leiud","other":"Muud dateeritud leiud"}
def safe(s):return str(s if s is not None else "—").replace("|","/").replace("\n"," ")
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--as-of",default=datetime.date.today().isoformat());a=p.parse_args()
    if a.self_test:
        today=datetime.date(2026,12,13)
        r={"title":"Test","url":"https://example.com/a","year":1550,"status":"listed_subject_to_prior_sale","price":"300","currency":"EUR","price_type":"asking","last_observed":"2026-12-13"}
        x={"offer":r,"matches":[]}
        assert classify(x,today)["group"]=="early_prints"
        assert classify(x,today)["affordable_asking_example"]
        assert not classify(dict(x,offer=dict(r,status="sold")),today)["affordable_asking_example"]
        assert not classify(dict(x,offer=dict(r,last_observed="2026-11-01")),today)["affordable_asking_example"]
        assert classify(dict(x,offer=dict(r,year=None),year_candidate=1490),today)["group"]=="early_year_candidates"
        assert classify(dict(x,offer=dict(r,year=None),year_candidate=1490),today)["year"] is None
        print("Priority report self-test passed");return
    d=ROOT/"data";data=json.loads((d/"offer_analysis.json").read_text(encoding="utf-8"))
    out=analyze(data,datetime.date.fromisoformat(a.as_of))
    (d/"priority_report.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Vanaraamatute prioriteetsed leiud","",out["warning"],"",f"Seis: {out['as_of']}; vaatlusi: {out['observations']}; määratud aasta: {out['known_year']}; kontrollimata aasta kandidaate: {out['candidate_year']}.","","| Rühm | Kirjeid |","|---|---:|"]
    for k,label in LABELS.items():md.append(f"| {label} | {out['groups'].get(k,0)} |")
    for k,label in LABELS.items():
        rows=[x for x in out["items"] if x["group"]==k]
        if not rows:continue
        md+=["",f"## {label}","","| Teos | Aasta / kandidaat | Hind ja liik | Staatus | Viimane vaatlus | Siht |","|---|---|---|---|---|---|"]
        for x in sorted(rows,key=lambda x:(x["target_priority"] or 99,x["year"] or x["year_candidate"] or 9999,x["title"])):
            yr=x["year"] or (str(x["year_candidate"])+"?" if x["year_candidate"] else "—")
            price=f"{x['price']} {x['currency']} ({x['price_type']})" if x["price"] else "—"
            md.append(f"| [{safe(x['title'])}]({x['url']}) | {yr} | {price} | {x['status']} | {safe(x['last_observed'])} ({x['freshness']}) | {safe('; '.join(x['targets']))} |")
    (d/"PRIORITY.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
