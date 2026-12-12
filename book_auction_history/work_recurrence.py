#!/usr/bin/env python3
"""Observed work-level recurrence and print-year candidates; not an edition catalog."""
import argparse,csv,json,re,statistics
from pathlib import Path
from collections import defaultdict,Counter
from monastic_frequency import norm
from classify import classify
ROOT=Path("book_auction_history/data")
RULES=json.loads("[[\"cassian_collationes\",\"Cassianus – Collationes Patrum\",\"\\\\b(?:cassian[a-z]*|cassien)\\\\b\",\"\\\\b(?:collationes patrum|collationes|conferences des peres)\\\\b\"],[\"cassian_instituta\",\"Cassianus – De institutis coenobiorum\",\"\\\\b(?:cassian[a-z]*|cassien)\\\\b\",\"\\\\b(?:institutis coenobiorum|instituta coenobiorum|institutions cenobitiques)\\\\b\"],[\"novices_speculum\",\"Speculum disciplinae ad novitios\",null,\"\\\\b(?:speculum disciplinae|de profectu religiosorum)\\\\b\"],[\"kempis_imitation\",\"Thomas à Kempis – De imitatione Christi\",\"\\\\b(?:kempis|malleol[a-z]*)\\\\b\",\"\\\\b(?:imitatione christi|imitation de jesus christ|imitation of christ)\\\\b\"],[\"bernard_consideratione\",\"Bernardus – De consideratione\",\"\\\\b(?:bernard[a-z]*)\\\\b\",\"\\\\b(?:de consideratione|ad eugenium papam)\\\\b\"],[\"bernard_opera\",\"Bernardus – Opera (kogutud teoste rühm)\",\"\\\\b(?:bernard[a-z]*)\\\\b.*\\\\b(?:clairvaux|claravall[a-z]*|claraevall[a-z]*|claraval)\\\\b\",\"\\\\b(?:opera omnia|operum|opera)\\\\b\"],[\"durandus_rationale\",\"Durandus – Rationale divinorum officiorum\",null,\"\\\\brationale divinorum officiorum\\\\b\"],[\"voragine_legenda\",\"Jacobus de Voragine – Legenda aurea\",\"\\\\bvoragin[ea]\\\\b\",\"\\\\b(?:legenda aurea|aurea legenda|legende de sancti|lombardica historia)\\\\b\"],[\"voragine_sermons\",\"Jacobus de Voragine – jutlused (teoserühm)\",\"\\\\bvoragin[ea]\\\\b\",\"\\\\bsermon(?:es|s)?\\\\b\"],[\"carcano_sermons\",\"Michael de Carcano – Sermonarium\",\"\\\\bcarcano\\\\b\",\"\\\\bsermonarium\\\\b\"],[\"porta_concionatorium\",\"Sanctius de Porta – Opus concionatorium\",\"\\\\bde porta\\\\b\",\"\\\\bopus concionatorium\\\\b\"],[\"rance_devoirs\",\"Rancé – De la sainteté et des devoirs de la vie monastique\",null,\"\\\\bde la saintete et des devoirs de la vie monastique\\\\b\"],[\"trappe_reglements\",\"La Trappe – Règlemens (teoserühm)\",null,\"\\\\b(?:reglemens|reglements)\\\\b.*\\\\bla trappe\\\\b\"],[\"roman_missal\",\"Missale Romanum (liturgiline teoserühm)\",null,\"\\\\b(?:missale romanum|missel romain)\\\\b\"],[\"roman_breviary\",\"Breviarium Romanum (liturgiline teoserühm)\",null,\"\\\\bbreviarium romanum\\\\b\"],[\"cistercian_processional\",\"Tsistertslaste protsessiooniraamat (teoserühm)\",null,\"\\\\b(?:processionarius|processionarium|processionale)\\\\b.*\\\\bcisterci[a-z]*\\\\b\"],[\"dominican_psalter\",\"Dominiiklaste kooripsalter (teoserühm)\",null,\"\\\\bpsalterium chorale\\\\b\"]]")
BROAD={"bernard_opera","voragine_sermons","trappe_reglements","roman_missal","roman_breviary","cistercian_processional","dominican_psalter"}
def keys(r):
    a=norm(r.get("author",""));t=norm(r.get("title",""))
    result=[]
    for k,label,author,title in RULES:
        if author and not re.search(author,a):continue
        if not re.search(title,t):continue
        if k=="dominican_psalter" and not re.search(r"\b(?:fratrum s dominici|ordinis sancti dominici|ordinis praedicatorum|dominican[a-z]*)\b",a+" "+t):continue
        result.append(k)
    return result
def analyze(rows):
    groups=defaultdict(list)
    for r in rows:
        for k in keys(r):groups[k].append(r)
    results=[]
    for k,label,_,_ in RULES:
        hits=groups[k]
        sold=[r for r in hits if r["status"]=="sold"]
        byyear=defaultdict(list);bylot=defaultdict(list)
        for r in hits:
            bylot[r["lot"]].append(r)
            if r.get("year","").isdigit():byyear[r["year"]].append(r)
        editions=[]
        for y,rs in sorted(byyear.items()):
            if len({r["lot"] for r in rs})>=2:
                editions.append({"print_year":y,"observed_lot_dates":len(rs),"unique_lots":len({r["lot"] for r in rs}),"lots":[r["lot"] for r in rs]})
        prices=[]
        for r in sold:
            if classify(r["title"]) in ("fragment_signal","other_or_reproduction_signal","incomplete_signal"):continue
            try:p=float(r["archive_price_eur"])
            except (ValueError,TypeError):continue
            if p>0:prices.append(p)
        results.append({"key":k,"label":label,"group_kind":"title_family" if k in BROAD else "work_candidate","observed_lot_dates":len(hits),"unique_lot_ids":len(bylot),"sold_observations":len(sold),"sale_years":dict(sorted(Counter(r["day"][:4] for r in hits).items())),"same_print_year_candidates":editions,"same_lot_id_multiple_dates":[{"lot":lot,"dates":sorted({r["day"] for r in rs})} for lot,rs in bylot.items() if len({r["day"] for r in rs})>1],"price_n":len(prices),"median_archive_eur":round(statistics.median(prices),2) if prices else None,"observations":[{f:r.get(f) for f in ("lot","day","author","title","printed_raw","year","status","archive_price_eur","catawiki_url","source")} for r in sorted(hits,key=lambda r:r["day"],reverse=True)]})
    return results
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        assert keys({"title":"Psalterium chorale","author":"fratrum S. Dominici"})==["dominican_psalter"]
        assert keys({"title":"Psalterium chorale","author":"unknown"})==[]
        assert keys({"title":"Opera Omnia","author":"Bernardus Baldi"})==[]
        assert keys({"title":"De Consideratione ad Eugenium Papam","author":"Bernardus Claravallensis"})==["bernard_consideratione"]
        r={"lot":"1","day":"2025-01-01","title":"Missale Romanum","author":"","year":"1631","status":"sold","archive_price_eur":"100"}
        g=next(x for x in analyze([r,dict(r,lot="2"),dict(r,day="2026-01-01")]) if x["key"]=="roman_missal")
        assert g["observed_lot_dates"]==3 and g["unique_lot_ids"]==2 and len(g["same_print_year_candidates"])==1 and len(g["same_lot_id_multiple_dates"])==1
        print("Work recurrence self-test passed");return
    with (a.root/"lots.csv").open(encoding="utf-8",newline="") as f:rows=list(csv.DictReader(f))
    results=analyze(rows)
    summary=json.loads((a.root/"summary.json").read_text(encoding="utf-8"))
    discovery=json.loads((a.root/"discovery.json").read_text(encoding="utf-8"))
    warning="Curated title patterns only; incomplete archive coverage. A title family is not a single edition or necessarily a single work. Same title/print year is only a candidate, not an identified edition. Distinct lot IDs may still be the same physical copy. Counts are observed records, not annualized market frequency. Archive prices may include fees."
    payload={"input_rows":len(rows),"archive_reports":summary["reports"],"coverage_counts":summary["coverage_counts"],"weeks_attempted":discovery.get("windows_attempted"),"weeks_total":discovery.get("windows_total"),"groups":results,"warning":warning}
    (a.root/"work_recurrence.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Teoste korduvad müügid","",f"Valim: {len(rows)} detailkirjet, {summary['reports']} aruannet.","",warning,"","| Teos / teoserühm | Vaatlusi | Erinevaid lot-ID-sid | Sama trükiaasta kandidaate | Hinnavalim n | Mediaan € |","|---|---:|---:|---:|---:|---:|"]
    for g in sorted(results,key=lambda x:(-x["observed_lot_dates"],x["label"])):
        med=g["median_archive_eur"] if g["median_archive_eur"] is not None else "—"
        md.append(f"| {g['label']} | {g['observed_lot_dates']} | {g['unique_lot_ids']} | {len(g['same_print_year_candidates'])} | {g['price_n']} | {med} |")
    for g in results:
        if not g["observations"]:continue
        md+=["",f"## {g['label']}","","| Müügikuupäev | Trükiaasta | Teos | Arhiivihind € |","|---|---|---|---:|"]
        for r in g["observations"]:
            title=r["title"].replace("|","/")
            md.append(f"| {r['day']} | {r['printed_raw']} | [{title}]({r['catawiki_url']}) | {r['archive_price_eur'] or '—'} |")
    (a.root/"WORK_RECURRENCE.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
