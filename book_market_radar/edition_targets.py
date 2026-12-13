#!/usr/bin/env python3
"""Reference edition candidates, matched by explicit work rule and documented year."""
import argparse,csv,json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from offer_analysis import match,year
ROOT=Path(__file__).parent
HIST=ROOT.parent/"book_auction_history"
def compare(entries,rules,offers,history):
    results=[];ids=set()
    for e in entries:
        if e["id"] in ids:raise ValueError("Duplicate reference ID")
        ids.add(e["id"])
        rule=rules[e["work"]]
        def hits(rows):
            return [r for r in rows if r.get("object_type")!="ecclesiastical_document" and year(r) in e["years"] and match(rule,r)]
        current=hits(offers)
        past=hits([r for r in history if r.get("status")=="sold"])
        results.append(dict(e,offer_candidates=[{"title":r["title"],"year":year(r),"url":r["url"],"status":r["status"],"price":r.get("price"),"currency":r.get("currency"),"price_type":r.get("price_type"),"last_observed":r.get("last_observed")} for r in current if r["status"]!="sold"],history_candidates=[{"title":r["title"],"year":year(r),"lot":r["lot"],"date":r["day"],"price":r["archive_price_eur"],"url":r["catawiki_url"]} for r in past]))
    return {"reference_targets":len(results),"work_groups":len({e["work"] for e in entries}),"orders":dict(Counter(e["order"] for e in entries)),"targets_with_offer_candidate":sum(bool(r["offer_candidates"]) for r in results),"targets_with_sale_candidate":sum(bool(r["history_candidates"]) for r in results),"entries":results,"warning":"Pealkiri ja trükiaasta annavad üksnes kandidaadi, mitte kinnitatud väljaande. Sama aasta kirjed võivad tähistada erinevaid trükke või eksemplare. Puuduvad leiud ei tõenda haruldust. Ei võrrelda kontrollimata eksemplare hinnanguna."}
def attach_external(out,observations):
    entries={e["id"]:e for e in out["entries"]}
    seen=set()
    for e in entries.values():e["external_observations"]=[]
    for row in observations:
        key=(row["house"],row["sale"],row["lot"])
        if key in seen:raise ValueError("Duplicate external observation: "+str(key))
        seen.add(key)
        e=entries[row["edition_id"]]
        if row["year"] not in e["years"]:raise ValueError("External observation year mismatch")
        if row["status"]=="sold" and row["price_basis"]=="asking":raise ValueError("Asking price is not a sold price")
        try:price=Decimal(row["price"])
        except (InvalidOperation,TypeError):raise ValueError("Invalid external price")
        if not price.is_finite() or price<=0:raise ValueError("Invalid external price")
        e["external_observations"].append(row)
    sold=[r for r in observations if r["status"]=="sold"]
    out["external_observations"]=len(observations)
    out["external_sold_observations"]=len(sold)
    out["external_targets_with_sales"]=sum(any(r["status"]=="sold" for r in e["external_observations"]) for e in entries.values())
    out["external_targets_with_imprint_reported_sales"]=sum(any(r["status"]=="sold" and r["match_level"]=="imprint_and_year_reported" for r in e["external_observations"]) for e in entries.values())
    out["external_note"]="Separate manually checked external observations; original currencies, fee bases and lot scope retained. No pooling into Catawiki totals or price estimates."
    return out
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        e={"id":"test","order":"OP","work":"m","years":[1494]}
        rules={"m":{"pattern":"missal.*dominici"}}
        r={"title":"Missale Sancti Dominici","year":1494,"url":"https://example.com/a","status":"listed_subject_to_prior_sale"}
        assert compare([e],rules,[r],[])["targets_with_offer_candidate"]==1
        assert compare([e],rules,[dict(r,year=None,year_candidate=1494)],[])["targets_with_offer_candidate"]==0
        assert compare([e],rules,[dict(r,status="sold")],[])["targets_with_offer_candidate"]==0
        assert compare([e],rules,[dict(r,title="Missale Romanum")],[])["targets_with_offer_candidate"]==0
        out=compare([e],rules,[],[])
        ext={"house":"test","sale":"1","lot":"2","edition_id":"test","year":1494,"price":"200","status":"sold","price_basis":"hammer_excludes_fees","match_level":"imprint_and_year_reported"}
        assert attach_external(out,[ext])["external_sold_observations"]==1
        assert attach_external(out,[dict(ext,status="not_available_sale_unconfirmed",price_basis="asking")])["external_sold_observations"]==0
        print("Edition target self-test passed");return
    def load(p):return json.loads(p.read_text(encoding="utf-8"))
    d=ROOT/"data";registry=load(HIST/"order_edition_targets.json");entries=registry["entries"]
    rules={r["id"]:r for r in load(ROOT/"offer_rules.json")}
    offers=[x["offer"] for x in load(d/"offer_analysis.json")["items"]]
    with (HIST/"data/lots.csv").open(encoding="utf-8",newline="") as f:history=list(csv.DictReader(f))
    out=compare(entries,rules,offers,history)
    attach_external(out,load(HIST/"order_edition_sales.json")["observations"])
    out["source_attributions"]=registry.get("source_attributions",[])
    (d/"edition_targets.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Ordude ajalooliste väljaannete otsingusihid","",out["warning"],"",f"Sihte: {out['reference_targets']}; teoserühmi: {out['work_groups']}; aktiivse pakkumise kandidaadiga: {out['targets_with_offer_candidate']}; ajaloolise müügi kandidaadiga: {out['targets_with_sale_candidate']}.","","| Ordu | Väljaanne | Aasta(d) | Trükikoht | Pakkumised | Ajaloolised |","|---|---|---|---|---:|---:|"]
    for e in out["entries"]:
        md.append(f"| {e['order']} | [{e['title']}]({e['source_urls'][0]}) | {', '.join(map(str,e['years']))} | {e['place'] or '—'} | {len(e['offer_candidates'])} | {len(e['history_candidates'])} |")
    for e in out["entries"]:
        if not(e["offer_candidates"] or e["history_candidates"]):continue
        md+=["",f"## {e['id']}"]
        for r in e["offer_candidates"]:md.append(f"- [{r['title']}]({r['url']}) — {r['price']} {r['currency']}, {r['status']}; {r['price_type']}.")
        for r in e["history_candidates"]:md.append(f"- [{r['title']}]({r['url']}) — {r['price']} EUR, {r['date']}; arhiivihind, tasude alus teadmata.")
    md+=["","## Välised ajaloolised müügivaatlused","",out["external_note"],"",f"Kirjeid: {out['external_observations']}; müügitulemusi: {out['external_sold_observations']}; müügivaatlusega sihte: {out['external_targets_with_sales']}.","","| Teos | Oksjon / lot | Kuupäev | Hind | Hinnaliik | Staatus ja ulatus |","|---|---|---|---|---|---|"]
    for e in out["entries"]:
        for r in e["external_observations"]:
            md.append(f"| {e['title']} | [{r['house']} {r['sale']}/{r['lot']}]({r['url']}) | {r['date'] or '—'} | {r['price']} {r['currency']} | {r['price_basis']} | {r['status']}; {r['scope']}; {r['match_level']} |")
    if out["source_attributions"]:md+=["","## Allika omistamine","",*out["source_attributions"]]
    (d/"EDITION_TARGETS.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
