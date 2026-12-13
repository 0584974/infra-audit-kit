#!/usr/bin/env python3
"""Read-only public project status, separate from private inventory."""
import argparse,csv,datetime,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def load(path):
    p=ROOT/path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
def report():
    state=load("book_market_radar/data/state.json")
    priority=load("book_market_radar/data/priority_report.json") or {}
    source=load("book_market_radar/data/source_health.json") or {}
    editions=load("book_auction_history/order_edition_targets.json") or {}
    sales=load("book_auction_history/order_edition_sales.json") or {}
    notes=load("banknote_market_radar/historical_sales.json")
    note_summary=load("banknote_market_radar/data/history_summary.json") or {}
    candidate=load("banknote_market_radar/data/collector_candidates.json")
    checks=load("banknote_market_radar/data/collector_checks.json") or {}
    bqa=load("book_market_radar/data/evidence_audit.json") or {}
    nqa=load("banknote_market_radar/data/quality_audit.json") or {}
    ext=load("book_market_radar/data/edition_targets.json") or {}
    typ=load("banknote_market_radar/type_catalogue.json") or {}
    history=load("book_auction_history/data/summary.json") or {}
    rec=load("banknote_market_radar/data/reconciliation.json") or {}
    alerts=load("collection_management/data/market_alerts.json") or {}
    direct=[r for r in source.get("results",[]) if r.get("mode") in ("direct_category_and_known_items","pilot_direct_category_and_items","known_items") and r.get("last_success")]
    metrics=[
        ("Orduraamatute müügitulemused",sum(x.get("status")=="sold" for x in sales["observations"]) if "observations" in sales else None,100),
        ("Raamatute väljaandesihtmärgid",len(editions["entries"]) if "entries" in editions else None,100),
        ("Automaatsed raamatuallikad vähemalt ühe õnnestunud kontrolliga",len(direct) if source else None,10),
        ("Paberrahade ajaloolised vaatlused",len(notes) if notes is not None else None,500),
        ("Raamatute tururegistri kirjed (sobivus veel kontrollimata)",len(state) if state is not None else None,500)]
    return {"generated_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "metrics":[{"label":k,"value":n,"target":t} for k,n,t in metrics],
        "books":{"registered_sources":source.get("sources"),"sources_with_registry_records":len({r.get("source") for r in state.values() if r.get("source")}) if isinstance(state,dict) else None,"manual_or_cached_seed_sources":len({r.get("source") for r in (load("book_market_radar/seeds.json") or []) if r.get("source")}),"raw_registry_rows":len(state) if isinstance(state,dict) else None,"unmeasured_search_sources":source.get("statuses",{}).get("search_coverage_unmeasured"),"publication_year_recorded":priority.get("known_year"),"year_candidates":priority.get("candidate_year"),"priority_report_rows":priority.get("observations"),"edition_report_rows":ext.get("reference_targets"),"historical_detail_rows":history.get("unique_lot_date_rows"),"evidence_audit_rows":bqa.get("observations"),"evidence_audit_errors":len(bqa["errors"]) if "errors" in bqa else None},
        "banknotes":{"history_report_rows":note_summary.get("observations"),"history_report_in_sync":note_summary.get("observations")==len(notes) if notes is not None else None,"types":len(typ["types"]) if "types" in typ else None,"collector_candidates":len(candidate) if candidate is not None else None,"catalogue_price_candidates":sum(bool(r.get("catalogue_price")) for r in candidate.values()) if candidate is not None else None,"detail_price_candidates":sum(r.get("status")=="positive_realized_price_candidate" for r in candidate.values()) if candidate is not None else None,"collector_reconciliation":rec.get("counts"),"collector_last_check":checks.get("at"),"quality_audit_rows":nqa.get("observations"),"quality_audit_errors":len(nqa["errors"]) if "errors" in nqa else None},
        "changes":{"baseline_exists":(ROOT/"collection_management/data/market_snapshot.json").exists(),"baseline_created_this_run":alerts.get("baseline_created_this_run",alerts.get("baseline_created")),"new_events":len(alerts["new_events"]) if "new_events" in alerts else None,"total_events":alerts.get("total_events"),"possible_book_duplicate_groups":len(alerts["possible_book_duplicates"]) if "possible_book_duplicates" in alerts else None},
        "warning":"Registry counts are not verified stock or full market coverage. Generated reports may lag raw data. Targets are planning milestones, not a weighted overall completion percentage. Private holdings and balances are excluded."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    o=report()
    if a.self_test:
        assert len(o["metrics"])==5
        assert all(m["value"] is None or m["value"]>=0 for m in o["metrics"])
        print("Project report self-test passed");return
    d=ROOT/"collection_management/data";d.mkdir(parents=True,exist_ok=True)
    (d/"project_status.json").write_text(json.dumps(o,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    # Prepared wanted-list export, not an activated third-party subscription.
    entries=(load("book_auction_history/order_edition_targets.json") or {}).get("entries",[])
    with (d/"vialibri_wants.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f);w.writerow(["target_id","title","year_from","year_to","place","printer"])
        for e in entries:w.writerow([e["id"],e["title"],min(e["years"]),max(e["years"]),e.get("place") or "",e.get("printer") or ""])
    md=["# Kollektsiooniprojekti koondseis","",o["warning"],"",f"Genereeritud: {o['generated_at']}","","| Näitaja | Praegu | Siht |","|---|---:|---:|"]
    for m in o["metrics"]:md.append(f"| {m['label']} | {m['value'] if m['value'] is not None else '—'} | {m['target']} |")
    for section,label in [("books","Raamatute andmekvaliteet"),("banknotes","Paberrahade andmekvaliteet"),("changes","Turumuutused")]:
        md+=["",f"## {label}","","| Näitaja | Väärtus |","|---|---|"]
        for k,v in o[section].items():md.append(f"| {k} | {v if v is not None else '—'} |")
    from radar_quality import render
    md+=render(ROOT)
    md+=["","## Raportid","","- [Raamatute prioriteedid](../../book_market_radar/data/PRIORITY.md)","- [Väljaandesihtmärgid](../../book_market_radar/data/EDITION_TARGETS.md)","- [Paberrahade ajalugu](../../banknote_market_radar/data/HISTORY.md)","- [Paberrahade kvaliteet](../../banknote_market_radar/data/QUALITY.md)","- [Paberrahade andmekoguja](../../banknote_market_radar/data/COLLECTOR.md)","- [Privaatse inventari juhend](../README.md)","- [Turumuutuste raport](ALERTS.md)","- [Paberrahade registri võrdlus](../../banknote_market_radar/data/RECONCILIATION.md)","- [viaLibri soovinimekirja ekspordifail](vialibri_wants.csv) – ettevalmistatud CSV, väline import ja konto aktiveerimata; [teenuse juhend](https://blog.vialibri.net/got-a-thousand-wants-well-import-them-for-you/)"]
    (d/"PROJECT.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
