#!/usr/bin/env python3
"""Join manually sourced bibliographic candidates to archive lots without asserting identity."""
import argparse,csv,json
from pathlib import Path
ROOT=Path("book_auction_history/data")
def build(rows,registry):
    editions={e["id"]:e for e in registry["editions"]}
    assert len(editions)==len(registry["editions"])
    lots={}
    for r in rows:lots.setdefault(r["lot"],[]).append(r)
    joined=[]
    for link in registry["lot_links"]:
        e=editions[link["edition_id"]]
        if link["status"]!="candidate":raise ValueError("Only candidate links supported; authentication needs independent review")
        if not e["sources"]:raise ValueError("Missing bibliographic evidence")
        for r in lots.get(link["lot"],[]):
            joined.append({"lot":r["lot"],"day":r["day"],"archive_title":r["title"],"archive_printed_raw":r["printed_raw"],"archive_price_eur":r["archive_price_eur"],"lot_url":r["catawiki_url"],"candidate_status":link["status"],"basis":link["basis"],"reference_edition":e})
    return joined
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--registry",type=Path,default=Path(__file__).with_name("bibliography.json"))
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        reg={"editions":[{"id":"e","sources":["https://example.org"]}],"lot_links":[{"lot":"1","edition_id":"e","status":"candidate","basis":"year only"}]}
        assert build([],reg)==[]
        r={"lot":"1","day":"2025-01-01","title":"Test","printed_raw":"1495","archive_price_eur":"100","catawiki_url":"https://example.org"}
        assert build([r],reg)[0]["candidate_status"]=="candidate"
        print("Bibliographic join self-test passed");return
    registry=json.loads(a.registry.read_text(encoding="utf-8"))
    with (a.root/"lots.csv").open(encoding="utf-8",newline="") as f:rows=list(csv.DictReader(f))
    joined=build(rows,registry)
    payload={"input_rows":len(rows),"reference_editions":len(registry["editions"]),"candidate_lot_links":len(joined),"confirmed_lot_links":0,"matches":joined,"external_observations":registry["external_observations"],"warning":registry["note"]}
    (a.root/"bibliographic_matches.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Bibliograafilised väljaandekandidaadid","",registry["note"],"",f"Viiteväljaandeid: {len(registry['editions'])}; seotud oksjonikirjeid: {len(joined)}; kinnitatud identifikatsioone: 0.","","| Oksjon | Arhiivihind € | Viiteväljaanne | Kataloogiviited | Staatus |","|---|---:|---|---|---|"]
    for r in joined:
        e=r["reference_edition"]
        refs="; ".join(c["scheme"]+" "+c["id"] for c in e["catalogue_refs"])
        md.append(f"| [{r['lot']}]({r['lot_url']}) | {r['archive_price_eur']} | {e['author']} — {e['title']}, {e['place']} {','.join(map(str,e['years']))} | {refs} | kandidaat |")
    for e in registry["editions"]:
        md+=["",f"## {e['id']}",e["notes"],""]+[f"- {s}" for s in e["sources"]]
    md+=["","## Teiste oksjonimajade vaatlused","","Hinnad eraldi Catawiki andmetest; kuupäevata vaatlusi ei loeta viie aasta müügistatistikasse.",""]
    for x in registry["external_observations"]:
        price=str(x["hammer_eur"])+" EUR" if x["hammer_eur"] is not None else "hind kinnitamata"
        md.append(f"- [{x['platform']} / {x['lot']}]({x['source']}): {price}. {x['notes']}")
    (a.root/"BIBLIOGRAPHIC_MATCHES.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
