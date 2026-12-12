#!/usr/bin/env python3
"""Conservative comparable-sale lookup. Does not estimate market value."""
import argparse, csv, json, re, statistics, unicodedata
from pathlib import Path
from classify import classify

ROOT=Path("book_auction_history/data")
def norm(s):
    s=unicodedata.normalize("NFKD",s.casefold())
    return " ".join(re.sub(r"[^a-z0-9 ]"," ", "".join(c for c in s if not unicodedata.combining(c))).split())
ALIASES={
    "duns_scotus":r"\b(?:duns\s+scot(?:us|o)|scotus\s+duns|scoto\s+duns|ioannes\s+duns|johannes\s+duns)\b",
    "thomas_aquinas":r"\b(?:thomas\s+(?:de\s+)?aquin(?:as|o|atis)|aquin(?:as|o|atis)\s+thomas|tommaso\s+d\s+aquino|thomae\s+aquinatis)\b",
    "augustine_hippo":r"\b(?:augustinus|augustini|augustine\s+of\s+hippo|agostino\s+d\s+ippona|aurelius\s+augustinus|augustin\s+d\s+hippone|saint\s+augustine)\b",
    "bartolomeo_fumo":r"\b(?:bartolome[ou]s?\s+fum[oi]|fumo\s+bartolomeo|bartholomaeus\s+fumus|fumus\s+bartholomaeus)\b",
    "jacob_schopper":r"\b(?:jacob(?:us)?|iacobus|jakob)\s+schopper\b",
    "jacobus_voragine":r"\b(?:jacobus|iacobus|jacopo|jacques)\s+(?:de\s+|da\s+)?voragin[ea]\b",
    "bonaventure":r"\b(?:bonaventura|bonaventur[ae]|bonaventure)\b",
    "maimonides":r"\b(?:maimonides|maimonide|moses\s+ben\s+maimon)\b",
}
WORKS={
    "sentences_commentary":r"\b(?:sententiarum|sententias|sententiae|petri\s+lombardi|petrus\s+lombardus|ordinatio|opus\s+oxoniense)\b",
    "aurea_armilla":r"\baurea\s+armil[li]+[a-z]*\b",
    "summa_theologiae":r"\bsumma\s+theologi[ae]+\b",
    "summa_contra_gentiles":r"\bsumma\s+contra\s+gentiles\b",
    "de_civitate_dei":r"\b(?:de\s+civitate\s+dei|civitas\s+dei|city\s+of\s+god)\b",
    "plurima_opuscula":r"\bplurima\s+opuscula\b",
    "legenda_aurea":r"\b(?:legenda\s+aurea|golden\s+legend|legende\s+de\s+sancti)\b",
    "conciones_dominicales":r"\bconciones\s+in\s+epistolas\s+et\s+evangelia\b",
}
PARTS={"primo":"1","primus":"1","prima":"1","i":"1","1":"1","secundo":"2","secundus":"2","secunda":"2","ii":"2","2":"2","tertio":"3","tertius":"3","tertia":"3","iii":"3","3":"3","quarto":"4","quartus":"4","quarta":"4","iv":"4","4":"4"}
def author_keys(s):
    n=norm(s)
    keys=[key for key,pat in ALIASES.items() if re.search(pat,n)]
    if not keys and n not in ("","anonymous","anon","unknown","anonyme"):keys=["literal:"+n]
    return set(keys)
def work_key(s):
    n=norm(s)
    hits=[k for k,p in WORKS.items() if re.search(p,n)]
    if len(hits)==1:return hits[0]
    # Do not match generic titles or ambiguous composite titles as a work.
    return ""
def part(s):
    n=norm(s)
    hits=[]
    for m in re.finditer(r"\b(?:liber|libro|libri|pars|parte|vol|volume|super|book|tome)\s+("+"|".join(PARTS)+r")\b",n):hits.append(PARTS[m[1]])
    return hits[0] if hits and len(set(hits))==1 else ""
def enrich(r):
    t=r.get("title","")
    return dict(r,author_keys=";".join(sorted(author_keys(r.get("author","")))),work_key=work_key(t),part=part(t),object_type_signal=classify(t))
def compare(query,rows):
    qa=author_keys(query["author"]);qw=work_key(query["title"]);qp=str(query.get("part") or part(query["title"]))
    qy=int(query["year"]) if str(query.get("year","")).isdigit() else None
    out=[]
    for r in rows:
        if r["status"]!="sold" or not qa.intersection(r["author_keys"].split(";")):continue
        if r["object_type_signal"] in ("fragment_signal","other_or_reproduction_signal","incomplete_signal"):continue
        if str(r.get("lot"))==str(query.get("lot")):continue
        try: price=float(r["archive_price_eur"])
        except (ValueError,TypeError):continue
        if price<=0:continue
        ry=int(r["year"]) if str(r["year"]).isdigit() else None
        sameyear=qy is not None and ry==qy
        samework=bool(qw and qw==r["work_key"])
        differentpart=bool(qp and r["part"] and qp!=r["part"])
        samepart=bool(qp and qp==r["part"])
        if samework and sameyear and samepart:tier="same_work_year_part_candidate"
        elif samework and sameyear and not differentpart:tier="same_work_year_part_unverified"
        elif samework and not differentpart:tier="same_work_other_year"
        elif sameyear:tier="same_author_year_only"
        elif samework:tier="same_work_different_part"
        else:tier="same_author_only"
        out.append({k:r.get(k) for k in ("lot","day","author","title","printed_raw","year","source","catawiki_url","price_basis","object_type_signal","part")} | {"archive_price_eur":price,"tier":tier})
    order=["same_work_year_part_candidate","same_work_year_part_unverified","same_work_other_year","same_author_year_only","same_work_different_part","same_author_only"]
    out.sort(key=lambda r:(order.index(r["tier"]),abs(int(r["year"])-qy) if qy and str(r["year"]).isdigit() else 999,r["day"]),reverse=False)
    groups=[]
    for t in order:
        matches=[r for r in out if r["tier"]==t]
        if matches:
            # Even exact candidates are not confirmed editions without imprint/collation.
            groups.append({"tier":t,"n":len(matches),"observed_median_eur":round(statistics.median(r["archive_price_eur"] for r in matches),2) if len(matches)>=3 and t in order[:2] else None})
    return {"query":query,"author_keys":sorted(qa),"work_key":qw,"part":qp,"groups":groups,"matches":out[:30],"total_matches":len(out),"warning":"Title and author matching only. Same author/year is not proof of same work or edition. Imprint, collation, binding and condition require verification. Archive prices may include fees; no bid discount or value prediction."}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--watchlist",type=Path,default=Path(__file__).with_name("watchlist.json"))
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        assert author_keys("Duns Scoto")==author_keys("Johannes Duns Scotus")
        assert work_key("Super quarto sententiarum")=="sentences_commentary"
        assert part("Super quarto sententiarum")=="4"
        q={"author":"Duns Scoto","title":"Super quarto sententiarum","year":1520,"part":"4"}
        base={"lot":"1","day":"2026-01-04","author":"Johannes Duns Scotus","title":"Post-incunable (title not specified)","year":"1520","status":"sold","archive_price_eur":"1415.91"}
        x=compare(q,[enrich(base),enrich(dict(base,lot="2",title="Super secundo sententiarum")),enrich(dict(base,lot="3",title="Single leaf from Super quarto sententiarum"))])
        assert x["total_matches"]==2
        assert all(m["tier"]=="same_author_year_only" for m in x["matches"])
        assert x["groups"][0]["observed_median_eur"] is None
        print("Comparison self-test passed");return
    with (a.root/"lots.csv").open(encoding="utf-8",newline="") as f:rows=[enrich(r) for r in csv.DictReader(f)]
    with (a.root/"normalized_lots.csv").open("w",encoding="utf-8",newline="") as f:
        if rows:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    queries=json.loads(a.watchlist.read_text(encoding="utf-8"))
    results=[compare(q,rows) for q in queries]
    (a.root/"comparisons.json").write_text(json.dumps(results,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Ajaloolised hinnavõrdlused","","Automaatsed kandidaadid, mitte kinnitatud identsed väljaanded. Arhiivihind võib sisaldada ostjatasu.",""]
    for r in results:
        q=r["query"];md += [f"## {q['author']} — {q['title']} ({q['year']})",q.get("url",""),"",f"Leitud kandidaate: {r['total_matches']}","","| Võrdlustase | Teos | Trükiaasta | Müügikuupäev | Arhiivihind € |","|---|---|---:|---|---:|"]
        for m in r["matches"]:
            title=str(m["title"]).replace("|","/")
            md.append(f"| {m['tier']} | [{title}]({m['catawiki_url']}) | {m['printed_raw']} | {m['day']} | {m['archive_price_eur']:.2f} |")
        if not r["matches"]:md.append("| Võrdlusi ei leitud | — | — | — | — |")
        md+=["",r["warning"],""]
    (a.root/"COMPARISONS.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
