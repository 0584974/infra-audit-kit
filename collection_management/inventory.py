#!/usr/bin/env python3
"""Local inventory and annual purchase accounting. No private holdings in this repository."""
import argparse,datetime,json
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
from pathlib import Path
COST_FIELDS=("item_price","buyer_fee","tax","shipping","other_cost")
def amount(v):
    if v is None:return None
    try:d=Decimal(str(v))
    except (InvalidOperation,TypeError,ValueError):raise ValueError("Invalid money amount")
    if not d.is_finite() or d<0:raise ValueError("Money must be finite and nonnegative")
    return d
def money(v):return str(v.quantize(Decimal("0.01")))
def analyze(data,year):
    ids=set();counts=Counter();costs=defaultdict(Decimal);unknown=Counter();details=[]
    for r in data["items"]:
        ident=r["inventory_id"]
        if not ident or ident in ids:raise ValueError("Duplicate or empty inventory ID")
        ids.add(ident)
        if r["category"] not in ("book","banknote","ecclesiastical_document","other"):raise ValueError("Invalid category")
        if r["status"] not in ("owned","ordered","sold","gifted","wishlist"):raise ValueError("Invalid ownership status")
        counts[r["status"]]+=1
        acquisition=r.get("acquisition")
        if not acquisition:continue
        if r["status"]=="wishlist":raise ValueError("Wishlist must not have acquisition cost")
        when=datetime.date.fromisoformat(acquisition["date"])
        if not acquisition.get("currency"):raise ValueError("Missing currency")
        fields=[amount(acquisition.get(k)) for k in COST_FIELDS]
        known=sum((v for v in fields if v is not None),Decimal(0))
        complete=all(v is not None for v in fields)
        if when.year==year:
            costs[(r["category"],acquisition["currency"])]+=known
            if not complete:unknown[(r["category"],acquisition["currency"])]+=1
        details.append({"inventory_id":ident,"category":r["category"],"status":r["status"],"year":when.year,"currency":acquisition["currency"],"known_cost":money(known),"total_cost":money(known) if complete else None})
    budget=[]
    for p in data.get("budgets",[]):
        if p["year"]!=year:continue
        key=(p["category"],p["currency"])
        if any((x["category"],x["currency"])==key for x in budget):raise ValueError("Duplicate budget")
        planned=amount(p["allocation"]);carry=amount(p.get("carry_in"))
        if planned is None or carry is None:raise ValueError("Allocation and carry-in must be explicit, including zero")
        spent=costs[key];remaining=planned+carry-spent
        budget.append({"category":key[0],"currency":key[1],"allocation":money(planned),"carry_in":money(carry),"known_spend":money(spent),"costs_incomplete":unknown[key],"remaining_upper_bound":money(remaining),"remaining_confirmed":money(remaining) if not unknown[key] else None})
    return {"year":year,"items":len(ids),"statuses":dict(counts),"costs":[{"category":k[0],"currency":k[1],"known_cost":money(v),"incomplete_acquisitions":unknown[k]} for k,v in sorted(costs.items())],"budgets":budget,"details":details,"warning":"No currency conversion or market valuation. Unknown costs are not zero. Budget balances are upper bounds where costs are missing. Actual acquisitions only, no automatic purchase authorization."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--input",type=Path);p.add_argument("--output",type=Path);p.add_argument("--year",type=int,default=datetime.date.today().year);a=p.parse_args()
    if a.self_test:
        r={"inventory_id":"TEST","category":"book","status":"owned","acquisition":{"date":"2026-01-02","currency":"EUR","item_price":"100","buyer_fee":"10","tax":"0","shipping":"15","other_cost":None}}
        cfg={"items":[r],"budgets":[{"year":2026,"category":"book","currency":"EUR","allocation":"600","carry_in":"50"}]}
        x=analyze(cfg,2026);assert x["budgets"][0]["remaining_upper_bound"]=="525.00" and x["budgets"][0]["remaining_confirmed"] is None
        r["acquisition"]["other_cost"]="0";assert analyze(cfg,2026)["budgets"][0]["remaining_confirmed"]=="525.00"
        assert analyze({"items":[]},2026)["items"]==0
        print("Inventory self-test passed");return
    if not a.input or not a.output:p.error("--input and --output are required; keep real inventory files outside the shared repository")
    data=json.loads(a.input.read_text(encoding="utf-8"));out=analyze(data,a.year)
    a.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
