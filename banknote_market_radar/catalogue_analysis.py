#!/usr/bin/env python3
"""Compare curated reference types with observed lots; never infer exact variants or ownership."""
import argparse,json
from collections import defaultdict,Counter
from pathlib import Path
ROOT=Path(__file__).parent
def matches(t,r):
    return bool(r.get("pick") and (r.get("pick_base") or r["pick"]).upper()==t["pick"].upper()
        and r["denomination"]==t["denomination"]
        and r["currency"]==t["currency"]
        and r["object_type"] in t["object_types"]
        and (t["territory"] is None or t["territory"]==r["territory"]))
def analyze(types,rows):
    ids=set();used=set();groups=defaultdict(list)
    for t in types:
        if t["id"] in ids:raise ValueError("Duplicate type: "+t["id"])
        ids.add(t["id"])
        obs=[]
        for i,r in enumerate(rows):
            if matches(t,r):obs.append(r);used.add(i)
        groups[t["group"]].append(dict(t,observations=obs,observed=len(obs),sold=sum(r["status"]=="sold" for r in obs),object_type_counts=dict(Counter(r["object_type"] for r in obs))))
    summary=[]
    for group,ts in groups.items():
        summary.append({"group":group,"types":len(ts),"types_observed":sum(t["observed"]>0 for t in ts),"types_with_sale":sum(t["sold"]>0 for t in ts),"details":ts})
    return {"types":len(types),"types_observed":sum(t["observed"]>0 for ts in groups.values() for t in ts),"types_with_sale":sum(t["sold"]>0 for ts in groups.values() for t in ts),"matched_observations":len(used),"unmatched_observations":[r for i,r in enumerate(rows) if i not in used],"groups":summary,"warning":"Reference types only. Matches require catalogue number, denomination, currency, locality and allowed object class. Type-level evidence is not an authenticated variety. Cancelled notes, specimens and issued notes are distinct. Zero observations does not prove rarity. No ownership or availability inferred. No pooled prices across variants."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        t={"id":"x","group":"crete","pick":"S153","denomination":25,"currency":"drachmai","territory":"Crete","object_types":["issued_note","cancelled_note"]}
        r={"pick":"S153","denomination":25,"currency":"drachmai","territory":"Crete","object_type":"cancelled_note","status":"sold"}
        assert matches(t,r)
        assert not matches(t,dict(r,pick=None))
        assert not matches(t,dict(r,territory="Greece"))
        assert not matches(t,dict(r,object_type="specimen"))
        assert matches(t,dict(r,pick="S153b",pick_base="S153"))
        assert not matches(t,dict(r,pick="S153b"))
        assert not matches(t,dict(r,pick="S153p",pick_base="S153",object_type="proof_pair"))
        assert analyze([t],[r,dict(r,pick=None)])["matched_observations"]==1
        print("Catalogue analysis self-test passed");return
    types=json.loads((ROOT/"type_catalogue.json").read_text())["types"]
    rows=json.loads((ROOT/"historical_sales.json").read_text())
    out=analyze(types,rows);d=ROOT/"data";d.mkdir(exist_ok=True)
    (d/"catalogue_summary.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
    md=["# Kreeka piirkondlike paberrahade tüübikataloog","",out["warning"],"",f"Tüüpe: {out['types']}; vaatlusega tüüpe: {out['types_observed']}; müügiga tüüpe: {out['types_with_sale']}.","","| Rühm | Tüüpe | Vaatlusega | Müügiga |","|---|---:|---:|---:|"]
    for g in out["groups"]:md.append(f"| {g['group']} | {g['types']} | {g['types_observed']} | {g['types_with_sale']} |")
    for g in out["groups"]:
        md+=["",f"## {g['group']}","","| Pick | Piirkond | Nimiväärtus | Periood | Vaatlusi | Müüdud |","|---|---|---|---|---:|---:|"]
        for t in g["details"]:
            md.append(f"| [{t['pick']}]({t['source_urls'][0]}) | {t['territory'] or 'kohalik tempel eraldi'} | {t['denomination']} {t['currency']} | {t['period']} | {t['observed']} | {t['sold']} |")
            for r in t["observations"]:
                grade=" ".join(str(r[k]) for k in ("grading_company","grade","quality") if r.get(k)) or "—"
                value=f"{r['price']} {r['price_currency']}" if r["status"]=="sold" else "müümata"
                md.append(f"| | {r['object_type']} | {grade} | {r.get('sale_period') or '—'} | [{value}]({r['url']}) | |")
    (d/"CATALOGUE.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
