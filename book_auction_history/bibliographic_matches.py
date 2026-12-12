#!/usr/bin/env python3
"""Join manually sourced bibliographic candidates to archive lots without asserting identity."""
import argparse,csv,json,re
from monastic_frequency import norm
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
def match_targets(rows,targets):
    out=[]
    for t in targets:
        matches=[]
        for r in rows:
            title=norm(r.get("title",""))
            author=norm(r.get("author",""))
            if not re.search(t["pattern"],title):continue
            if t.get("exclude") and re.search(t["exclude"],title):continue
            if t.get("author_pattern") and not re.search(t["author_pattern"],author):continue
            year=r.get("year","")
            matches.append({k:r.get(k) for k in ("lot","day","author","title","printed_raw","year","archive_price_eur","status","catawiki_url")} | {"reference_year_match":year.isdigit() and int(year) in t["years"]})
        out.append({"target":t,"observations":matches,"observed_count":len(matches)})
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--registry",type=Path,default=Path(__file__).with_name("bibliography.json"))
    p.add_argument("--targets",type=Path,default=Path(__file__).with_name("trappist_targets.json"))
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        reg={"editions":[{"id":"e","sources":["https://example.org"]}],"lot_links":[{"lot":"1","edition_id":"e","status":"candidate","basis":"year only"}]}
        assert build([],reg)==[]
        r={"lot":"1","day":"2025-01-01","title":"Test","printed_raw":"1495","archive_price_eur":"100","catawiki_url":"https://example.org"}
        assert build([r],reg)[0]["candidate_status"]=="candidate"
        t={"pattern":"saintete et des devoirs","exclude":"eclaircissemens","years":[1683]}
        arow=dict(r,title="De la sainteté et des devoirs",year="1683")
        assert match_targets([arow,dict(arow,title="Eclaircissemens sur la sainteté et des devoirs")],[t])[0]["observed_count"]==1
        print("Bibliographic join self-test passed");return
    registry=json.loads(a.registry.read_text(encoding="utf-8"))
    with (a.root/"lots.csv").open(encoding="utf-8",newline="") as f:rows=list(csv.DictReader(f))
    joined=build(rows,registry)
    target_registry=json.loads(a.targets.read_text(encoding="utf-8"))
    targets=match_targets(rows,target_registry["targets"])
    payload={"input_rows":len(rows),"reference_editions":len(registry["editions"]),"candidate_lot_links":len(joined),"confirmed_lot_links":0,"matches":joined,"external_observations":registry["external_observations"],"market_offers":registry.get("market_offers",[]),"trappist_targets":targets,"warning":registry["note"]}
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
    md+=["","## Trappistide sihtnimekiri","","Null leidu ei tähenda turult puudumist. Ajaloolised teosevaatlused, mitte kinnitatud väljaanded.","","| Prioriteet | Teos | Sihtaastad | Vaatlusi |","|---:|---|---|---:|"]
    for result in targets:
        t=result["target"]
        md.append(f"| {t['priority']} | {t['title']} | {', '.join(map(str,t['years']))} | {result['observed_count']} |")
        for r in result["observations"]:
            md.append(f"| | [{r['title']}]({r['catawiki_url']}) | {r['printed_raw']} | 1 |")
    md+=["","## Müügipakkumised (mitte tehingud)",""]
    for o in registry.get("market_offers",[]):
        md.append(f"- [{o['title']}]({o['source']}): {o['asking_eur']} EUR; {o['status']}. {o['notes']}")
    (a.root/"BIBLIOGRAPHIC_MATCHES.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
