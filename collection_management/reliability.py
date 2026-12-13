#!/usr/bin/env python3
"""Daily UTC reliability evidence; no invented or backfilled successful days."""
import argparse, datetime as dt, json, os, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"collection_management/data"
START=dt.date(2026,12,13)
DAILY=["banknote-collector","book-auction-history","book-market-radar","collection-project","radar-kinnisvara","radar-kloostrid","radar-raamatud","radar-riigioksjonid"]
WEEKDAYS=["maaritsa-radar","radar-kirikud","radar-dokumendid"]
RADARS=["kinnisvara","kloostrid","raamatud","riigioksjonid","kirikud","dokumendid"]
def load(p,default):
    try:return json.loads((ROOT/p).read_text(encoding="utf-8"))
    except FileNotFoundError:return default
def streak(days,day):
    n=0
    while days.get(day.isoformat(),{}).get("passed") is True:
        n+=1;day-=dt.timedelta(days=1)
    return n
def runs(name,day):
    repo=os.environ["GITHUB_REPOSITORY"]
    query=f"repos/{repo}/actions/workflows/{name}.yml/runs?branch=main&event=schedule&created={day.isoformat()}&per_page=100"
    try:
        data=json.loads(subprocess.check_output(["gh","api",query],text=True,timeout=30))
        rows=data["workflow_runs"]
        if not rows:return {"status":"missing_scheduled_run"}
        states=[r.get("conclusion") if r.get("status")=="completed" else r.get("status") for r in rows]
        return {"status":"success" if all(s=="success" for s in states) else "not_all_successful","runs":[{"id":r["id"],"status":s,"url":r.get("html_url")} for r,s in zip(rows,states)]}
    except Exception as e:return {"status":"api_error","error":str(e)[:200]}
def assess(day):
    jobs={name:runs(name,day) for name in DAILY+(WEEKDAYS if day.weekday()<5 else [])}
    states={}
    for name in RADARS:
        if name in ("kirikud","dokumendid") and day.weekday()>=5:continue
        d=load(f"monitoring/radars/state/{name}.json",{})
        fresh=str(d.get("last_checked_utc","")).startswith(day.isoformat())
        states[name]={"health":d.get("overall_health"),"fresh":fresh,"source_evidence":d.get("source_evidence",{})}
    if day.weekday()<5:
        d=load("monitoring/maaritsa/state.json",{})
        states["maaritsa"]={"health":d.get("overall_health"),"fresh":str(d.get("last_checked_utc","")).startswith(day.isoformat()),"source_health":d.get("health",{})}
    book=load("book_market_radar/data/source_health.json",{})
    book_sources=[s["id"] for s in book.get("results",[]) if s.get("last_success") and str(s["last_success"]).startswith(day.isoformat())]
    passed=all(v["status"]=="success" for v in jobs.values()) and all(v["fresh"] and v["health"]=="verified" for v in states.values()) and len(book_sources)>=10
    return {"passed":passed,"workflows":jobs,"radars":states,"successful_book_sources_today":book_sources,"checked_utc":dt.datetime.now(dt.timezone.utc).isoformat()}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        d=dt.date(2026,12,15)
        assert streak({"2026-12-15":{"passed":True},"2026-12-14":{"passed":False},"2026-12-13":{"passed":True}},d)==1
        assert streak({},d)==0
        print("Reliability self-test passed");return
    now=dt.datetime.now(dt.timezone.utc);day=now.date()
    ledger=load("collection_management/data/reliability.json",{"start":START.isoformat(),"days":{}})
    if now.hour>=22:
        ledger["days"][day.isoformat()]=assess(day)
    ledger["last_checked_utc"]=now.isoformat()
    effective=day if now.hour>=22 else day-dt.timedelta(days=1)
    n=streak(ledger["days"],effective)
    ledger["consecutive_passed_days"]=n;ledger["complete"]=n>=14
    md=["# Radarite 14-päevane töökindluse kontroll","","Arvestus algab 13.12.2026 UTC. Päev fikseeritakse pärast 22:00 UTC; puuduv päev katkestab järjestuse. Tööpäevadel peavad ka Maaritsa, kiriku- ja dokumendiradar töötama. Kõik päevaks ette nähtud ajastatud töövood peavad õnnestuma; radarite seis peab olema värske ja verified ning vähemalt 10 raamatuallikat samal päeval edukalt kontrollitud. Üksik edukas HTTP-päring ei tõenda turu täielikku katvust.","",f"Järjestikuseid edukaid päevi: **{n}/14**. Lõputest: {'PASS' if n>=14 else 'POOLELI'}.",f"Fikseeritud vaatluspäevi: {len(ledger['days'])}.","","| UTC päev | Tulemus | Edukad töövood | Edukad raamatuallikad |","|---|---|---:|---:|"]
    for date,row in sorted(ledger["days"].items(),reverse=True):
        jobs=row["workflows"];md.append(f"| {date} | {'PASS' if row['passed'] else 'FAIL'} | {sum(v['status']=='success' for v in jobs.values())}/{len(jobs)} | {len(row['successful_book_sources_today'])} |")
    md+=["","Üksikasjad: [reliability.json](reliability.json). Andmemahu eesmärgid jäävad eraldi PROJECT.md raportisse."]
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"reliability.json").write_text(json.dumps(ledger,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    (OUT/"RELIABILITY.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
