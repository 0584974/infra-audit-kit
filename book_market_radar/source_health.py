#!/usr/bin/env python3
"""Report actual collector evidence, not presumed market coverage."""
import argparse,json
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).parent
def host(u):return (urlparse(u).hostname or "").removeprefix("www.").lower()
def report(cfg,checks,state,previous):
    results=[];seen=set()
    for s in cfg["sources"]:
        sid=s["id"]
        if sid in seen:raise ValueError("Duplicate source ID: "+sid)
        seen.add(sid)
        mode=s["mode"]
        owned={r["url"] for r in state.values() if r.get("source")==sid}
        pages={p["url"] for p in cfg.get("category_pages",[]) if p["source"]==sid}
        cs={u:c for u,c in checks.items() if u in owned or u in pages}
        old=previous.get(sid,{})
        success=[c["at"] for u,c in cs.items() if c["status"]=="parsed" or (u in pages and c["status"]=="http_200" and c.get("candidate_links",0)>0)]
        failures=[c for c in cs.values() if c["status"]!="parsed" and not(c["status"]=="http_200" and c.get("candidate_links",0)>0)]
        dates=[c["at"] for c in cs.values() if c.get("at")]
        last_success=max(success+[old["last_success"]] if old.get("last_success") else success,default=None)
        last_attempt=max(dates+[old["last_attempt"]] if old.get("last_attempt") else dates,default=None)
        if mode=="separate_history_workflow":status="separate_workflow"
        elif mode=="manual_reference_only":status="manual_only_policy"
        elif mode=="search_radar_only":status="search_coverage_unmeasured"
        elif cs:status="partial_success" if success and failures else "parsed" if success else "failed_or_unverified"
        else:status="not_checked_this_run"
        results.append({"id":sid,"name":s.get("name",sid),"url":s["url"],"country":s.get("country"),"mode":mode,"status":status,"last_attempt":last_attempt,"last_success":last_success,"checks_this_run":len(cs),"successful_checks":len(success),"failure_counts":dict(Counter(c["status"] for c in failures)),"registered_items":len(owned),"policy_url":s.get("policy_url"),"policy_note":s.get("policy_note")})
    return {"sources":len(results),"statuses":dict(Counter(r["status"] for r in results)),"results":results,"warning":"Registered source ≠ active coverage. Search radar coverage is not measured by this HTTP workflow. Parsed listing does not prove stock or completeness."}
def main():
    a=argparse.ArgumentParser();a.add_argument("--self-test",action="store_true");args=a.parse_args()
    if args.self_test:
        s={"sources":[{"id":"a","url":"https://example.com","mode":"known_items"},{"id":"b","url":"https://example.org","mode":"search_radar_only"}]}
        state={"x":{"source":"a","url":"https://example.com/x"}}
        checks={"https://example.com/x":{"at":"2026-12-13T10:00:00+00:00","status":"parsed"}}
        out=report(s,checks,state,{})
        assert out["statuses"]=={"parsed":1,"search_coverage_unmeasured":1}
        prior={r["id"]:r for r in out["results"]}
        out=report(s,{},state,prior)
        assert out["results"][0]["last_success"] and out["results"][0]["status"]=="not_checked_this_run"
        print("Source health self-test passed");return
    d=ROOT/"data"
    def read(p,default):return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    previous={r["id"]:r for r in read(d/"source_health.json",{}).get("results",[])}
    out=report(read(ROOT/"sources.json",{}),read(d/"checks.json",{}),read(d/"state.json",{}),previous)
    (d/"source_health.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# Raamatuallikate terviseraport","",out["warning"],"",f"Allikaid: {out['sources']}.","","| Staatus | Arv |","|---|---:|"]
    for k,v in sorted(out["statuses"].items()):md.append(f"| {k} | {v} |")
    md+=["","| Allikas | Režiim | Staatus | Viimane edukas kontroll | Kirjeid | Vead |","|---|---|---|---|---:|---|"]
    for r in out["results"]:
        md.append(f"| [{r['name']}]({r['url']}) | {r['mode']} | {r['status']} | {r['last_success'] or '—'} | {r['registered_items']} | {', '.join(k+': '+str(v) for k,v in r['failure_counts'].items()) or '—'} |")
    (d/"SOURCE_HEALTH.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
