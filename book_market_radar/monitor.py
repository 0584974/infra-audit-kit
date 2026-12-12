#!/usr/bin/env python3
"""Public catalogue monitoring. A missing page never proves a sale."""
import argparse,datetime,json,re,time
from pathlib import Path
from urllib.parse import urlparse,urljoin
from urllib.robotparser import RobotFileParser
from decimal import Decimal
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).parent
UA="BookMarketResearch/1.0"
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def load(p,default):return json.loads(p.read_text()) if p.exists() else default
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+"\n")
def parse_lrb(html,url):
    soup=BeautifulSoup(html,"html.parser")
    h=soup.find("h1")
    if not h:return None
    t=soup.get_text(" ",strip=True)
    # Price must occur in the listing before the seller contact section.
    main=t.split("Bookseller's contact details")[0].split("Contact bookseller")[0]
    prices=set(re.findall(r"€\s*(\d+(?:[.,]\d{2})?)\b",main))
    if len(prices)!=1 or not re.search(r"Add to cart|Ajouter au panier",main,re.I):return None
    return {"price":str(Decimal(next(iter(prices)).replace(",","."))),"currency":"EUR","price_type":"asking","status":"listed_subject_to_prior_sale","evidence":"direct_http_listing"}
def parse_dealer(html,url):
    s=BeautifulSoup(html,"html.parser")
    h=s.find("h1")
    if not h:return None
    for tag in s.select('script[type="application/ld+json"]'):
        try:d=json.loads(tag.string or tag.get_text())
        except (ValueError,TypeError):continue
        queue=d if isinstance(d,list) else [d]
        while queue:
            v=queue.pop()
            if not isinstance(v,dict):continue
            if isinstance(v.get("@graph"),list):queue.extend(v["@graph"])
            if v.get("@type")!="Product":continue
            offers=v.get("offers",[])
            offers=offers if isinstance(offers,list) else [offers]
            if len(offers)!=1 or not isinstance(offers[0],dict):continue
            o=offers[0]
            if not all(o.get(k) for k in ("price","priceCurrency","availability")):continue
            currency=o["priceCurrency"]
            if currency not in ("EUR","USD","GBP","CHF"):continue
            try:p=Decimal(str(o["price"]))
            except Exception:continue
            if not p.is_finite() or p<=0:continue
            availability=o["availability"].rsplit("/",1)[-1]
            status={"InStock":"listed_subject_to_prior_sale","OutOfStock":"not_listed_as_in_stock","SoldOut":"not_listed_as_in_stock"}.get(availability,"availability_unknown")
            return {"price":str(p),"currency":currency,"price_type":"asking","status":status,"evidence":"direct_http_structured_listing"}
    return None
def category_links(html,url):
    soup=BeautifulSoup(html,"html.parser")
    found={}
    for a in soup.select("h4 a[href]"):
        target=urljoin(url,a["href"])
        title=a.get_text(" ",strip=True)
        if urlparse(target).netloc!=urlparse(url).netloc or not re.fullmatch(r"/book/[^/]+/[^/]+",urlparse(target).path):continue
        if not re.search(r"trappe|ranc[ée]|cisterci|monastique",title,re.I):continue
        found[target]={"source":"livre-rare-book","url":target,"title":title,"year":None,"price":None,"currency":None,"price_type":"asking","status":"discovered_unverified","evidence":"category_link"}
    return list(found.values())
def change(old,new):
    return any(old.get(k)!=new.get(k) for k in ("price","currency","price_type","status"))
def request(session,url,robots,blocked):
    u=urlparse(url);host=u.netloc;origin=f"{u.scheme}://{host}"
    if u.scheme!="https" or host in blocked:return None,"host_unavailable"
    if origin not in robots:
        try:
            r=session.get(origin+"/robots.txt",timeout=15,allow_redirects=False)
            if r.status_code==404:robots[origin]=True
            elif r.status_code==200:
                rp=RobotFileParser();rp.parse(r.text.splitlines());robots[origin]=rp
            else:robots[origin]=False
        except requests.RequestException:robots[origin]=False
    policy=robots[origin]
    if policy is False or (policy is not True and not policy.can_fetch(UA,url)):return None,"robots_unavailable_or_disallowed"
    delay=2
    if policy is not True:
        delay=max(delay,policy.crawl_delay(UA) or policy.crawl_delay("*") or 0)
    if delay>30:return None,"crawl_delay_exceeds_budget"
    time.sleep(delay)
    try:r=session.get(url,timeout=20,allow_redirects=False)
    except requests.RequestException:return None,"request_error"
    if r.status_code in (401,403,429):blocked.add(host)
    if r.status_code!=200:return None,"http_"+str(r.status_code)
    return r.text,"http_200"
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--offline",action="store_true");a=p.parse_args()
    if a.self_test:
        assert parse_lrb("<h1>Author</h1><p>€350.00</p><p>Add to cart</p>","")["price"]=="350.00"
        assert parse_lrb("<h1>Author</h1><p>€350.00 €450.00 Add to cart</p>","") is None
        assert change({"price":"100","currency":"EUR"},{"price":"100","currency":"USD"})
        assert not change({"price":"100"},{"price":"100","last_checked":"new"})
        assert len(category_links('<h4><a href="/book/1/2">La Trappe</a></h4>',"https://www.livre-rare-book.com/t"))==1
        print("Market radar self-test passed");return
    config=load(ROOT/"sources.json",{});seeds=load(ROOT/"seeds.json",[])
    out=ROOT/"data";out.mkdir(exist_ok=True)
    state=load(out/"state.json",{});events=load(out/"events.json",[]);checks={}
    def observe(row,stamp):
        key=row["url"];old=state.get(key);new=dict(old or {},**row)
        new["first_seen"]=old["first_seen"] if old else stamp
        new["last_observed"]=stamp
        if old is None or change(old,new):
            events.append({"url":key,"at":stamp,"event":"first_seen" if old is None else "observed_change","before":{k:old.get(k) for k in ("price","currency","status")} if old else None,"after":{k:new.get(k) for k in ("price","currency","status")}})
        state[key]=new
    for row in seeds:
        previous=state.get(row["url"])
        if previous is None or row.get("seed_revision",0)>previous.get("seed_revision",0):
            observe(row,row["observed_date"])
    session=requests.Session();session.headers.update({"User-Agent":UA,"Accept-Language":"en"})
    robots={};blocked=set()
    if not a.offline:
        for page in config["category_pages"]:
            html,status=request(session,page["url"],robots,blocked);checks[page["url"]]={"status":status,"at":utc()}
            if html:
                found=category_links(html,page["url"]);checks[page["url"]]["candidate_links"]=len(found)
                if not found:checks[page["url"]]["status"]="parse_unverified"
                for row in found:
                    if row["url"] not in state:observe(row,utc())
        candidates=[r for r in state.values() if r["source"] in ("livre-rare-book","antiquechapters")]
        candidates.sort(key=lambda r:r.get("last_attempt",""))
        for row in candidates[:12]:
            url=row["url"];html,status=request(session,url,robots,blocked)
            state[url]["last_attempt"]=utc();checks[url]={"status":status,"at":utc()}
            if html:
                parsed=(parse_lrb if row["source"]=="livre-rare-book" else parse_dealer)(html,url)
                if parsed:observe(dict(url=url,**parsed),utc());checks[url]["status"]="parsed"
                else:checks[url]["status"]="parse_unverified"
    save(out/"state.json",state);save(out/"events.json",events);save(out/"checks.json",checks)
    md=["# Vanaraamatute turuseire","","Hinnaliik eristab müüja pakkumisi, oksjoni hetkepakkumisi ja kinnitatud lõpphindu. Viimane vaadeldud hind võib olla aegunud. HTTP viga ei tähenda müüki. Kategooria leide ei ole bibliograafiliselt kinnitatud.","","| Teos | Aasta | Viimane hind | Hinnaliik | Staatus | Viimati vaadeldud |","|---|---:|---|---|---|---|"]
    for row in sorted(state.values(),key=lambda r:(r.get("year") or 9999,r["title"])):
        title=row["title"].replace("|","/")
        price=f"{row['price']} {row['currency']}" if row.get("price") else "—"
        md.append(f"| [{title}]({row['url']}) | {row.get('year') or '—'} | {price} | {row['price_type']} | {row['status']} | {row['last_observed']} |")
    md+=["","## Allikad","","| Allikas | Režiim |","|---|---|"]
    for s in config["sources"]:md.append(f"| [{s['id']}]({s['url']}) | {s['mode']} |")
    md+=["","## Viimase käivituse kontrollid",""]
    for url,c in checks.items():md.append(f"- [{c['status']}]({url})")
    (out/"MARKET.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
