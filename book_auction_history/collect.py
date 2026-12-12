#!/usr/bin/env python3
"""Public Rare Book Hub reports -> auditable Catawiki auction history."""
import argparse, csv, datetime as dt, json, re, sqlite3, statistics, time
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urljoin
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

BASE="https://www.rarebookhub.com"
AGENT="BookAuctionHistory/1.0"
START="2021-12-12"
IDS=[21938,21835,21550,22402,21805,25781,25316,24383,25005,24765,42211,39750,42840,28376,43334,28511,28676,42970,28512,43124,42348,42425,47847,47804,47504,47654,47795,47382,47806,47652,47227,47559,47384,47561,48181,52024,51548,52346,52012,50986,51317,51167,50989,52027,51436,51433,51314]
THEO=re.compile(r"theolog|theolog|sermon|concion|sententiar|missal|breviar|catechis|confession|decretal|biblia|testament|evangeli|augustin|aquin|scot[uo]|bonaventur|voragine|maimonid|canon|rituale|fumo|schöpper|schopper|kempis|hieronym|patrum|sacrament|psalter|liturg",re.I)
def norm(s): return " ".join(s.split())
def amount(s):
    m=re.fullmatch(r"(?:EUR\s*|€\s*)?([0-9][0-9,]*(?:\.[0-9]+)?)",norm(s))
    return float(m[1].replace(",","")) if m else None
def dates(s):
    m=re.search(r"[A-Za-z]+ \d{1,2}, \d{4}",s)
    if m: return dt.datetime.strptime(m[0],"%B %d, %Y").date().isoformat()
    m=re.search(r"\d{2}/\d{2}/\d{4}",s)
    if m: return dt.datetime.strptime(m[0],"%m/%d/%Y").date().isoformat()
    raise ValueError("auction date missing")
def year(s):
    # Do not silently interpret ranges, manuscripts or ambiguous dates.
    m=re.fullmatch(r"\s*(\d{4})\s*",s)
    return int(m[1]) if m else None
def period(y):
    return "unknown/ambiguous" if y is None else "pre-1501" if y<=1500 else "1501–1517" if y<=1517 else "1518–1600" if y<=1600 else "1601–1700" if y<=1700 else "1701–1799" if y<1800 else "1800+"
def parse(html,url):
    soup=BeautifulSoup(html,"html.parser")
    h=norm(soup.get_text(" ",strip=True))
    if not re.search(r"Catawiki B\.?\s*V",h,re.I): raise ValueError("not a Catawiki report")
    def field(name):
        for el in soup.find_all(["td","th","dt"]):
            if norm(el.get_text(" ",strip=True)).rstrip(":")==name:
                sib=el.find_next_sibling()
                if sib: return norm(sib.get_text(" ",strip=True))
        raise ValueError("missing field "+name)
    day=dates(field("Auction Date"))
    total=int(amount(field("Total Lots")))
    sold=int(amount(field("Sold Lots")))
    if not 0<=sold<=total: raise ValueError("invalid totals")
    revenue=amount(field("Total Sales (EUR)"))
    if revenue is None: raise ValueError("missing EUR revenue")
    name=field("Auction Name")
    rows={}
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            c=[norm(x.get_text(" ",strip=True)) for x in tr.find_all("td",recursive=False)]
            if len(c)<6 or not re.fullmatch(r"\d{5,12}",c[0]): continue
            lot,author,title,printed,estimate,actual=c[:6]
            price=amount(actual)
            status="sold" if price is not None and price>0 else "unsold" if re.search(r"\b(?:unsold|not sold|passed|bought in)\b",actual,re.I) else "unknown"
            es=re.findall(r"EUR\s*([0-9,]+(?:\.[0-9]+)?)",estimate)
            # Archive estimate sometimes has EUR only once.
            if len(es)==1:
                es=re.findall(r"[0-9][0-9,]*(?:\.[0-9]+)?",estimate) if "EUR" in estimate else []
            low,high=(map(amount,es[:2]) if len(es)>=2 else (None,None))
            y=year(printed)
            rows[lot]={"lot":lot,"day":day,"author":author,"title":title,"printed_raw":printed,"year":y,"period":period(y),"theology_candidate":bool(THEO.search(author+" "+title)),"status":status,"archive_price_eur":price if status=="sold" else None,"estimate_low_eur":low,"estimate_high_eur":high,"price_basis":"archive_reported_may_include_fee","source":url,"actual_raw":actual,"catawiki_url":"https://www.catawiki.com/en/l/"+lot}
    sold_rows=sum(x["status"]=="sold" for x in rows.values())
    coverage="all_lots" if len(rows)==total and sold_rows==sold and sum(x["status"]=="unsold" for x in rows.values())==total-sold else "all_sold_only" if sold_rows==sold and len(rows)==sold else "partial_top_price_or_unknown"
    return {"day":day,"name":name,"total":total,"sold":sold,"archive_revenue_eur":revenue,"coverage":coverage,"source":url,"rows":list(rows.values())}

def stats(values):
    if not values:return {"n":0}
    q=statistics.quantiles(values,n=4,method="inclusive") if len(values)>1 else values*3
    return {"n":len(values),"min":min(values),"q1":round(q[0],2),"median":round(statistics.median(values),2),"q3":round(q[2],2),"max":max(values),"mean":round(statistics.mean(values),2)}
def report(root,reports,errors):
    root.mkdir(parents=True,exist_ok=True)
    # One lot can be present in several views; preserve distinct auction dates.
    records={}
    for r in reports.values():
        for x in r["rows"]: records[(x["lot"],x["day"])]=x
    rows=list(records.values())
    groups={}
    for x in rows:
        if x["status"]!="sold" or x["year"] is None or x["year"]>=1800:continue
        for tag in ["all"]+(["theology_candidate"] if x["theology_candidate"] else []):
            groups.setdefault((tag,x["period"]),[]).append(x["archive_price_eur"])
    # Avoid double-counting duplicate reports by sale date/name/lot totals; keep ambiguity visible.
    distinct={}
    for r in reports.values():
        k=(r["day"],r["name"],r["total"],r["sold"],r["archive_revenue_eur"])
        distinct[k]=r
    rr=list(distinct.values())
    annual={}
    for r in rr:
        a=annual.setdefault(r["day"][:4],{"reports":0,"lots":0,"sold":0,"archive_revenue_eur":0})
        a["reports"]+=1;a["lots"]+=r["total"];a["sold"]+=r["sold"];a["archive_revenue_eur"]+=r["archive_revenue_eur"]
    for a in annual.values():
        a["sell_through_pct"]=round(100*a["sold"]/a["lots"],2) if a["lots"] else None
        a["archive_mean_eur"]=round(a["archive_revenue_eur"]/a["sold"],2) if a["sold"] else None
    summary={"reports":len(rr),"lots_reported":sum(r["total"] for r in rr),"sold_reported":sum(r["sold"] for r in rr),"unique_lot_date_rows":len(rows),"coverage_counts":{k:sum(r["coverage"]==k for r in rr) for k in ("all_lots","all_sold_only","partial_top_price_or_unknown")},"annual":annual,"observed_price_groups":{a+" | "+b:stats(v) for (a,b),v in sorted(groups.items())},"errors":errors,"warning":"Public report detail often contains only top 25 sales. Observed price groups are descriptive, not representative market estimates. Archive prices may include fees. No inferred unsold prices. Theology classification is a keyword candidate; unknown print years excluded from price groups."}
    (root/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    if rows:
        with (root/"lots.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    with sqlite3.connect(root/"history.sqlite") as db:
        db.execute("DROP TABLE IF EXISTS lots")
        db.execute("CREATE TABLE lots(lot TEXT,day TEXT,author TEXT,title TEXT,printed_raw TEXT,year INTEGER,period TEXT,theology_candidate INTEGER,status TEXT,archive_price_eur REAL,estimate_low_eur REAL,estimate_high_eur REAL,price_basis TEXT,source TEXT,actual_raw TEXT,catawiki_url TEXT,PRIMARY KEY(lot,day))")
        db.executemany("INSERT INTO lots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",[tuple(x[k] for k in ["lot","day","author","title","printed_raw","year","period","theology_candidate","status","archive_price_eur","estimate_low_eur","estimate_high_eur","price_basis","source","actual_raw","catawiki_url"]) for x in rows])
        db.execute("DROP TABLE IF EXISTS reports")
        db.execute("CREATE TABLE reports(source TEXT PRIMARY KEY,day TEXT,name TEXT,total INTEGER,sold INTEGER,archive_revenue_eur REAL,coverage TEXT)")
        db.executemany("INSERT INTO reports VALUES(?,?,?,?,?,?,?)",[(r["source"],r["day"],r["name"],r["total"],r["sold"],r["archive_revenue_eur"],r["coverage"]) for r in rr])
    md=["# Catawiki vanaraamatute hinnaregister","","Avalike aruannete valim; mitte kogu turu hinnastatistika.","",f"Aruandeid: {len(rr)}; oksjoniobjekte koondandmetes: {summary['lots_reported']}; müüdud: {summary['sold_reported']}; üksikobjekte: {len(rows)}.","","## Aastate koondandmed","","| Aasta | Aruandeid | Objekte | Müüdud | Müügimäär % | Keskmine arhiivihind € |","|---|---:|---:|---:|---:|---:|"]
    for y,a in sorted(annual.items()):md.append(f"| {y} | {a['reports']} | {a['lots']} | {a['sold']} | {a['sell_through_pct']} | {a['archive_mean_eur']} |")
    md+=["","## Nähtavate tehingute hinnad (valikunihe!)","","| Rühm | n | Q1 € | Mediaan € | Q3 € | Keskmine € |","|---|---:|---:|---:|---:|---:|"]
    for k,s in summary["observed_price_groups"].items():md.append(f"| {k.replace(' | ',' / ')} | {s['n']} | {s['q1']} | {s['median']} | {s['q3']} | {s['mean']} |")
    md+=["","## Katvus", "",str(summary["coverage_counts"]), "",summary["warning"],"",f"Päringuvead: {len(errors)}. Täpsem info summary.json."]
    (root/"REPORT.md").write_text("\n".join(md)+"\n",encoding="utf-8")
def page_diagnostics(html):
    """Only public structural signals; no full HTML, cookies or credentials."""
    soup=BeautifulSoup(html,"html.parser")
    labels=[norm(x.get_text(" ",strip=True))[:100] for x in soup.select("th,dt")][:25]
    return {"title":norm(soup.title.get_text(" ",strip=True))[:150] if soup.title else "", "table_headers":labels, "tables":len(soup.find_all("table")), "expired_access_notice":"free access to this page has expired" in html.lower()}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,default=Path("book_auction_history/data"))
    p.add_argument("--ids",nargs="*",type=int,default=[])
    p.add_argument("--refresh",action="store_true")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        fixture="<h1>Catawiki B. V.</h1><table>"+ "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k,v in [("Auction Date","January 04, 2026"),("Total Lots","2"),("Sold Lots","1.0"),("Total Sales (EUR)","1,415.91"),("Auction Name","Old books")])+"</table><table><tr><td>100111277</td><td>Duns Scotus</td><td>POST-INCUNABLE</td><td>1520</td><td>EUR 1,500.00 - 4,500.00</td><td>EUR 1,415.91</td></tr><tr><td>100111278</td><td>Test</td><td>Test</td><td>1600</td><td>EUR 100 - 200</td><td>Unsold</td></tr></table>"
        r=parse(fixture,BASE)
        assert r["coverage"]=="all_lots" and r["rows"][0]["archive_price_eur"]==1415.91 and r["rows"][0]["estimate_high_eur"]==4500
        assert r["rows"][1]["archive_price_eur"] is None and r["rows"][0]["theology_candidate"]
        assert page_diagnostics("<title>Archive</title><p>Free access to this page has expired</p>")["expired_access_notice"]
        print("Parser self-test passed");return
    a.out.mkdir(parents=True,exist_ok=True)
    cache=a.out/"reports.json"
    reports=json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    errors=[]
    ledger_path=a.out/"attempts.json"
    ledger=json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {}
    def record(key,status,url,detail=None,diagnostics=None):
        entry=ledger.get(key,{})
        ledger[key]={"attempts":entry.get("attempts",0)+1,"last_attempt_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"status":status,"source":url,"error":detail,"diagnostics":diagnostics or {}}
        ledger_path.write_text(json.dumps(ledger,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if not ledger_path.exists():ledger_path.write_text("{}\n",encoding="utf-8")
    discovery=a.out/"discovery.json"
    urls=json.loads(discovery.read_text(encoding="utf-8")).get("report_urls",{}) if discovery.exists() else {}
    session=requests.Session();session.headers["User-Agent"]=AGENT
    # Respect robots and access restrictions; no login, CAPTCHA solving or evasion.
    rp=RobotFileParser()
    try:
        rob=session.get(BASE+"/robots.txt",timeout=20)
        if rob.status_code==404:rp.parse([])
        else:rob.raise_for_status();rp.parse(rob.text.splitlines())
    except Exception as e:
        errors.append({"source":BASE+"/robots.txt","error":str(e)})
        report(a.out,reports,errors);raise SystemExit("Robots check failed; no network collection")
    for i in sorted(set(IDS+a.ids)):
        key=str(i)
        if key in reports and not a.refresh:continue
        url=urls.get(key,BASE+"/auctions/auction_detail_report?id="+key)
        u=urlparse(url)
        valid=(u.scheme=="https" and u.netloc=="www.rarebookhub.com" and (u.path in ("/auctions/"+key,"/auction_reports/"+key,"/auctions/"+key+"/","/auction_reports/"+key+"/") or (u.path in ("/auctions/auction_detail_report","/auctions/auction_detail") and parse_qs(u.query).get("id")==[key])))
        if not valid:
            errors.append({"source":url,"error":"invalid report URL"});record(key,"invalid_url",url,"invalid report URL");continue
        if not rp.can_fetch(AGENT,url):
            errors.append({"source":url,"error":"robots denied"});record(key,"access_restricted",url,"robots denied");break
        resp=None
        try:
            resp=session.get(url,timeout=25);resp.raise_for_status()
            # Follow an explicitly linked public report only; never synthesize an alternate access URL.
            if u.path=="/auctions/auction_detail" and "free access to this page has expired" not in resp.text.lower():
                soup=BeautifulSoup(resp.text,"html.parser")
                links=[]
                for a_link in soup.select("a[href]"):
                    candidate=urljoin(url,a_link["href"])
                    v=urlparse(candidate)
                    if v.scheme=="https" and v.netloc=="www.rarebookhub.com" and v.path=="/auctions/auction_detail_report" and parse_qs(v.query).get("id")==[key]:
                        links.append(candidate)
                if links:
                    target=links[0]
                    if not rp.can_fetch(AGENT,target):raise ValueError("linked report robots denied")
                    time.sleep(max(2,rp.crawl_delay(AGENT) or 0))
                    resp=session.get(target,timeout=25);resp.raise_for_status();url=target
            r=parse(resp.text,url)
            # Preserve public auction aggregates, but do not attempt alternate routes around expired access.
            if "free access to this page has expired" in resp.text.lower():
                r["coverage"]="partial_top_price_or_unknown"
            if not START<=r["day"]<=dt.date.today().isoformat():
                record(key,"outside_period",url);continue
            old=reports.get(key)
            if old and (len(r["rows"])<len(old["rows"]) or (r["day"],r["total"],r["sold"])!=(old["day"],old["total"],old["sold"])):
                msg="new report has fewer visible rows or conflicting aggregate metadata; retained previous snapshot"
                errors.append({"source":url,"error":msg});record(key,"retained_previous",url,msg);continue
            reports[key]=r
            cache.write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding="utf-8")
            record(key,"collected",url)
        except Exception as e:
            diagnostics=page_diagnostics(resp.text) if resp is not None and resp.ok else {}
            blocked=isinstance(e,requests.HTTPError) and e.response is not None and e.response.status_code in (401,403,429)
            restricted=blocked or diagnostics.get("expired_access_notice",False) or "robots denied" in str(e)
            errors.append({"source":url,"error":str(e),"diagnostics":diagnostics})
            record(key,"access_restricted" if restricted else "retryable_error",url,str(e),diagnostics)
            if blocked or "robots denied" in str(e):break
        time.sleep(max(2,rp.crawl_delay(AGENT) or 0))
    report(a.out,reports,errors)
    if not reports:raise SystemExit("No usable reports; see summary.json")
if __name__=="__main__":main()
