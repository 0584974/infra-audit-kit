#!/usr/bin/env python3
"""Discover Catawiki archive reports using public weekly index links."""
import argparse, datetime as dt, json, re, time
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup
from collect import BASE, AGENT, IDS, START

# Independently located public report URLs; not guessed sequential IDs.
EXTRA=[23333,42883,45132,45401,46497,50349,50668,50917,50923,52351,52014,51757,51552,52061,52348,51762,50414,51490,50920,50665,48534,48814,48906,49593,43940,45397,26423,44190,44874,44723,44475]
BOOK=re.compile(r"\b(?:books?|incunab|manuscript|bibli[ae]|bibles?|antiquarian|livres|bücher|libri|libros)\b",re.I)
HOUSE=re.compile(r"\bCatawiki\b",re.I)
def report_id(href):
    u=urlparse(urljoin(BASE,href))
    if u.scheme!="https" or u.hostname!="www.rarebookhub.com":return None
    if u.path in ("/auctions/auction_detail_report","/auctions/auction_detail"):
        v=parse_qs(u.query).get("id",[""])[0]
    else:
        m=re.fullmatch(r"/(?:auction_reports|auctions)/(\d+)/?",u.path)
        v=m[1] if m else ""
    return int(v) if re.fullmatch(r"\d{1,8}",v) else None

def parse_index(html):
    soup=BeautifulSoup(html,"html.parser")
    if not soup.find("table"):raise ValueError("archive table not found")
    found=set();matched=0;unresolved=0;diagnostics=[];links={}
    for row in soup.select("tr"):
        cells=row.find_all("td",recursive=False)
        if not cells:continue
        txt=" ".join(c.get_text(" ",strip=True) for c in cells)
        if not HOUSE.search(txt) or not BOOK.search(txt):continue
        matched+=1
        ids={report_id(a.get("href","")) for a in row.select("a[href]")}-{None}
        if len(ids)!=1:
            unresolved+=1
            if len(diagnostics)<2:
                # Public row metadata only; do not dump cookies, credentials or full pages.
                diagnostics.append({"sale":cells[1].get_text(" ",strip=True) if len(cells)>1 else "", "anchors":[{"href":a.get("href","")[:300],"text":a.get_text(" ",strip=True)[:80]} for a in row.select("a")][:8], "row_attrs":{k:str(v)[:300] for k,v in row.attrs.items() if k.startswith("data-") or k=="onclick"}})
            continue
        found.update(ids)
        for link in row.select("a[href]"):
            href=link.get("href","")
            i=report_id(href)
            if i in ids:links.setdefault(str(i),urljoin(BASE,href))
    return sorted(found),matched,links,unresolved,diagnostics

def choose_pending(ids,cached,ledger,limit=40,now=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    candidates=[]
    for i in set(map(int,ids))-set(map(int,cached))-set(IDS):
        e=ledger.get(str(i),{})
        status=e.get("status")
        if status in ("access_restricted","outside_period","invalid_url"):continue
        # First-time work outranks retries. Allow transient failures a 24-hour cooldown.
        if e.get("last_attempt_utc"):
            try:
                last=dt.datetime.fromisoformat(e["last_attempt_utc"])
                if now-last<dt.timedelta(hours=24):continue
            except (TypeError,ValueError):pass
        candidates.append(i)
    candidates.sort(key=lambda i:(ledger.get(str(i),{}).get("attempts",0),ledger.get(str(i),{}).get("last_attempt_utc",""),-i))
    return candidates[:limit],len(candidates)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,default=Path("book_auction_history/data"))
    p.add_argument("--weeks",type=int,default=12)
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        html='<table><tr><td>Catawiki B. V.</td><td>Old Books <a href="/auctions/auction_detail_report?id=123">report</a></td></tr><tr><td>Other house</td><td>Books <a href="/auction_reports/999">report</a></td></tr><tr><td>Catawiki</td><td>Coins <a href="/auction_reports/456">report</a></td></tr></table>'
        assert parse_index(html)==([123],1,{"123":BASE+"/auctions/auction_detail_report?id=123"},0,[])
        assert report_id("https://example.com/auction_reports/123") is None
        assert report_id("/auctions/44335")==44335
        assert report_id("/auctions/auction_detail?id=52861")==52861
        observed=html.replace("/auctions/auction_detail_report?id=123","/auctions/auction_detail?id=52861")
        assert parse_index(observed)==([52861],1,{"52861":BASE+"/auctions/auction_detail?id=52861"},0,[])
        mixed=html.replace("</table>","<tr><td>Catawiki</td><td>Old Books</td></tr></table>")
        found,n,links,unresolved,diagnostics=parse_index(mixed)
        assert found==[123] and n==2 and unresolved==1 and diagnostics
        now=dt.datetime(2026,12,13,tzinfo=dt.timezone.utc)
        pending,n=choose_pending({"1":[],"2":[],"3":[],"4":[],"5":[]},{"5":{}},{"1":{"attempts":2,"last_attempt_utc":"2026-12-10T00:00:00+00:00","status":"retryable_error"},"2":{"status":"access_restricted"},"4":{"status":"retryable_error","last_attempt_utc":"2026-12-12T23:00:00+00:00"}},now=now)
        assert pending==[3,1] and n==2
        print("Discovery self-test passed");return
    if not 1<=a.weeks<=24:p.error("--weeks must be 1..24")
    a.out.mkdir(parents=True,exist_ok=True)
    statefile=a.out/"discovery.json"
    state=json.loads(statefile.read_text(encoding="utf-8")) if statefile.exists() else {"windows":{},"ids":{}}
    ids=state["ids"]; windows=state["windows"]
    for i in EXTRA:ids.setdefault(str(i),["https://www.rarebookhub.com/auctions/auction_detail_report?id="+str(i)])
    today=dt.date.today()
    # Saturday end dates; recheck the two most recent completed weekly windows.
    anchor=today-dt.timedelta(days=(today.weekday()-5)%7)
    weeks=[]
    while anchor>=dt.date.fromisoformat(START):
        weeks.append(anchor.isoformat());anchor-=dt.timedelta(days=7)
    # Give never-attempted weeks priority over failed windows to avoid starvation.
    todo=[w for w in weeks[2:] if windows.get(w,{}).get("status")!="ok"]
    todo.sort(key=lambda w:(windows.get(w,{}).get("attempts",1 if w in windows else 0),windows.get(w,{}).get("attempted_at","")))
    targets=list(dict.fromkeys(weeks[:2]+todo[:a.weeks]))
    session=requests.Session();session.headers["User-Agent"]=AGENT
    errors=[];blocked=False
    rp=RobotFileParser()
    try:
        rob=session.get(BASE+"/robots.txt",timeout=20)
        if rob.status_code==404:rp.parse([])
        else:rob.raise_for_status();rp.parse(rob.text.splitlines())
    except Exception as e:
        errors.append({"source":BASE+"/robots.txt","error":str(e)});blocked=True
    for w in ([] if blocked else targets):
        url=BASE+"/auctions/archived_auctions?date_range=7&end="+w
        if not rp.can_fetch(AGENT,url):
            errors.append({"source":url,"error":"robots denied"});blocked=True;break
        attempts=windows.get(w,{}).get("attempts",1 if w in windows else 0)+1
        attempted_at=dt.datetime.now(dt.timezone.utc).isoformat()
        try:
            resp=session.get(url,timeout=25);resp.raise_for_status()
            found,n,links,unresolved,diagnostics=parse_index(resp.text)
            state.setdefault("report_urls",{}).update(links)
            for i in found:
                origins=ids.setdefault(str(i),[])
                if url not in origins:origins.append(url)
            windows[w]={"status":"partial" if unresolved else "ok","matching_rows":n,"unresolved_rows":unresolved,"ids":found,"source":url,"attempts":attempts,"attempted_at":attempted_at}
            if unresolved:
                errors.append({"source":url,"error":f"{unresolved}/{n} matching rows have missing or ambiguous report links","public_row_metadata":diagnostics})
        except Exception as e:
            errors.append({"source":url,"error":str(e)})
            windows[w]={"status":"error","source":url,"error":str(e),"attempts":attempts,"attempted_at":attempted_at}
            if isinstance(e,requests.HTTPError) and e.response is not None and e.response.status_code in (401,403,429):
                blocked=True;break
        time.sleep(max(2,rp.crawl_delay(AGENT) or 0))
    state.update({"last_run_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"windows_total":len(weeks),"windows_ok":sum(windows.get(w,{}).get("status")=="ok" for w in weeks),"windows_attempted":sum(w in windows for w in weeks),"windows_partial":sum(windows.get(w,{}).get("status")=="partial" for w in weeks),"last_errors":errors,"blocked":blocked})
    statefile.write_text(json.dumps(state,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    cache=a.out/"reports.json"
    cached=json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    ledger_path=a.out/"attempts.json"
    ledger=json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {}
    prior=a.out/"summary.json"
    if prior.exists():
        for e in json.loads(prior.read_text(encoding="utf-8")).get("errors",[]):
            i=report_id(e.get("source",""))
            if i is not None and str(i) not in ledger:
                ledger[str(i)]={"attempts":1,"last_attempt_utc":None,"status":"access_restricted" if "robots denied" in e.get("error","") else "retryable_error","source":e.get("source"),"error":e.get("error")}
    ledger_path.write_text(json.dumps(ledger,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    pending,eligible=choose_pending(ids,cached,ledger)
    state["queue"]={"eligible":eligible,"selected":len(pending),"uncollected":len(set(map(int,ids))-set(map(int,cached))-set(IDS)),"previous_attempts_recorded":len(ledger)}
    statefile.write_text(json.dumps(state,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    # Never fetch detail reports after explicit access denial or throttling.
    (a.out/"pending_ids.txt").write_text(" ".join(map(str,pending[:40]))+"\n",encoding="utf-8")
    print(f"Archive windows: {state['windows_ok']}/{len(weeks)}; known new report IDs: {len(ids)}; eligible pending: {eligible}; selected: {len(pending)}; errors: {len(errors)}")
    if blocked:raise SystemExit("Discovery access blocked; see discovery.json")
if __name__=="__main__":main()
