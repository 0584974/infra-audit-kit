from auction_lifecycle import lifecycle, self_test as auction_self_test
#!/usr/bin/env python3
"""Public catalogue monitoring. A missing page never proves a sale."""
import argparse,datetime,json,re,time,unicodedata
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
def parse_money_token(raw):
    """Recognize plain and explicitly grouped amounts; reject ambiguous punctuation."""
    raw=raw.strip().replace("\u00a0"," ").replace("\u202f"," ")
    if re.fullmatch(r"\d+(?:[.,]\d{2})?",raw):return Decimal(raw.replace(",","."))
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{2})?",raw):return Decimal(raw.replace(",",""))
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{2})?",raw):return Decimal(raw.replace(".","").replace(",","."))
    if re.fullmatch(r"\d{1,3}(?: \d{3})+(?:[.,]\d{2})?",raw):return Decimal(raw.replace(" ","").replace(",","."))
    return None
def parse_lrb(html,url):
    soup=BeautifulSoup(html,"html.parser")
    h=soup.find("h1")
    if not h:return None
    t=soup.get_text(" ",strip=True)
    # Price must occur in the listing before the seller contact section.
    main=t.split("Bookseller's contact details")[0].split("Contact bookseller")[0]
    # Prefer the explicitly labelled native price, not a parenthesized FX estimate.
    native=set(re.findall(r"\b(EUR|CHF|GBP|USD)\s*([0-9]+(?:[.,\u00a0\u202f ]\d+)*)(?![\d.,])",main))
    euros=set(re.findall(r"€\s*([0-9]+(?:[.,\u00a0\u202f ]\d+)*)(?![\d.,])",main))
    if not re.search(r"Add to cart|Ajouter au panier",main,re.I):return None
    if len(native)==1:
        currency,amount=next(iter(native));price=parse_money_token(amount)
    elif not native and len(euros)==1:
        currency="EUR";price=parse_money_token(next(iter(euros)))
    else:return None
    if price is None or not price.is_finite() or price<=0:return None
    return {"price":str(price),"currency":currency,"price_type":"asking","status":"listed_subject_to_prior_sale","evidence":"direct_http_listing",**lrb_metadata(soup,url)}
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
def category_links(html,url,topic=None):
    soup=BeautifulSoup(html,"html.parser")
    found={}
    for a in soup.select("h4 a[href]"):
        target=urljoin(url,a["href"])
        title=a.get_text(" ",strip=True)
        if urlparse(target).netloc!=urlparse(url).netloc or not re.fullmatch(r"/book/[^/]+/[^/]+",urlparse(target).path):continue
        normalized=unicodedata.normalize("NFKD",title).encode("ascii","ignore").decode().lower()
        if not re.search(r"trappe|rance|cisterci|citeaux|monast|benedict|benoit|francis|fratrum minorum|dominic|praedicator|carthus|chartreu|birgitt|ursulin|missal|missel|breviari|breviaire|procession|psalter|antiphon|graduale|rituale|rituel|caeremon|caerimon|ceremonial|constitution|regula|regle|concion|sermon|aquinat|aquin|cassian|kempis|bonaventur|durand",normalized):continue
        found[target]={"source":"livre-rare-book","url":target,"title":title,"year":None,"price":None,"currency":None,"price_type":"asking","status":"discovered_unverified","evidence":"category_link","discovery_topic":topic,"discovery_page":url}
    return list(found.values())
def forum_links(html,url,topic=None):
    soup=BeautifulSoup(html,"html.parser")
    found={}
    for a in soup.select("h2 a[href], h3 a[href], a[href]"):
        target=urljoin(url,a["href"])
        u=urlparse(target)
        if u.scheme!="https" or u.netloc!=urlparse(url).netloc or not re.fullmatch(r"/item/[a-zA-Z0-9_-]+\.html",u.path):continue
        title=a.get_text(" ",strip=True)
        if not title or title.lower() in ("full description","image","order","inquire"):continue
        # Keep the observed query: query-free item URLs are not verified.
        target=u._replace(fragment="").geturl()
        found[u.path]={"source":"dealer-antiquariaat-forum","url":target,"title":title,"year":None,"price":None,"currency":None,"price_type":"asking","status":"discovered_unverified","evidence":"category_link","discovery_topic":topic,"discovery_page":url}
    return list(found.values())[:30]
def antique_links(html,url,topic=None):
    soup=BeautifulSoup(html,"html.parser")
    found={}
    for a in soup.select("a[href]"):
        target=urljoin(url,a["href"]);u=urlparse(target)
        if u.scheme!="https" or u.hostname!=urlparse(url).hostname or not re.fullmatch(r"/books/[a-zA-Z0-9_-]+",u.path):continue
        title=" ".join(a.get_text(" ",strip=True).split())
        title=re.sub(r"^View\s*→\s*","",title)
        title=re.sub(r"\s*(?:US\$|€|EUR|GBP|£)\s*[\d,.]+(?:\s*View\s*→)?$","",title).strip()
        normalized=unicodedata.normalize("NFKD",title).encode("ascii","ignore").decode().lower()
        if len(title)<8 or not re.search(r"missal|missel|breviari|breviaire|antiphon|graduale|procession|monast|benedict|cisterci|carthus|chartreu|trappe|aquin|francis|praedicator|dominic|theologi|biblia|bible|bijbel|piibel|rituale|patrum|regula|barbancon|psalter",normalized):continue
        if re.search(r"facsimil|faksimil|reprint|single leaf|loose leaf|print.on.demand",normalized):continue
        target=u._replace(query="",fragment="").geturl()
        found[target]={"source":"antiquechapters","url":target,"title":title,"year":None,"price":None,"currency":None,"price_type":"asking","status":"discovered_unverified","evidence":"category_link","discovery_topic":topic,"discovery_page":url}
    return list(found.values())[:30]
def parse_quaritch(html,url):
    soup=BeautifulSoup(html,"html.parser")
    if not soup.find("h1"):return None
    t=soup.get_text(" ",strip=True)
    main=t.split("You may also be interested in:")[0]
    native=main.split("Approximately:",1)[0]
    prices=set()
    for raw in re.findall(r"£\s*([0-9][0-9,]*(?:\.\d{2})?)(?![\d.,])",native):
        p=parse_money_token(raw)
        if p is not None and p>0:prices.add(p)
    if len(prices)!=1:return None
    status="listed_subject_to_prior_sale" if re.search(r"\bAdd to basket\b",main,re.I) else "availability_unknown"
    return {"price":str(prices.pop()),"currency":"GBP","price_type":"asking","status":status,"evidence":"direct_http_listing"}

def inlibris_links(html,url,topic=None):
    soup=BeautifulSoup(html,"html.parser");out={}
    for a in soup.select("a[href]"):
        target=urljoin(url,a["href"]);u=urlparse(target)
        if u.scheme!="https" or u.hostname!="inlibris.com" or not re.fullmatch(r"/item/bn\d+/?",u.path):continue
        title=" ".join(a.get_text(" ",strip=True).split()).split("€",1)[0].strip()
        n=unicodedata.normalize("NFKD",title).encode("ascii","ignore").decode().lower()
        if not re.search(r"aquin|augustin|benedict|cisterci|carthus|dominic|francis|praedicator|breviari|missal|missel|sermon|regula|biblia|bible|psalter|procession|monast|canones poenitentiales|moriendi|modus confitendi|antoninus florentinus",n):continue
        if re.search(r"einzelblatt|single.leaf|facsimil|faksimil|fragment|print.on.demand",n):continue
        if len(title)<8:continue
        target=u._replace(query="",fragment="").geturl()
        out[target]={"source":"dealer-inlibris","url":target,"title":title,"year":None,"price":None,"currency":None,"price_type":"asking","status":"discovered_unverified","evidence":"category_link","discovery_topic":topic,"discovery_page":url}
    return list(out.values())[:20]
def parse_inlibris(html,url):
    soup=BeautifulSoup(html,"html.parser");h=soup.find("h1")
    if not h:return None
    t=soup.get_text(" ",strip=True)
    main=t.split("Related",1)[0].split("Login",1)[0]
    if not re.search(r"\bAdd to cart\b",main,re.I):return None
    prices=set()
    for raw in re.findall(r"€\s*([0-9][0-9,]*(?:\.\d{2})?)(?![\d.,])",main):
        p=parse_money_token(raw)
        if p is not None and p>0:prices.add(p)
    if len(prices)!=1:return None
    return {"price":str(prices.pop()),"currency":"EUR","price_type":"asking","status":"listed_subject_to_prior_sale","evidence":"direct_http_listing"}
def parse_forum(html,url):
    soup=BeautifulSoup(html,"html.parser")
    t=soup.get_text(" ",strip=True)
    if re.search(r"item has been removed|item is no longer available",t,re.I):return {"status":"availability_unknown","evidence":"direct_http_removed_notice"}
    if not re.search(r"\bOrder\b",t,re.I) or not re.search(r"\bInquire\b",t,re.I):return None
    # Ignore cart zero and refuse ambiguous multiple positive prices.
    prices=set()
    for raw in re.findall(r"€\s*([0-9]+(?:[.,\u00a0\u202f ]\d+)*)(?![\d.,])",t):
        p=parse_money_token(raw)
        if p is None:return None
        if p.is_finite() and p>0:prices.add(p)
    if len(prices)!=1:return None
    h=soup.find("h2") or soup.find("h1")
    return {"price":str(prices.pop()),"currency":"EUR","price_type":"asking","status":"listed_subject_to_prior_sale","evidence":"direct_http_listing",**({"listing_heading":h.get_text(" ",strip=True)} if h else {})}
def pick_items(rows,limit):
    # Reserve some capacity for previously observed listings; prioritize older-print candidates
    # only among the discovery queue, never treat a guessed year as confirmed.
    def key(r):
        y=r.get("year") or r.get("year_candidate")
        return (0 if isinstance(y,int) and y<1701 else 1 if y is None else 2,r.get("last_attempt",""),r["url"])
    new=sorted([r for r in rows if not r.get("last_attempt")],key=key)
    old=sorted([r for r in rows if r.get("last_attempt")],key=lambda r:(r["last_attempt"],r["url"]))
    reserved=min(len(old),max(1,limit//3)) if limit else 0
    selected=new[:max(0,limit-reserved)]+old[:reserved]
    used={r["url"] for r in selected}
    return selected+[r for r in new+old if r["url"] not in used][:limit-len(selected)]
def lrb_metadata(soup,url):
    h=soup.find("h1")
    if not h:return {}
    t=soup.get_text(" ",strip=True)
    ref=re.search(r"\bReference\s*:\s*([A-Za-z0-9._/-]+)",t,re.I)
    path_ref=urlparse(url).path.rsplit("/",1)[-1]
    result={}
    if ref and ref.group(1)==path_ref:result["seller_ref"]=path_ref
    author=h.get_text(" ",strip=True).strip("\u200e\u200f")
    if author and author.upper() not in ("NN","ANONYME","ANONYMOUS"):result["listing_author"]=author
    # Only examine opening imprint text between PDF and Reference.
    # A single plausible year there is a candidate, not an authenticated publication date.
    tail=h.find_next(string=lambda x:x and x.strip()=="PDF")
    if tail:
        head=t.split("PDF",1)[-1].split("Reference :",1)[0].strip("\u200e\u200f ")[:140]
        ys=set(re.findall(r"(?<!\d)(?:14|15|16|17|18|19|20)\d{2}(?!\d)",head))
        if len(ys)==1:
            y=int(next(iter(ys)))
            if 1450<=y<=datetime.date.today().year:
                result["year_candidate"]=y
                result["year_candidate_basis"]="opening_imprint_text_unverified"
    return result
def change(old,new):
    def canonical_price(r):
        try:return Decimal(str(r.get("price"))) if r.get("price") is not None else None
        except Exception:return r.get("price")
    return canonical_price(old)!=canonical_price(new) or any(old.get(k)!=new.get(k) for k in ("currency","price_type","status"))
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
        auction_self_test()
        assert parse_lrb("<h1>Author</h1><p>€350.00</p><p>Add to cart</p>","")["price"]=="350.00"
        assert parse_lrb("<h1>Author</h1><p>€350.00 €450.00 Add to cart</p>","") is None
        assert change({"price":"100","currency":"EUR"},{"price":"100","currency":"USD"})
        assert not change({"price":"100"},{"price":"100.00","last_checked":"new"})
        assert change({"price":"100","price_type":"asking"},{"price":"100","price_type":"current_bid"})
        assert len(category_links('<h4><a href="/book/1/2">La Trappe</a></h4>',"https://www.livre-rare-book.com/t"))==1
        assert parse_lrb("<h1>Book</h1><p>CHF1,500.00 (€1618.82)</p><p>Add to cart</p>","")["currency"]=="CHF"
        assert len(category_links('<h4><a href="/book/1/2">Caeremoniale Fratrum Minorum</a></h4>',"https://www.livre-rare-book.com/t","liturgia"))==1
        assert len(antique_links('<a href="/books/missale-1722">View → Missale Romanum 1722 €399.00</a><a href="/books/modern">Modern novel</a><a href="https://elsewhere.test/books/missale">Missale Romanum</a>',"https://antiquechapters.com/books"))==1
        assert parse_quaritch("<h1>Book</h1><p>£1,550</p><p>Approximately: US $2076</p><button>Add to basket</button>","")["price"]=="1550"
        assert parse_quaritch("<h1>Book</h1><p>£750</p><a>Make an enquiry</a>","")["status"]=="availability_unknown"
        assert parse_quaritch("<h1>Book</h1><p>£750 £950</p>","") is None
        assert len(inlibris_links('<a href="/item/bn123/">Thomas Aquinas, Summa contra gentiles € 1000.00</a><a href="/item/bn124/">Modern novel</a>',"https://inlibris.com/shop/"))==1
        assert parse_inlibris("<h1>Rare work</h1><p>€ 3,500.00$3,770.00</p><button>Add to cart</button>","")["price"]=="3500.00"
        assert parse_inlibris("<h1>Rare work</h1><p>€ 1000.00</p><button>Inquire</button>","") is None
        assert parse_forum("<h2>Rare book</h2><p>€ 0</p><p>€ 1,450</p><button>Order</button><button>Inquire</button>","")["price"]=="1450"
        assert parse_forum("<p>€ 12 € 15 Order Inquire</p>","") is None
        assert parse_forum("<h2>This item has been removed from our website</h2>","")["status"]=="availability_unknown"
        assert len(forum_links('<h2><a href="/item/book_1.html?c=abc">Rare work</a></h2><a href="/item/book_1.html">Full description</a><a href="https://elsewhere.test/item/a.html">Other</a>',"https://www.forumrarebooks.com/category/religion_devotion.html"))==1
        meta=lrb_metadata(BeautifulSoup('<h1>Author</h1><a>PDF</a><p>Paris, Printer 1596 200pp.</p><p>Reference : ABC123</p>',"html.parser"),"https://www.livre-rare-book.com/book/1/ABC123")
        assert meta["year_candidate"]==1596 and meta["seller_ref"]=="ABC123"
        assert len(pick_items([{"url":"a"},{"url":"b","last_attempt":"2025-01-01"}],2))==2
        assert parse_money_token("1.450,00")==Decimal("1450")
        assert parse_money_token("1,50")==Decimal("1.50")
        assert parse_money_token("1,4,50") is None
        assert parse_money_token("1 450,00")==Decimal("1450")
        assert parse_lrb("<h1>Author</h1><p>€1.450,00</p><p>Add to cart</p>","")["price"]=="1450.00"
        assert parse_forum("<p>€ 1,50 Order Inquire</p>","")["price"]=="1.50"
        print("Market radar self-test passed");return
    config=load(ROOT/"sources.json",{});seeds=load(ROOT/"seeds.json",[])
    out=ROOT/"data";out.mkdir(exist_ok=True)
    state=load(out/"state.json",{});events=load(out/"events.json",[]);checks={}
    def observe(row,stamp):
        key=row["url"];old=state.get(key);new=dict(old or {},**row)
        new["first_seen"]=old["first_seen"] if old else stamp
        new["last_observed"]=stamp
        if old is None or change(old,new):
            events.append({"url":key,"at":stamp,"event":"first_seen" if old is None else "observed_change","before":{k:old.get(k) for k in ("price","currency","price_type","status")} if old else None,"after":{k:new.get(k) for k in ("price","currency","price_type","status")}})
        state[key]=new
    for row in seeds:
        previous=state.get(row["url"])
        if previous is None or row.get("seed_revision",0)>previous.get("seed_revision",0):
            observe(row,row["observed_date"])
    session=requests.Session();session.headers.update({"User-Agent":UA,"Accept-Language":"en"})
    robots={};blocked=set()
    page_attempts=load(out/"category_attempts.json",{})
    if not a.offline:
        deadline=time.monotonic()+config.get("max_request_budget_seconds",720)
        errors={}
        def guarded(url):
            host=urlparse(url).netloc
            if time.monotonic()>deadline:return None,"run_time_budget_exhausted"
            if errors.get(host,0)>=config.get("max_consecutive_request_errors",3):return None,"host_error_cooldown"
            html,status=request(session,url,robots,blocked)
            if status=="request_error" or status in ("http_502","http_503","http_504"):errors[host]=errors.get(host,0)+1
            elif status=="http_200":errors[host]=0
            return html,status
        allowed={s["id"] for s in config["sources"] if s["mode"] in ("known_items","direct_category_and_known_items","pilot_direct_category_and_items")}
        pages=[p for p in config["category_pages"] if p["source"] in allowed]
        fixed=[p for p in pages if p.get("always_check") and not p.get("pilot")]
        rotating=sorted([p for p in pages if not p.get("always_check") and not p.get("pilot")],key=lambda p:(page_attempts.get(p["url"],""),not p.get("priority_discovery",False),p["url"]))
        pilots=sorted([p for p in pages if p.get("pilot")],key=lambda p:(page_attempts.get(p["url"],""),p["url"]))
        antique_pages=[p for p in pilots if p.get("adapter")=="antique"]
        inlibris_pages=[p for p in pilots if p.get("adapter")=="inlibris"]
        other_pilots=[p for p in pilots if p.get("adapter") not in ("antique","inlibris")]
        selected=inlibris_pages[:1]+antique_pages[:1]+other_pilots[:config.get("max_pilot_category_pages",1)]+fixed+rotating[:config.get("max_rotating_category_pages",4)]
        for page in selected:
            page_attempts[page["url"]]=utc()
            html,status=guarded(page["url"]);checks[page["url"]]={"status":status,"at":utc()}
            if html:
                found=(forum_links if page.get("adapter")=="forum" else antique_links if page.get("adapter")=="antique" else inlibris_links if page.get("adapter")=="inlibris" else category_links)(html,page["url"],page.get("topic"));checks[page["url"]]["candidate_links"]=len(found)
                if not found:checks[page["url"]]["status"]="parse_unverified"
                for row in found:
                    duplicate=any(x.get("source")==row["source"] and urlparse(x["url"]).path==urlparse(row["url"]).path for x in state.values()) if row["source"]=="dealer-antiquariaat-forum" else row["url"] in state
                    if not duplicate:observe(row,utc())
        candidates=[r for r in state.values() if r["source"]=="livre-rare-book" and r["source"] in allowed]
        antique_items=pick_items([r for r in state.values() if r["source"]=="antiquechapters" and r["source"] in allowed],3)
        pilot_items=pick_items([r for r in state.values() if r["source"]=="dealer-antiquariaat-forum" and r["source"] in allowed],config.get("max_pilot_item_checks",3))
        quaritch_items=pick_items([r for r in state.values() if r["source"]=="dealer-bernard-quaritch" and r["source"] in allowed],3)
        inlibris_items=pick_items([r for r in state.values() if r["source"]=="dealer-inlibris" and r["source"] in allowed],2)
        for row in inlibris_items+quaritch_items+antique_items+pilot_items+pick_items(candidates,config.get("max_item_checks",20)):
            url=row["url"];html,status=guarded(url)
            state[url]["last_attempt"]=utc();checks[url]={"status":status,"at":utc()}
            if html:
                parsed=(parse_lrb if row["source"]=="livre-rare-book" else parse_forum if row["source"]=="dealer-antiquariaat-forum" else parse_quaritch if row["source"]=="dealer-bernard-quaritch" else parse_inlibris if row["source"]=="dealer-inlibris" else parse_dealer)(html,url)
                if parsed:
                    observe(dict(url=url,**parsed),utc());checks[url]["status"]="parsed" if parsed.get("price") else "availability_unknown"
                else:checks[url]["status"]="parse_unverified"
    now=datetime.datetime.now(datetime.timezone.utc)
    auction_rows=[]
    for row in state.values():
        if row.get("price_type") not in ("current_bid","hammer") and not row.get("ends_at"):continue
        row["auction_lifecycle"]=lifecycle(row,now)
        auction_rows.append(row)
    save(out/"auction_lifecycle.json",auction_rows)
    save(out/"category_attempts.json",page_attempts)
    save(out/"state.json",state);save(out/"events.json",events);save(out/"checks.json",checks)
    md=["# Vanaraamatute turuseire","","Hinnaliik eristab müüja pakkumisi, oksjoni hetkepakkumisi ja kinnitatud lõpphindu. Viimane vaadeldud hind võib olla aegunud. HTTP viga ei tähenda müüki. Kategooria leide ei ole bibliograafiliselt kinnitatud.","","| Teos | Aasta | Viimane hind | Hinnaliik | Staatus | Viimati vaadeldud |","|---|---:|---|---|---|---|"]
    for row in sorted(state.values(),key=lambda r:(r.get("year") or 9999,r["title"])):
        title=row["title"].replace("|","/")
        price=f"{row['price']} {row['currency']}" if row.get("price") else "—"
        md.append(f"| [{title}]({row['url']}) | {row.get('year') or '—'} | {price} | {row['price_type']} | {row['status']} | {row['last_observed']} |")
    md+=["","## Oksjonite elutsükkel (viimase vaatluse põhjal)","","| Teos | Lõpptähtaeg | Seis |","|---|---|---|"]
    for row in sorted(auction_rows,key=lambda r:r.get("ends_at") or "~"):
        md.append(f"| [{row['title'].replace(chr(124),chr(47))}]({row['url']}) | {row.get('ends_at') or '—'} | {row['auction_lifecycle']} |")
    md+=["","## Allikad","","| Allikas | Režiim |","|---|---|"]
    for s in config["sources"]:md.append(f"| [{s['id']}]({s['url']}) | {s['mode']} |")
    md+=["","## Viimase käivituse kontrollid",""]
    for url,c in checks.items():md.append(f"- [{c['status']}]({url})")
    (out/"MARKET.md").write_text("\n".join(md)+"\n",encoding="utf-8")
if __name__=="__main__":main()
