#!/usr/bin/env python3
"""Collection targets and illustrative historical basket; no market forecast or bid limits."""
import argparse,csv,json
from decimal import Decimal
from pathlib import Path
ROOT=Path("book_auction_history/data")
def money(x):return str(Decimal(x).quantize(Decimal("0.01")))
def build(rows,config,recurrence,bibliography):
    by_lot={}
    for r in rows:by_lot.setdefault(r["lot"],[]).append(r)
    works={g["key"]:g for g in recurrence["groups"]}
    result=[];basket=[];seen=set()
    for t in config["targets"]:
        obs={}
        for k in t["work_keys"]:
            for r in works[k]["observations"]:obs[(r["lot"],r["day"])]=r
        for r in by_lot.get(t["reference_lot"],[]):obs[(r["lot"],r["day"])]=r
        examples=[r for r in by_lot.get(t["reference_lot"],[]) if r["status"]=="sold" and r["archive_price_eur"]]
        example=sorted(examples,key=lambda r:r["day"],reverse=True)[0] if examples else None
        status="pattern_and_reference" if t["work_keys"] and t["reference_lot"] else "pattern" if t["work_keys"] else "reference_only" if t["reference_lot"] else "manual_search_needed"
        result.append(dict(t,matching_status=status,observed_records=len(obs),historical_example=example))
        if t["basket"]:
            if not example:raise ValueError("Missing sold basket reference: "+t["id"])
            key=(example["lot"],example["day"])
            if key in seen:raise ValueError("Duplicate basket observation")
            seen.add(key);basket.append(example)
    total=sum((Decimal(r["archive_price_eur"]) for r in basket),Decimal(0))
    scenarios=[]
    for pct in config["additional_cost_scenarios_pct"]:
        gross=total*(1+Decimal(pct)/100)
        scenarios.append({"additional_cost_pct":pct,"basket_total_eur":money(gross),"budget_examples":[{"annual_budget_eur":b,"remaining_eur":money(Decimal(b)-gross)} for b in config["annual_budget_examples_eur"]]})
    return {"input_rows":len(rows),"targets":result,"trappist_targets":bibliography.get("trappist_targets",[]),"basket":{"reference_count":len(basket),"archive_sum_eur":money(total),"scenarios":scenarios},"warning":"Historical basket, not currently purchasable inventory. Archive prices may already include buyer fees. Extra cost scenarios are arbitrary buffers for shipping and other costs, not a fee estimate. No bid ceiling or availability inferred. Priority is editorial; collection ownership is unknown. A zero count is not evidence of rarity."}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--config",type=Path,default=Path(__file__).with_name("collection_targets.json"))
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        r={"lot":"1","day":"2025-01-01","status":"sold","archive_price_eur":"100"}
        t={"id":"x","reference_lot":"1","work_keys":[],"basket":True}
        c={"targets":[t],"additional_cost_scenarios_pct":[20],"annual_budget_examples_eur":[300]}
        out=build([r],c,{"groups":[]},{})
        assert out["basket"]["archive_sum_eur"]=="100.00"
        assert out["basket"]["scenarios"][0]["budget_examples"][0]["remaining_eur"]=="180.00"
        assert out["targets"][0]["matching_status"]=="reference_only"
        print("Collection plan self-test passed");return
    with (a.root/"lots.csv").open(encoding="utf-8",newline="") as f:rows=list(csv.DictReader(f))
    c=json.loads(a.config.read_text(encoding="utf-8"))
    rec=json.loads((a.root/"work_recurrence.json").read_text(encoding="utf-8"))
    bib=json.loads((a.root/"bibliographic_matches.json").read_text(encoding="utf-8"))
    out=build(rows,c,rec,bib)
    (a.root/"collection_plan.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Kloostriraamatukogu komplekteerimise plaan","",out["warning"],"","| Prioriteet | Ordu | Funktsioon | Sihtteos | Vaatlusi | Võrdluste seis | Näidishind € |","|---:|---|---|---|---:|---|---:|"]
    for t in sorted(out["targets"],key=lambda t:(t["priority"],t["order"],t["title"])):
        ex=t["historical_example"]
        title=f"[{t['title']}]({ex['catawiki_url']})" if ex else t["title"]
        md.append(f"| {t['priority']} | {t['order']} | {t['function']} | {title} | {t['observed_records']} | {t['matching_status']} | {ex['archive_price_eur'] if ex else '—'} |")
    md+=["","## Trappistide sihtteosed","","| Prioriteet | Teos | Vaatlusi |","|---:|---|---:|"]
    for r in out["trappist_targets"]:
        t=r["target"]
        md.append(f"| {t['priority']} | {t['title']} | {r['observed_count']} |")
    md+=["","## Ajalooline näidiskorv","",f"{out['basket']['reference_count']} ajaloolist müüki; arhiivihindade summa {out['basket']['archive_sum_eur']} EUR.","","| Lisakulude puhver | Kogusumma € | Aastaeelarve € | Jääk € |","|---:|---:|---:|---:|"]
    for s in out["basket"]["scenarios"]:
        for b in s["budget_examples"]:
            md.append(f"| {s['additional_cost_pct']}% | {s['basket_total_eur']} | {b['annual_budget_eur']} | {b['remaining_eur']} |")
    (a.root/"COLLECTION_PLAN.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
