#!/usr/bin/env python3
"""Separate city-linked note observations from national issues and date-window counts."""
import argparse,json,re,datetime
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).parent
def date_bounds(s):
    if not s:return None
    m=re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:/(\d{2}))?",s)
    if not m:return None
    try:
        y,mo,d,end=m.groups();a=datetime.date(int(y),int(mo),int(d));b=datetime.date(int(y),int(mo),int(end or d))
        return (a,b) if b>=a else None
    except ValueError:return None
def window(r,start,end):
    b=date_bounds(r.get("sale_period"))
    if not b:return "date_unknown"
    if b[0]>=start and b[1]<=end:return "within"
    if b[1]<start or b[0]>end:return "outside"
    return "boundary_uncertain"
def analyze(rows,config,as_of):
    try:start=as_of.replace(year=as_of.year-5)
    except ValueError:start=as_of.replace(year=as_of.year-5,day=28)
    cities={c["key"]:c for c in config["cities"]}
    filtered=[r for r in rows if r["territory"] in cities and r["object_type"] in config["object_types"]]
    groups=[]
    for city,c in cities.items():
        hits=[r for r in filtered if r["territory"]==city]
        types=[]
        for typ in config["object_types"]:
            rs=[r for r in hits if r["object_type"]==typ]
            if not rs:continue
            variants=defaultdict(list)
            for r in rs:
                # A candidate signature is not proof of distinct stamp type or physical copy.
                key=tuple(r.get(k) for k in ("pick","hellas","grabowski","issue_date","year","reissue_year","denomination","currency","stamp_variant"))
                variants[key].append(r)
            types.append({"type":typ,"observed":len(rs),"statuses":dict(Counter(r["status"] for r in rs)),"variant_candidates":[{"pick":k[0],"hellas":k[1],"grabowski":k[2],"issue_date":k[3],"year":k[4],"reissue_year":k[5],"denomination":k[6],"currency":k[7],"stamp_variant":k[8],"observed":len(v),"lot_refs":[r["sale_id"]+"/"+r["lot_id"] for r in v]} for k,v in variants.items()]})
        groups.append({"city":city,"label":c["label"],"observed":len(hits),"sold":sum(r["status"]=="sold" for r in hits),"window_counts":dict(Counter(window(r,start,as_of) for r in hits)),"types":types,"observations":hits})
    return {"as_of":as_of.isoformat(),"window_start":start.isoformat(),"input_rows":len(rows),"city_targets":len(cities),"observed_cities":sum(g["observed"]>0 for g in groups),"city_observations":len(filtered),"window_counts":dict(Counter(window(r,start,as_of) for r in filtered)),"groups":groups,"warning":"City links and sale outcomes are sourced observations, not an exhaustive catalogue. Zero means no entry, not absence from market. Unknown sale dates excluded from five-year counts. Variant signatures are provisional, not authenticated varieties or unique physical copies. No pooled price medians across grades or different issues."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--as-of",default=datetime.date.today().isoformat());a=p.parse_args()
    if a.self_test:
        end=datetime.date(2026,12,13);start=datetime.date(2021,12,13)
        assert window({"sale_period":"2026-05-16/17"},start,end)=="within"
        assert window({"sale_period":"2013-04-06"},start,end)=="outside"
        assert window({"sale_period":None},start,end)=="date_unknown"
        assert window({"sale_period":"2021-12-12/14"},start,end)=="boundary_uncertain"
        assert date_bounds("2026-02-31") is None
        print("City analysis self-test passed");return
    rows=json.loads((ROOT/"historical_sales.json").read_text())
    cfg=json.loads((ROOT/"city_targets.json").read_text())
    out=analyze(rows,cfg,datetime.date.fromisoformat(a.as_of));d=ROOT/"data";d.mkdir(exist_ok=True)
    (d/"city_summary.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
    md=["# Kreeka linnade paberrahad","",out["warning"],"",f"Sihtlinnu: {out['city_targets']}; linnu vaatlustega: {out['observed_cities']}; linnavaatlusi: {out['city_observations']}.",f"Viie aasta aken: {out['window_start']} — {out['as_of']}.","","| Linn | Vaatlusi | Müüdud | Viie aasta sees | Vanemad | Kuupäev teadmata |","|---|---:|---:|---:|---:|---:|"]
    for g in sorted(out["groups"],key=lambda x:(-x["observed"],x["label"])):
        w=g["window_counts"];md.append(f"| {g['label']} | {g['observed']} | {g['sold']} | {w.get('within',0)} | {w.get('outside',0)} | {w.get('date_unknown',0)+w.get('boundary_uncertain',0)} |")
    for g in out["groups"]:
        if not g["observations"]:continue
        md+=["",f"## {g['label']}","","| Tüüp | Emissioon | Pick / Hellas / Grabowski | Seisukord | Tulemus | Müügiperiood |","|---|---|---|---|---|---|"]
        for r in g["observations"]:
            grade=" ".join(str(r[k]) for k in ("grading_company","grade","quality") if r.get(k)) or "—"
            price=f"{r['price']} {r['price_currency']}" if r["status"]=="sold" else "müümata"
            md.append(f"| {r['object_type']} | {r.get('issue_date') or r['year']}, {r['denomination']} {r['currency']} | {r.get('pick') or '—'} / {r.get('hellas') or '—'} / {r.get('grabowski') or '—'} | {grade} | [{price}]({r['url']}) | {r.get('sale_period') or '—'} |")
    (d/"CITY_HISTORY.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
