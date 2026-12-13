#!/usr/bin/env python3
"""Reference edition candidates, matched by explicit work rule and documented year."""
import argparse,csv,json
from collections import Counter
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
        print("Edition target self-test passed");return
    def load(p):return json.loads(p.read_text(encoding="utf-8"))
    d=ROOT/"data";registry=load(HIST/"order_edition_targets.json");entries=registry["entries"]
    rules={r["id"]:r for r in load(ROOT/"offer_rules.json")}
    offers=[x["offer"] for x in load(d/"offer_analysis.json")["items"]]
    with (HIST/"data/lots.csv").open(encoding="utf-8",newline="") as f:history=list(csv.DictReader(f))
    out=compare(entries,rules,offers,history)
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
    if out["source_attributions"]:md+=["","## Allika omistamine","",*out["source_attributions"]]
    (d/"EDITION_TARGETS.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
