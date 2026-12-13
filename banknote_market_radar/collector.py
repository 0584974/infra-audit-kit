#!/usr/bin/env python3
"""Low-rate, read-only catalogue pilot. Candidate evidence is never auto-imported into sales."""
import argparse,datetime,json,re,time
from pathlib import Path
from urllib.parse import urlparse,urljoin
from urllib.robotparser import RobotFileParser
from decimal import Decimal
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).parent
UA="BanknoteMarketResearch/1.0"
BASE="https://www.karamitsos.com"
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def load(p,default):return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def samehost(url):return urlparse(url).scheme=="https" and urlparse(url).netloc=="www.karamitsos.com"
def discover(html,url):
    soup=BeautifulSoup(html,"html.parser");out={}
    for a in soup.select("a[href]"):
        target=urljoin(url,a["href"]);u=urlparse(target)
        if not samehost(target) or not re.fullmatch(r"/(?:el/)?product/lot-[a-zA-Z0-9-]+/?",u.path):continue
        target=u._replace(query="",fragment="").geturl()
        row=out.setdefault(target,{"url":target,"category_url":url})
        # Use only an ancestor with a single explicitly labelled auction/lot pair.
        for parent in a.parents:
            if parent.name in ("body","html","[document]"):break
            t=parent.get_text(" ",strip=True)
            pairs=set(re.findall(r"\bLot\s+(\d+)\s+Auction Number:\s*(\d+)\b",t,re.I))
            # Auction archive pages carry the sale number in the verified URL.
            archive=re.fullmatch(r"/auction/postal-live-internet-auction-(\d+)(?:-part-[a-z])?(?:/page/\d+)?/?",urlparse(url).path)
            if not pairs and archive:
                lots=set(re.findall(r"\bLot\s+(\d+)\b",t,re.I))
                if len(lots)==1:pairs={(next(iter(lots)),archive.group(1))}
            if len(pairs)>1:break
            if len(pairs)!=1:continue
            lot,sale=next(iter(pairs))
            prices=set(re.findall(r"Price realized\s*:\s*€\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?)(?![\d.,])",t,re.I))
            # Refuse a container with links to multiple distinct lots.
            links={urlparse(urljoin(url,b["href"])).path for b in parent.select("a[href]") if re.fullmatch(r"/(?:el/)?product/lot-[a-zA-Z0-9-]+/?",urlparse(urljoin(url,b["href"])).path)}
            if len(links)!=1:break
            row.update(lot_id=lot,sale_id=sale)
            if len(prices)==1:
                v=Decimal(next(iter(prices)).replace(",",""))
                if v>0:row.update(catalogue_price=str(v),catalogue_price_currency="EUR",catalogue_evidence="positive_realized_price_candidate")
                else:row["catalogue_evidence"]="zero_or_uncertain_no_sale_inferred"
                break
    return list(out.values())
def parse(html,url):
    soup=BeautifulSoup(html,"html.parser")
    headings=[h.get_text(" ",strip=True) for h in soup.select("h1")]
    lots={m.group(1) for h in headings for m in re.finditer(r"\bLot\s+(\d+)\b",h,re.I)}
    if len(lots)!=1:return None
    t=soup.get_text(" ",strip=True)
    # Reject multi-note lots rather than interpreting the lot price as a unit price.
    if re.search(r"\b(?:[2-9]|[1-9]\d+)\s*[x×]\s*\d|\blot composed of\b|\blot of\s+\d+\b",t,re.I):return None
    # Strictly require type number and denomination, not category label alone.
    picks=set(x.upper() for x in re.findall(r"\bPick\s*#?\s*(S15[34][a-z]?|93a|94a|97a|98a|100[bc])\b",t,re.I))
    # Prefer the denomination at the start of the description. Any later
    # competing denomination makes the lot ambiguous and is rejected.
    ds=set(x.replace(".","").replace(",","") for x in re.findall(r"(?<![\d.,])(5|25|50|100|500|1[.,]?000)\s*(?:Drachm(?:as|ai)|drx|dr)\b",t,re.I))
    if len(picks)!=1 or len(ds)!=1:return None
    pick=next(iter(picks));den=int(next(iter(ds)))
    if pick.startswith(("S153","S154")):
        if (pick.startswith("S153") and den!=25) or (pick.startswith("S154") and den!=100):return None
        issuer="Bank of Crete candidate"
    else:
        expected={"93A":100,"94A":5,"97A":50,"98A":100,"100B":1000,"100C":1000}
        issue={"93A":"First","94A":"Second","97A":"Third","98A":"Third","100B":"Third","100C":"Third"}.get(pick)
        if expected.get(pick)!=den or not issue or not re.search(r"\b"+issue+r" Provisional issue\b",t,re.I):return None
        if not re.search(r"\b1928\b|\b1927\b",t):return None
        issuer="Bank of Greece provisional issue candidate"
    # Match the entire US-style EUR monetary token, reject malformed or ambiguous values.
    prices=set(re.findall(r"Price realized\s*:\s*€\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?)(?![\d.,])",t,re.I))
    if len(prices)!=1:return {"lot_id":next(iter(lots)),"pick":pick,"denomination":den,"status":"price_unverified"}
    price=Decimal(next(iter(prices)).replace(",",""))
    if not price.is_finite() or price<=0:return {"lot_id":next(iter(lots)),"pick":pick,"denomination":den,"status":"zero_or_uncertain_no_sale_inferred"}
    return {"lot_id":next(iter(lots)),"pick":pick,"denomination":den,"currency":"drachmai","price":str(price),"price_currency":"EUR","price_basis":"reported_realized_fee_basis_unverified","status":"positive_realized_price_candidate","object_type":"unverified_review_required","issuer_candidate":issuer}
def request(session,url,policy):
    if not samehost(url) or not policy.can_fetch(UA,url):return None,"robots_disallowed"
    delay=max(3,policy.crawl_delay(UA) or policy.crawl_delay("*") or 0)
    if delay>30:return None,"crawl_delay_exceeds_budget"
    time.sleep(delay)
    try:r=session.get(url,timeout=20,allow_redirects=False)
    except requests.RequestException:return None,"request_error"
    return (r.text,"http_200") if r.status_code==200 else (None,"http_"+str(r.status_code))
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:
        html='<h1>Lot 01234</h1><p>25 Drachmas (Pick S153b)</p><p>Price realized: €1,300.00</p>'
        assert parse(html,BASE)["price"]=="1300.00"
        assert parse(html.replace("€1,300.00","€0.00"),BASE)["status"]=="zero_or_uncertain_no_sale_inferred"
        assert parse(html.replace("S153b","97a"),BASE) is None
        provisional='<h1>Lot 01235</h1><p>1000 drx of 1928 Third Provisional issue (Pick 100b)</p><p>Price realized: €60.00</p>'
        assert parse(provisional,BASE)["denomination"]==1000
        assert parse(provisional.replace("1000 drx","100 drx"),BASE) is None
        assert parse(provisional.replace("1928 Third Provisional issue","unknown issue"),BASE) is None
        assert parse(html.replace("€1,300.00","€1,30"),BASE)["status"]=="price_unverified"
        assert len(discover('<a href="/product/lot-123-4/">A</a><a href="https://other.invalid/product/lot-4/">B</a>',BASE))==1
        card='<li><a href="/product/lot-123-4/">Lot 00123 Auction Number: 750</a><p>Price realized: €1,300.00</p></li>'
        found=discover(card,BASE)
        assert found[0]["sale_id"]=="750" and found[0]["catalogue_price"]=="1300.00"
        mixed=discover(card+'<li><a href="/product/lot-124/">Lot 00124 Auction Number: 750</a><p>Price realized: €99.00</p></li>',BASE)
        assert len(mixed)==2 and mixed[1]["catalogue_price"]=="99.00"
        archive=BASE+"/auction/postal-live-internet-auction-631/page/21/"
        archived=discover('<li><a href="/product/lot-03325/">Lot 03325</a><p>Price realized: €75.00</p></li>',archive)
        assert archived[0]["sale_id"]=="631" and archived[0]["catalogue_price"]=="75.00"
        fifty='<h1>Lot 01236</h1><p>50 drx (1928 Third Provisional issue) (Pick 97a)</p><p>Price realized: €22.00</p>'
        assert parse(fifty,BASE)["denomination"]==50
        assert parse(fifty.replace("50 drx","500 drx"),BASE) is None
        assert parse(fifty.replace("50 drx","2 x 50 drx + 100 drx"),BASE) is None
        assert parse(fifty.replace("50 drx","2 x 50 drx"),BASE) is None
        print("Banknote collector self-test passed");return
    cfg=load(ROOT/"collector_config.json",{});d=ROOT/"data";d.mkdir(exist_ok=True)
    state=load(d/"collector_candidates.json",{});checks=[];stamp=now()
    session=requests.Session();session.headers.update({"User-Agent":UA,"Accept-Language":"en"})
    # Fail closed if policy unavailable. No login, redirects, or bypass.
    allowed=False;policy=RobotFileParser()
    if cfg.get("enabled") and cfg.get("policy_reviewed"):
        try:
            r=session.get(BASE+"/robots.txt",timeout=15,allow_redirects=False)
            if r.status_code==200:policy.parse(r.text.splitlines());allowed=True
            checks.append({"url":BASE+"/robots.txt","status":"http_"+str(r.status_code)})
        except requests.RequestException:checks.append({"url":BASE+"/robots.txt","status":"request_error"})
    if allowed:
        pages=cfg["category_pages"];rotation=load(d/"collector_rotation.json",{})
        page=min(pages,key=lambda u:rotation.get(u,""))
        html,status=request(session,page,policy);checks.append({"url":page,"status":status})
        if html:
            rotation[page]=stamp
            found=discover(html,page);checks[-1]["discovered"]=len(found)
            for x in found:
                current=state.setdefault(x["url"],dict(x,first_seen=stamp,status="discovered_unverified"))
                current.update(x,last_catalogue_observed=stamp)
            save(d/"collector_rotation.json",rotation)
            for x in sorted(state.values(),key=lambda x:(x.get("last_attempt",""),x["url"]))[:cfg.get("max_detail_checks",3)]:
                html,status=request(session,x["url"],policy);x["last_attempt"]=now()
                checks.append({"url":x["url"],"status":status})
                if status in ("http_401","http_403","http_429","request_error","http_502","http_503","http_504"):break
                if html:
                    parsed=parse(html,x["url"])
                    if parsed:x.update(parsed,last_observed=now());checks[-1]["status"]=parsed["status"]
                    else:checks[-1]["status"]="parse_unverified"
    save(d/"collector_candidates.json",state);save(d/"collector_checks.json",{"at":stamp,"checks":checks,"policy_available":allowed})
    md=["# Paberrahade sõltumatu andmekogumise piloot","","Kandidaadid, mitte kinnitatud müügid. Ühtegi kirjet ei impordita automaatselt ajaloolisse hinnaregistrisse.","",f"Kandidaate: {len(state)}; robotipoliitika loetav: {allowed}.","","| Lot | Pick | Hind EUR | Staatus |","|---|---|---:|---|"]
    for x in state.values():md.append(f"| [{x.get('lot_id','—')}]({x['url']}) | {x.get('pick','—')} | {x.get('price',x.get('catalogue_price','—'))} | {x['status']}; {x.get('catalogue_evidence','—')} |")
    md+=["","## Viimased päringud",""]+[f"- [{c['status']}]({c['url']})" for c in checks]
    (d/"COLLECTOR.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
