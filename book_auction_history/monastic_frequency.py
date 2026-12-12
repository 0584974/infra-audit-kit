#!/usr/bin/env python3
"""Observed monastic-book sale occurrences; no inferred market frequency."""
import argparse,csv,json,re,statistics,unicodedata
from collections import Counter
from pathlib import Path
from classify import classify
ROOT=Path("book_auction_history/data")
CATEGORIES=[
  [
    "ordo_rule",
    "Ordu reeglid ja konstitutsioonid",
    "\\b(?:regula (?:monachorum|sancti benedicti|s benedicti)|regle de saint beno(?:it|ist)|constitutiones (?:ordinis|monachorum)|reglemens de l abbaye|consuetudines (?:monasterii|ordinis))\\b"
  ],
  [
    "formation",
    "Noviitsid ja kloostrikorraldus",
    "\\b(?:speculum disciplinae|de profectu religiosorum|de institutis coenobiorum|collationes patrum|de la saintete et des devoirs de la vie monastique)\\b"
  ],
  [
    "breviary",
    "Breviaarid ja diurnaalid",
    "\\b(?:breviarium|breviaire|breviario|diurnale)\\b"
  ],
  [
    "missal",
    "Missaalid",
    "\\b(?:missale|missel|messale)\\b"
  ],
  [
    "choir",
    "Kooriraamatud",
    "\\b(?:psalterium chorale|antiphonarium|antiphonar|antifonario|antiphonaire|graduale|gradvale|graduel)\\b"
  ],
  [
    "procession",
    "Protsessiooniraamatud",
    "\\b(?:processionarius|processionarium|processionale|processionnal|processional)\\b"
  ],
  [
    "ritual",
    "Rituaalid ja liturgiakäsiraamatud",
    "\\b(?:rituale|rituel|rationale divinorum officiorum|caeremoniale|ceremoniale)\\b"
  ],
  [
    "calendar",
    "Martüroloogiumid ja ordukalendrid",
    "\\b(?:martyrologium|martyrologe|calendarium annale benedictinum)\\b"
  ],
  [
    "prayer",
    "Palve- ja vaimuliku harjutuse raamatud",
    "\\b(?:officium beatae mariae virginis|uffizio della gloriosa vergine|de imitatione christi|mentall praier|exercitia spiritualia)\\b"
  ]
]
ORDERS=[
  [
    "trappist",
    "Trappistid",
    "\\b(?:trappist[a-z]*|la trappe|latrappe|(?:de )?rance (?=abb[ae])|armand jean de rance|abbe de rance)\\b"
  ],
  [
    "cistercian",
    "Tsistertslased",
    "\\b(?:cisterci[a-z]*|cistercien[a-z]*|cisterzien[a-z]*|citeaux|clairvaux|claravall[a-z]*|claraevall[a-z]*|claraval)\\b"
  ],
  [
    "dominican",
    "Dominiiklased",
    "\\b(?:ordinis sancti dominici|fratrum s dominici|ordinis praedicatorum|dominican[a-z]*|dominicain[a-z]*|ordo praedicatorum)\\b"
  ],
  [
    "franciscan",
    "Frantsiskaanid",
    "\\b(?:franciscan[a-z]*|francescan[a-z]*|franciscain[a-z]*|fratrum minorum|ordinis minorum|bonaventur[a-z]*)\\b"
  ],
  [
    "benedictine",
    "Benediktiinid",
    "\\b(?:benedictin[a-z]*|benediktin[a-z]*|regula sancti benedicti|regle de saint beno(?:it|ist))\\b"
  ],
  [
    "carthusian",
    "Kartuuslased",
    "\\b(?:carthusian[a-z]*|carthusi[a-z]*|kartuizer|certosin[a-z]*|chartreu[a-z]*)\\b"
  ]
]
def norm(s):
    return " ".join(re.sub(r"[^a-z0-9 ]"," ","".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if not unicodedata.combining(c))).split())
def labels(row):
    title=norm(row.get("title",""))
    both=norm(row.get("author","")+" "+row.get("title",""))
    # "Historiae ... breviarium" is an abridgment, not a liturgical breviary.
    categories=[k for k,_,p in CATEGORIES if re.search(p,title) and not (k=="breviary" and re.search(r"\bhistori[a-z]*\b",title))]
    orders=[k for k,_,p in ORDERS if re.search(p,both)]
    return categories,orders
def analyze(rows):
    selected=[]
    for r in rows:
        c,o=labels(r)
        if not (c or o):continue
        selected.append(dict(r,categories=";".join(c),order_signals=";".join(o),object_signal=classify(r["title"])))
    groups=[]
    for dim,definitions,field in [("function",CATEGORIES,"categories"),("order",ORDERS,"order_signals")]:
        for k,name,_ in definitions:
            hits=[r for r in selected if k in r[field].split(";")]
            sold=[r for r in hits if r["status"]=="sold"]
            prices=[]
            for r in sold:
                if r["object_signal"] in ("fragment_signal","other_or_reproduction_signal","incomplete_signal"):continue
                try:p=float(r["archive_price_eur"])
                except (ValueError,TypeError):continue
                if p>0:prices.append(p)
            groups.append({"dimension":dim,"key":k,"label":name,"observed_lot_dates":len(hits),"unique_lot_ids":len({r["lot"] for r in hits}),"observed_sold":len(sold),"years":dict(sorted(Counter(r["day"][:4] for r in hits).items())),"first_seen":min((r["day"] for r in hits),default=None),"last_seen":max((r["day"] for r in hits),default=None),"price_n":len(prices),"median_archive_eur":round(statistics.median(prices),2) if prices else None})
    return selected,groups
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        assert labels({"title":"Processionarius totius anni secundum ordinem Cisterciensem"})==(["procession"],["cistercian"])
        assert labels({"title":"Historiae septentrionalium gentium breviarium"})==([],[])
        assert labels({"title":"Les recherches de la France"})==([],[])
        assert labels({"title":"Les Règlemens de l'Abbaye de La Trappe"})==(["ordo_rule"],["trappist"])
        print("Monastic frequency self-test passed");return
    with (a.root/"lots.csv").open(encoding="utf-8",newline="") as f:rows=list(csv.DictReader(f))
    selected,groups=analyze(rows)
    summary=json.loads((a.root/"summary.json").read_text(encoding="utf-8"))
    discovery=json.loads((a.root/"discovery.json").read_text(encoding="utf-8"))
    warning="Observed lot/date records, not all market appearances; partial archive coverage, mostly sold lots. Multiple categories can overlap. Order tags are textual signals, not provenance or verified membership. Zero observations does not prove absence. Price sample excludes explicitly flagged incomplete/fragment/other objects, but completeness is not verified. Archive prices may include fees. No annualized frequency or edition identity is inferred."
    result={"input_rows":len(rows),"candidate_rows":len(selected),"archive_reports":summary["reports"],"coverage_counts":summary["coverage_counts"],"weeks_attempted":discovery.get("windows_attempted"),"weeks_total":discovery.get("windows_total"),"groups":groups,"warning":warning}
    (a.root/"monastic_frequency.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    fields=list(rows[0])+["categories","order_signals","object_signal"] if rows else ["lot","categories","order_signals","object_signal"]
    with (a.root/"monastic_lots.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(selected)
    md=["# Kloostriraamatute esinemissagedus","",f"Valim: {len(rows)} detailkirjet, {len(selected)} kandidaati, {summary['reports']} aruannet.","",warning,"","| Kategooria | Vaatlusi | Müüdud | Aastad (vaatlusi) | Hinnavalim n | Mediaan € |","|---|---:|---:|---|---:|---:|"]
    for g in groups:
        years=", ".join(f"{y}: {n}" for y,n in g["years"].items()) or "—"
        median=g["median_archive_eur"] if g["median_archive_eur"] is not None else "—"
        md.append(f"| {g['label']} | {g['observed_lot_dates']} | {g['observed_sold']} | {years} | {g['price_n']} | {median} |")
    md+=["","## Üksikobjektid","","| Müügikuupäev | Teos | Trükiaasta | Arhiivihind € | Kategooria |","|---|---|---|---:|---|"]
    for r in sorted(selected,key=lambda x:x["day"],reverse=True):
        title=(r["author"]+" — "+r["title"]).replace("|","/")
        md.append(f"| {r['day']} | [{title}]({r['catawiki_url']}) | {r['printed_raw']} | {r['archive_price_eur'] or '—'} | {r['categories']} {r['order_signals']} |")
    (a.root/"MONASTIC_FREQUENCY.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
