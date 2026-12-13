#!/usr/bin/env python3
"""Title candidates, not appraisals; explicit evidence required for exact edition/copy."""
import argparse,csv,json,re,unicodedata
from collections import defaultdict
from decimal import Decimal,InvalidOperation
from pathlib import Path
ROOT=Path(__file__).parent
HIST=ROOT.parent/"book_auction_history"
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def norm(s):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",unicodedata.normalize("NFKD",str(s or "").replace("’"," ").replace("‘"," ")).encode("ascii","ignore").decode().lower()).split())
def money(v):
    try:
        d=Decimal(str(v))
        return d if d.is_finite() and d>0 else None
    except (InvalidOperation,ValueError):return None
def match(rule,row):
    title=norm(row.get("title"));combined=norm(str(row.get("author") or "")+" "+title)
    return bool(re.search(rule["pattern"],title) and not (rule.get("exclude") and re.search(rule["exclude"],title)) and (not rule.get("author_pattern") or re.search(rule["author_pattern"],combined)))
def year(row):
    y=str(row.get("year") or "")
    return int(y) if re.fullmatch(r"[12]\d{3}",y) else None
def printed_year(row):
    # Direct sales CSV has printed_raw, not year. Only exact four-digit years qualify.
    raw=str(row.get("printed_raw") or "").strip()
    return int(raw) if re.fullmatch(r"[12]\d{3}",raw) else None
def lotid(url):
    m=re.search(r"catawiki\.com/[^/]+/l/(\d+)(?:[-/?]|$)",url or "")
    return m.group(1) if m else None
def copy_candidates(rows):
    groups=defaultdict(list)
    for r in rows:
        # Even identical stock codes are only candidate copy identities across vendors.
        seller=norm(r.get("seller"));ref=str(r.get("seller_ref") or "").strip().casefold()
        if seller and ref:groups[(seller,ref)].append(r["url"])
    return [{"seller":k[0],"stock_ref":k[1],"urls":v,"identity":"possible_same_copy_verify"} for k,v in groups.items() if len(v)>1]
def analyze(offers,history,direct,rules,budget=6000):
    out=[]
    for r in offers:
        matches=[]
        if r.get("object_type")!="ecclesiastical_document":
            for rule in rules:
                if not match(rule,r):continue
                sales=[];seen=set()
                for h in history:
                    if h.get("status")!="sold" or not match(rule,h):continue
                    p=money(h.get("archive_price_eur"));key=(h.get("lot"),h.get("day"))
                    if not p or key in seen:continue
                    seen.add(key)
                    same_lot=bool(lotid(r["url"]) and lotid(r["url"])==h.get("lot"))
                    sales.append({"lot":h.get("lot"),"date":h.get("day"),"title":h.get("title"),"year":year(h),"price_eur":str(p),"price_basis":"archive_reported_may_include_fee","url":h.get("catawiki_url"),"same_print_year":bool(year(r) and year(r)==year(h)),"same_lot":same_lot})
                for h in direct:
                    if not match(rule,h):continue
                    p=money(h.get("hammer_eur"))
                    if not p:continue
                    sales.append({"lot":h.get("lot"),"date":h.get("sale_date") or None,"title":h.get("title"),"year":printed_year(h),"price_eur":str(p),"price_basis":h.get("price_basis") or "direct_unspecified","url":h.get("source"),"same_print_year":bool(year(r) and year(r)==printed_year(h)),"same_lot":bool(lotid(r["url"]) and lotid(r["url"])==h.get("lot"))})
                matches.append({"id":rule["id"],"label":rule["label"],"priority":rule["priority"],"reference_years":rule.get("years",[]),"reference_year_match":bool(year(r) and year(r) in rule.get("years",[])),"sales":sales,"distinct_lot_candidates":len({s["lot"] for s in sales if s["lot"]})})
        p=money(r.get("price"));eligible=r.get("status") in ("listed_subject_to_prior_sale","auction_open_at_observation")
        share=str((p*100/Decimal(budget)).quantize(Decimal("0.1"))) if p and r.get("currency")=="EUR" and eligible and r.get("price_type") in ("asking","current_bid") else None
        y=year(r)
        candidate=r.get("year_candidate") if y is None else None
        era=("before_1600" if y<1600 else "1600_1700" if y<=1700 else "1701_1900" if y<=1900 else "after_1900") if y else "year_unverified"
        out.append({"offer":r,"matches":matches,"budget_share_pct_excluding_costs":share,"era":era,"year_candidate":candidate,"assessment":"title_candidate_only" if matches else "unclassified"})
    return {"budget_example_eur":budget,"observations":len(offers),"matched":sum(bool(x["matches"]) for x in out),"possible_copy_duplicates":copy_candidates(offers),"items":out,"warning":"Pealkirjapõhised kandidaadid, mitte kinnitatud väljaanded või hinnangud. Sama aasta ei tõenda sama väljaannet. Arhiivihind võib sisaldada tasusid; haamrihinnad eraldi. Sama loti mitu allikat ei ole mitu müüki. Pakkumise staatus on viimase vaatluse seisuga; kulude osakaal ei sisalda transporti ega tasusid. Ei ole ostusoovitus."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        rule={"id":"x","label":"test","priority":1,"pattern":"reglemen[t]?s.*abbaye.*trappe","years":[1698]}
        r={"url":"https://example.com/1","title":"Les Règlemens de l’abbaye de La Trappe","year":1698,"status":"listed_subject_to_prior_sale","price":"300","currency":"EUR","price_type":"asking"}
        h={"lot":"1","day":"2025-01-01","title":r["title"],"year":"1698","status":"sold","archive_price_eur":"200"}
        o=analyze([r],[h],[],[rule])
        assert norm("Description de l’abbaye")=="description de l abbaye"
        assert o["matched"]==1 and o["items"][0]["budget_share_pct_excluding_costs"]=="5.0"
        assert o["items"][0]["matches"][0]["sales"][0]["same_print_year"]
        assert not copy_candidates([dict(r,seller="A",seller_ref="1"),dict(r,seller="A",seller_ref="2")])
        assert len(copy_candidates([dict(r,seller="A",seller_ref="1"),dict(r,url="https://example.org/2",seller="A",seller_ref="1")]))==1
        assert analyze([dict(r,status="sold")],[],[],[rule])["items"][0]["budget_share_pct_excluding_costs"] is None
        assert printed_year({"printed_raw":"1671"})==1671
        assert printed_year({"printed_raw":"ca. 1559"}) is None
        print("Offer analysis self-test passed");return
    state=load(ROOT/"data/state.json")
    with (HIST/"data/lots.csv").open(encoding="utf-8",newline="") as f:history=list(csv.DictReader(f))
    with (HIST/"direct_sales.csv").open(encoding="utf-8",newline="") as f:direct=list(csv.DictReader(f))
    rules=load(ROOT/"offer_rules.json")
    for t in load(HIST/"trappist_targets.json")["targets"]:
        rules.append(dict(t,label=t["title"]))
    metadata=load(ROOT/"offer_metadata.json")
    offers=[dict(row,**metadata.get(row["url"],{})) for row in state.values()]
    out=analyze(offers,history,direct,rules)
    d=ROOT/"data";(d/"offer_analysis.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Aktiivsete ja ajalooliste pakkumiste võrdlus","",out["warning"],"",f"Kirjeid: {out['observations']}; sihtteose kandidaate: {out['matched']}. Näitlik aastaeelarve: 6000 EUR.","","| Pakkumine | Aasta | Hind | Staatus | Siht | Eelarvest |","|---|---:|---|---|---|---:|"]
    def safe(s):return str(s or "—").replace("|","/").replace("\n"," ")
    for x in sorted(out["items"],key=lambda x:(not bool(x["matches"]),min([m["priority"] for m in x["matches"]] or [99]),x["offer"]["title"])):
        r=x["offer"];price=f"{r['price']} {r['currency']} ({r['price_type']})" if r.get("price") else "—"
        md.append(f"| [{safe(r['title'])}]({r['url']}) | {year(r) or '—'} | {price} | {r['status']} | {', '.join(m['id'] for m in x['matches']) or '—'} | {x['budget_share_pct_excluding_costs'] or '—'} |")
    md+=["","## Trükiaasta kontrollimise järjekord","","| Teos | Aasta kandidaat (kontrollimata) | Staatus |","|---|---:|---|"]
    pending=[x for x in out["items"] if x.get("era")=="year_unverified"]
    for x in sorted(pending,key=lambda x:(x.get("year_candidate") or 9999,not bool(x["matches"]),x["offer"]["title"])):
        r=x["offer"];md.append(f"| [{safe(r['title'])}]({r['url']}) | {x.get('year_candidate') or '—'} | {r['status']} |")
    md+=["","## Väljaande täpsustused",""]
    for x in out["items"]:
        r=x["offer"]
        if r.get("edition_note"):md.append(f"- [{safe(r['title'])}]({r['url']}) — {safe(r['edition_note'])}; [kirjelduse allikas]({r['metadata_url']}).")
    md+=["","## Ajaloolised teosekandidaadid (mitte võrreldava eksemplari hinnang)",""]
    for x in out["items"]:
        for m in x["matches"]:
            md.append(f"- [{safe(x['offer']['title'])}]({x['offer']['url']}) — {m['label']}: {m['distinct_lot_candidates']} loti kandidaati.")
            for s in m["sales"]:md.append(f"  - [{safe(s['title'])}]({s['url']}) — {s['price_eur']} EUR, {s['price_basis']}, {s['date'] or 'kuupäev teadmata'}; sama trükiaasta: {s['same_print_year']}; sama lot: {s['same_lot']}.")
    md+=["","## Võimalikud sama eksemplari kirjed","",f"Ühtiva müüja ja laokoodiga rühmi: {len(out['possible_copy_duplicates'])}. Pealkirja kattuvus üksi ei ole piisav."]
    (d/"OFFER_ANALYSIS.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
