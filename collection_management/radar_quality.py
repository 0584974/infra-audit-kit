"""Read-only cross-radar evidence and actionable backlog; no market coverage claims."""
import json,re
from pathlib import Path
from urllib.parse import urlsplit
from collections import Counter

def read(root,path,default):
    p=root/path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

def suspect(url, radar):
    if radar not in ("kinnisvara","kloostrid"): return False
    u=urlsplit(url)
    h=(u.hostname or "").lower()
    return any(h==x or h.endswith("."+x) for x in ("wikipedia.org","tripadvisor.com","tripadvisor.co.uk","merriam-webster.com","dictionary.com","britannica.com","instagram.com","mlb.com","baseball-reference.com","espn.com","vocabulary.com","thefreedictionary.com","cambridge.org"))

def render(root):
    md=["","## Kõikide radarite kvaliteet ja katvus","","Olek pärineb salvestatud failidest. Edukas päring ei tõenda müügikuulutuse olemasolu. Vana müra jääb auditiks alles.","","| Radar | Viimane vaatlus UTC | Edukad päringud / kõik | Registrikirjed | Ilmsed kõrvalised viited | Karantiinis | Sisulise leiuga päringud |","|---|---|---:|---:|---:|---:|---:|"]
    for path in sorted((root/"monitoring/radars/state").glob("*.json")):
        s=read(root,path.relative_to(root),{})
        h=s.get("source_health",{}); seen=s.get("seen",{})
        md.append(f"| {path.stem} | {s.get('last_checked_utc','—')} | {sum(v=='verified' for v in h.values())}/{len(h)} | {len(seen)} | {sum(suspect(u,path.stem) for u in seen)} | {len(s.get('quarantined',{}))} | {sum(v.get('evidence_status')=='relevant_candidates' for v in s.get('source_evidence',{}).values()) if 'source_evidence' in s else '—'} |")
    m=read(root,"monitoring/maaritsa/state.json",{})
    md+=["",f"Maaritsa: {m.get('overall_health','unknown')}; {m.get('health',{})}; {m.get('last_checked_utc','—')}.","","### Raamatute kontrollijärjekord",""]
    books=read(root,"book_market_radar/data/state.json",{})
    missing=[r for r in books.values() if not r.get("year")]
    md.append(f"Trükiaasta kinnitamata: {len(missing)}/{len(books)}. Esimesed 25 kirjet all; aastaarvu ei tuletata automaatselt.")
    md+=["","| Teos | Allikas |","|---|---|"]
    for r in sorted(missing,key=lambda r:(not bool(r.get("price")),r.get("title","")))[:25]:
        title=str(r.get("title","—")).replace("|","/").replace("\n"," ")
        md.append(f"| [{title}]({r['url']}) | {r.get('source','—')} |")
    md+=["","### Järgmised allikaadapterid ja otsingud","","Kandidaadid, mitte ühendatud automaatsed allikad. Enne HTTP adapterit kontrollida tingimusi, robots.txt, päringu vastust ja näidisleiu tõendit. NumisBids/BidInside automatiseerimine jääb välistatuks.","","| Allikas | Otsing |","|---|---|"]
    cfg=read(root,"book_market_radar/sources.json",{})
    wanted={"catawiki","drouot","lot-tissimo","invaluable","auctionet","interencheres","bassenge","reiss","kiefer","ketterer","biblio","zvab"}
    for s in cfg.get("sources",[]):
        if s["id"] in wanted:md.append(f"| [{s['id']}]({s['url']}) | Regula Benedicti; Statuta Cartusiensis; Aquinas; Missale; varased piiblid |")
    for s in read(root,"banknote_market_radar/sources_and_targets.json",{}).get("sources",[]):
        if s["name"] in ("Attica Auctions","Heritage","Katz","Spink","Stack's Bowers"):
            md.append(f"| [{s['name']}]({s.get('archive_url',s['url'])}) | Bank of Crete; Salonica; Ionian Bank; Greece 1822–1944 |")
    md+=["","### Orduraamatute täiendav müügitõend","","- [Reiss & Sohn, 28.10.2025, lot 381](https://www.reiss-sohn.de/en/lots/9454-A226-381/): Guigo, Privilegia ordinis Cartusiensis, Basel 1510, üksnes VI osa, puuduvad lehed. Märgitud müüduks, hind puudub; ei loeta hinnavaatlusena ega tervikkomplekti müügiks."]
    manual=read(root,"monitoring/radars/manual_observations.json",{})
    md+=["","### Käsitsi kontrollitud kinnisvaraobjektid","","Ei loeta automaatse allikakatte hulka.","","| Objekt | Pakkumishind EUR | Staatus |","|---|---:|---|"]
    for row in manual.get("observations",[]):
        md.append(f"| [{row['name']}]({row['url']}) | {row.get('asking_eur','—')} | {row['status']} |")
    return md
