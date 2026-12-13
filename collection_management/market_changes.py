#!/usr/bin/env python3
"""Unified market event ledger, source identities and safe change detection."""
import argparse,datetime,hashlib,json,re,unicodedata
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parents[1]
def load(path,default):
    p=ROOT/path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
def norm(s):return " ".join(unicodedata.normalize("NFKC",str(s or "")).casefold().split())
def money(v):
    try:
        x=Decimal(str(v))
        return format(x.normalize(),"f") if x.is_finite() and x>0 else None
    except (InvalidOperation,TypeError,ValueError):return None
def urlkey(s):
    u=urlparse(s)
    host=u.netloc.lower()
    # Only known listing routes have non-identity tracking queries.
    if host in ("www.forumrarebooks.com","www.livre-rare-book.com","www.karamitsos.com"):
        q=""
    else:q=u.query
    path=u.path.rstrip("/")
    if host=="www.karamitsos.com":path=re.sub(r"^/el/","/",path)
    return u._replace(netloc=host,path=path,query=q,fragment="").geturl()
def snapshot(books,notes):
    out={}
    for domain,rows in (("book",books),("banknote",notes)):
        for r in rows:
            key=domain+":"+urlkey(r["url"])
            if domain=="book":
                item={"domain":domain,"url":r["url"],"title":r.get("title"),"price":money(r.get("price")),"currency":r.get("currency"),"price_type":r.get("price_type"),"status":r.get("status"),"evidence":r.get("evidence"),"observed":r.get("last_observed"),"seller":r.get("seller"),"seller_ref":r.get("seller_ref"),"source":r.get("source")}
            else:
                item={"domain":domain,"url":r["url"],"title":f"Karamitsos {r.get('sale_id') or '?'} / {r.get('lot_id') or '?'}","price":money(r.get("catalogue_price")) if r.get("catalogue_evidence")=="positive_realized_price_candidate" else None,"currency":r.get("catalogue_price_currency"),"price_type":"historical_catalogue_price_candidate","status":r.get("catalogue_evidence") or r.get("status"),"evidence":"catalogue_candidate","observed":r.get("last_catalogue_observed") or r.get("first_seen"),"seller":None,"seller_ref":None,"source":"karamitsos"}
            if key not in out or (item["observed"] or "")>(out[key]["observed"] or ""):out[key]=item
    return out
def duplicates(books):
    groups=defaultdict(list)
    for r in books:
        if r.get("seller") and r.get("seller_ref"):
            groups[(norm(r["seller"]),norm(r["seller_ref"]))].append(r["url"])
    return [{"seller":k[0],"stock_reference":k[1],"urls":sorted(set(v))} for k,v in sorted(groups.items()) if len(set(map(urlkey,v)))>1]
def diff(old,new):
    events=[]
    for k,n in sorted(new.items()):
        o=old.get(k);kind=None
        if not o:
            kind="new_book_observation" if n["domain"]=="book" else "new_historical_banknote_candidate"
        else:
            # Failed requests do not update a successful observation. Never infer sale from absence.
            if (n["observed"] or "")<=(o["observed"] or ""):continue
            if n["domain"]=="book" and n["status"]=="availability_unknown" and n["evidence"]=="direct_http_removed_notice" and o["status"]!="availability_unknown":
                kind="explicit_removed_notice_not_sale"
            elif n["domain"]=="book" and n["status"]=="sold" and o["status"]!="sold" and n["price_type"]=="final_bid":
                kind="reported_sale"
            elif n["status"]!=o["status"]:kind="status_changed"
            elif n["price"] and o["price"] and n["price"]!=o["price"] and n["currency"]==o["currency"] and n["price_type"]==o["price_type"]:
                kind="price_changed" if n["domain"]=="book" else "historical_price_revision"
            elif n["price"]!=o["price"] or n["currency"]!=o["currency"] or n["price_type"]!=o["price_type"]:kind="price_evidence_changed"
        if not kind:continue
        row={"kind":kind,"key":k,"at":n["observed"],"before":o,"after":n}
        row["id"]=hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]
        events.append(row)
    return events
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        b={"url":"https://www.forumrarebooks.com/item/test.html?c=abc","title":"Test","price":"100.00","currency":"EUR","price_type":"asking","status":"listed_subject_to_prior_sale","evidence":"direct_http_listing","last_observed":"2026-01-01","seller":"Dealer","seller_ref":"1"}
        old=snapshot([b],[])
        assert not diff(old,snapshot([dict(b,price="100",last_observed="2026-01-02")],[]))
        assert not diff(old,{})
        assert diff(old,snapshot([dict(b,price="90",last_observed="2026-01-02")],[]))[0]["kind"]=="price_changed"
        assert diff(old,snapshot([dict(b,status="availability_unknown",evidence="direct_http_removed_notice",last_observed="2026-01-02")],[]))[0]["kind"]=="explicit_removed_notice_not_sale"
        assert len(duplicates([b,dict(b,url="https://example.org/a")]))==1
        assert not duplicates([b,dict(b,url="https://example.org/a",seller_ref="2")])
        print("Unified market changes self-test passed");return
    books=list(load("book_market_radar/data/state.json",{}).values())
    notes=list(load("banknote_market_radar/data/collector_candidates.json",{}).values())
    d=ROOT/"collection_management/data";d.mkdir(parents=True,exist_ok=True)
    state=snapshot(books,notes);p=d/"market_snapshot.json";baseline=not p.exists()
    old=json.loads(p.read_text(encoding="utf-8")) if not baseline else {}
    new_events=diff(old,state) if not baseline else []
    # Keep prior entries if absent; absence does not demonstrate removal.
    combined=dict(old)
    for k,n in state.items():
        if k not in combined or (n["observed"] or "") >= (combined[k]["observed"] or ""):
            combined[k]=n
    ep=d/"market_events.json";events=json.loads(ep.read_text(encoding="utf-8")) if ep.exists() else []
    ids={x["id"] for x in events};events.extend(x for x in new_events if x["id"] not in ids)
    dup=duplicates(books);result={"generated_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"baseline_created":baseline,"baseline_exists":True,"baseline_created_this_run":baseline,"book_observations":len(books),"banknote_historical_candidates":len(notes),"new_events":new_events,"event_counts":dict(Counter(x["kind"] for x in new_events)),"total_events":len(events),"possible_book_duplicates":dup,"warning":"Baseline is not a new offer notification. Historical banknote candidates are not active offers. Source absence or failed requests never imply sale or removal. No price comparison across currencies or price types."}
    for path,obj in [(p,combined),(ep,events),(d/"market_alerts.json",result)]:
        path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Ühine turumuutuste raport","",result["warning"],"",f"Algtase olemas: jah; loodi selle käivitusega: {'jah' if baseline else 'ei'}.", "", f"Raamatuid: {len(books)}; paberraha ajalookandidaate: {len(notes)}; uusi sündmusi: {len(new_events)}; võimalikke sama laokoodiga rühmi: {len(dup)}.","","| Sündmus | Objekt | Enne | Pärast |","|---|---|---|---|"]
    for e in new_events:
        b=e["before"] or {};n=e["after"];title=(n["title"] or n["url"]).replace("|","/").replace("\n"," ")
        md.append(f"| {e['kind']} | [{title}]({n['url']}) | {b.get('price') or '—'} {b.get('currency') or ''} / {b.get('status') or '—'} | {n.get('price') or '—'} {n.get('currency') or ''} / {n.get('status') or '—'} |")
    md+=["","## Võimalikud sama eksemplari kirjed",""]
    for g in dup:md.append(f"- {g['seller']} / {g['stock_reference']}: "+", ".join(f"[kirje]({u})" for u in g["urls"]))
    (d/"ALERTS.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
