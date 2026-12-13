#!/usr/bin/env python3
"""Independent real-estate and public-document radars; no anti-bot circumvention."""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.robotparser
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
from pathlib import Path
import requests
from bs4 import BeautifulSoup

BASE=Path(__file__).resolve().parent
CONFIG=json.loads((BASE/'config.json').read_text(encoding='utf-8'))

def clean(v):
    return re.sub(r'\s+',' ',str(v or '')).strip()

def tagname(t):
    return t.rsplit('}',1)[-1].lower()

def urlkey(link):
    link=clean(link)
    if not link.startswith(('https://','http://')):
        return ''
    u=urllib.parse.urlsplit(link)
    if u.hostname not in ('news.google.com','www.bing.com','bing.com'):
        q=[(k,v) for k,v in urllib.parse.parse_qsl(u.query) if not k.startswith('utm_') and k not in ('gclid','fbclid')]
        return urllib.parse.urlunsplit((u.scheme,u.netloc.lower(),u.path.rstrip('/') or '/',urllib.parse.urlencode(q),''))
    return link

def fetch(session,url):
    last=None
    for attempt in range(2):
        try:
            r=session.get(url,timeout=(9,20),headers={'Accept':'application/rss+xml, application/xml, text/html, */*'})
            r.raise_for_status()
            if any(x in r.text[:2000].casefold() for x in ('anubis','kontrollime, et sa ei ole bott','captcha challenge','please enable javascript to view this page')):
                raise RuntimeError('anti-bot challenge / JavaScript-only page')
            return r
        except (requests.RequestException,RuntimeError) as e:
            last=e
            if attempt==0:time.sleep(1)
    raise RuntimeError(str(last)[:350])

def item(title,link,src,detail='',date=''):
    return {'title':clean(title)[:210],'url':urlkey(link),'source':src,'detail':clean(detail)[:220],'date':clean(date)[:40]}

NOISE_DOMAINS=("wikipedia.org","tripadvisor.com","tripadvisor.co.uk","merriam-webster.com","dictionary.com","britannica.com","instagram.com","mlb.com","baseball-reference.com","espn.com","vocabulary.com","thefreedictionary.com","cambridge.org")
def noise_host(link):
    host=(urllib.parse.urlsplit(link).hostname or '').lower()
    return any(host==d or host.endswith('.'+d) for d in NOISE_DOMAINS)
def quarantine_old(radar,seen,quarantine):
    if radar not in ("kinnisvara","kloostrid","kirikud"):return
    sources={s["id"]:s for s in CONFIG[radar]["sources"]}
    for key,rec in list(seen.items()):
        s=sources.get(rec.get("source"),{})
        host=(urllib.parse.urlsplit(key).hostname or '').lower()
        reason=None
        if noise_host(key):reason="known_irrelevant_host"
        elif s.get("allowed_domains") and host and not any(host==d or host.endswith("."+d) for d in s["allowed_domains"]):reason="outside_source_allowlist"
        if reason:quarantine[key]=dict(rec,quarantine_reason=reason);del seen[key]

def relevant_link(source, link, text):
    """Reject generic/noise results; no proof of listing from RSS alone."""
    u=urllib.parse.urlsplit(link)
    host=(u.hostname or '').lower()
    if not host or u.scheme not in ('http','https') or noise_host(link):return False
    if source.get('listing_only'):
        if not source.get('allowed_domains'):return False
        if not any(host==d or host.endswith('.'+d) for d in source['allowed_domains']):return False
        if not u.path or u.path=='/':return False
        if not re.search(r'\d|(?:listing|property|immobile|inmueble|for-sale|for_sale|annonce|vente|müü)',u.path,re.I):return False
    return True

def rss(session,source):
    query=source['query']
    if source.get('service')=='google_news':
        url='https://news.google.com/rss/search?'+urllib.parse.urlencode({'q':query,'hl':'en-US','gl':'US','ceid':'US:en'})
    else:
        url='https://www.bing.com/search?'+urllib.parse.urlencode({'format':'rss','q':query})
    response=fetch(session,url)
    root=ET.fromstring(response.content)
    elements=root.findall('.//item')
    if tagname(root.tag)!='rss' and not elements:raise ValueError('Not RSS: '+str(root.tag))
    out=[]
    for e in elements:
        title=e.findtext('title') or ''
        link=e.findtext('link') or ''
        allowed=source.get('allowed_domains',[])
        if allowed:
            host=(urllib.parse.urlsplit(link).hostname or '').lower()
            if not any(host==domain or host.endswith('.'+domain) for domain in allowed):
                continue
        detail=BeautifulSoup(e.findtext('description') or '','html.parser').get_text(' ',strip=True)
        text=title+' '+detail
        if source.get('require') and not re.search(source['require'],text,re.I):continue
        if source.get('exclude') and re.search(source['exclude'],text,re.I):continue
        if not relevant_link(source,link,text):continue
        out.append(item(title,link,source['id'],detail,e.findtext('pubDate') or ''))
    return out,{'result_count':len(out),'feed_items':len(elements)}

def property_page(session,source):
    response=fetch(session,source['url'])
    soup=BeautifulSoup(response.text,'html.parser')
    links={}
    for anchor in soup.select('a[href]'):
        link=urllib.parse.urljoin(response.url,anchor.get('href',''))
        host=urllib.parse.urlsplit(link).hostname or ''
        if not (host==source['host'] or host.endswith('.'+source['host'])):continue
        path=urllib.parse.urlsplit(link).path
        if not re.search(source['path_regex'],path,re.I):continue
        title=clean(anchor.get_text(' ',strip=True) or anchor.get('title'))
        if len(title)<12:
            parent=anchor.find_parent(['article','li','div'])
            if parent:title=clean(parent.get_text(' ',strip=True))[:150]
        if source.get('require') and not re.search(source['require'],title+' '+path,re.I):continue
        record=item(title or path.rsplit('/',1)[-1].replace('_',' '),link,source['id'])
        if record['url']:links[record['url']]=record
    if not links:
        forms=soup.select('form[action]')
        recognized_empty=source.get('allow_empty',False) and any('SearchResults' in form.get('action','') for form in forms)
        if recognized_empty:
            return [],{'result_count':0,'valid_empty_search':True}
        raise ValueError('HTML fetched; no listing links matched expected structure')
    return list(links.values())[:150],{'result_count':len(links)}

def maru_pdr(session,source):
    base='https://adr.envir.ee'
    results={}
    hits=0
    for query in source['queries']:
        for offset in (0,50,100):
            args=urllib.parse.urlencode({'orgId':'71','title':query,'limit':50,'offset':offset})
            d=fetch(session,base+'/api/v1/documents.json?'+args).json()
            if not isinstance(d,dict) or not isinstance(d.get('data'),list) or 'recordsFiltered' not in d:
                raise ValueError('Unexpected PDR API response')
            hits+=1
            for row in d['data']:
                title=clean(row.get('title') or row.get('name'))
                full=title+' '+json.dumps(row,ensure_ascii=False)
                if source.get('require') and not re.search(source['require'],full,re.I):continue
                docid=row.get('id') or row.get('guid') or row.get('documentId')
                if not docid:continue
                rec=item(title or 'Dokument',base+'/et/document.html?id='+str(docid),source['id'],
                         row.get('regCode') or row.get('registrationNumber'),row.get('regDate'))
                results[rec['url']]=rec
            if offset+50>=int(d['recordsFiltered']):break
            if offset==100:raise ValueError('PDR search over 150 records; tighten query')
    if hits==0:raise ValueError('PDR returned no results')
    return list(results.values())[:150],{'result_count':len(results),'queries':hits}

def official_notices(session,source):
    results={}
    for daysback in range(source.get('lookback_days',3)):
        day=dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=daysback)
        url=f"https://www.ametlikudteadaanded.ee/ee/-/{source['category']}/{source.get('subcategory','-')}/{day.year}/{day.month:02d}/{day.day:02d}/xml"
        response=fetch(session,url)
        root=ET.fromstring(response.content)
        if tagname(root.tag) in ('html','body'):
            raise ValueError('HTML returned instead of XML')
        nodes=[e for e in root.iter() if tagname(e.tag) in ('teadaanne','teade','item','announcement')]
        if not nodes and daysback==0 and len(list(root)) and 'tead' not in tagname(root.tag):
            raise ValueError('Unknown official notices XML schema: '+tagname(root.tag))
        for e in nodes:
            text=clean(' '.join(t.strip() for t in e.itertext() if t and t.strip()))
            if not text:
                continue
            if source.get('require') and not re.search(source['require'],text,re.I):
                continue
            fields={tagname(x.tag):clean(x.text) for x in e.iter() if x.text and x.text.strip()}
            number=next((fields[k] for k in ('teatenumber','teate_number','number','id','nr') if k in fields),'')
            title=next((fields[k] for k in ('pealkiri','title','nimetus') if k in fields),text[:130])
            link=next((fields[k] for k in ('url','link','uri','veebiaadress') if k in fields),'')
            if not link.startswith('http'):
                link=url
            tail=link.rstrip('/').rsplit('/',1)[-1]
            if tail.isdigit() and len(tail)>=6:
                number=tail
            if title==text[:130] or re.match(r'^[0-9]+[ ]+[0-9]+',title):
                title=source.get('subcategory','enampakkumine').replace('-',' ').capitalize()
                title+=' - teade '+(number or day.isoformat())
            rec=item(title,link,source['id'],number+' '+text[:160],day.isoformat())
            key=source['id']+':'+(number or hashlib.sha256(text.encode()).hexdigest()[:20])
            rec['key']=key
            rec['notice_text']=text
            results[key]=rec
    return list(results.values())[:150],{'result_count':len(results)}

def book_registry(session,source):
    root=BASE.parents[1]/"book_market_radar"/"data"
    state=json.loads((root/"state.json").read_text(encoding="utf-8"))
    health=json.loads((root/"source_health.json").read_text(encoding="utf-8"))
    now=dt.datetime.now(dt.timezone.utc)
    eligible=set()
    for r in health.get("results",[]):
        stamp=r.get("last_success")
        if not stamp or r.get("mode") not in ("known_items","direct_category_and_known_items","pilot_direct_category_and_items"):continue
        try:age=(now-dt.datetime.fromisoformat(stamp.replace("Z","+00:00"))).total_seconds()/3600
        except ValueError:continue
        if 0<=age<=source.get("max_age_hours",36):eligible.add(r["id"])
    if not eligible:raise ValueError("No fresh verified book collector source")
    out=[]
    for r in state.values():
        if r.get("source") not in eligible or r.get("status") not in ("listed_subject_to_prior_sale","discovered_unverified"):continue
        if not r.get("url") or not r.get("title"):continue
        if re.search(r"single.leaf|loose.leaf|printed.leaf|facsimil|faksimil|print.on.demand",r["title"],re.I):continue
        rec=item(r["title"],r["url"],source["id"],str(r.get("price") or "")+" "+str(r.get("currency") or ""))
        if rec["url"]:out.append(rec)
    return out,{"result_count":len(out),"fresh_collector_sources":sorted(eligible),"registry_read_only":True}


def maru_sale_links(html,base,now):
    soup=BeautifulSoup(html,'html.parser')
    if 'hetkel käimasolevad enampakkumised' not in clean(soup.get_text(' ',strip=True)).casefold():
        raise ValueError('Missing active-auction heading')
    out={}
    for a in soup.select('a[href]'):
        u=urllib.parse.urlsplit(urllib.parse.urljoin(base,a['href']))
        if u.scheme!='https' or u.netloc!='maamyyk.maaruum.ee' or u.path!='/index.php':continue
        q=urllib.parse.parse_qs(u.query)
        if not re.fullmatch(r'\d+',q.get('e_id',[''])[0]):continue
        label=clean(a.get_text(' ',strip=True))
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}',label):continue
        end=dt.datetime.strptime(label,'%d.%m.%Y %H:%M').replace(tzinfo=ZoneInfo('Europe/Tallinn'))
        if end>now:out[urllib.parse.urlunsplit((u.scheme,u.netloc,u.path,u.query,''))]=end
    return out

def maru_sale_objects(html,source_id,deadline):
    soup=BeautifulSoup(html,'html.parser')
    out={}
    for a in soup.select('a[href]'):
        u=urllib.parse.urlsplit(a['href'])
        if u.scheme!='https' or u.netloc!='riigimaaoksjon.ee' or not re.fullmatch(r'/public/auction/\d+/object/\d+/?',u.path):continue
        title=clean(a.get_text(' ',strip=True))
        if not title:continue
        link=urllib.parse.urlunsplit((u.scheme,u.netloc,u.path,'',''))
        rec=item(title,link,source_id,'MaRu avalik müügiloend; alghind eraldi kontrollida',deadline.isoformat())
        out[rec['url']]=rec
    if not out:raise ValueError('No object links on active auction page')
    return out

def maru_active_sales(session,source):
    base='https://maamyyk.maaruum.ee/'
    robots=session.get(base+'robots.txt',timeout=(9,20),allow_redirects=False)
    rp=urllib.robotparser.RobotFileParser()
    if robots.status_code==200:rp.parse(robots.text.splitlines())
    elif robots.status_code!=404:raise RuntimeError('Robots policy unavailable: '+str(robots.status_code))
    agent=session.headers.get('User-Agent','PublicPropertyRadar/1.0')
    def get(url):
        if robots.status_code==200 and not rp.can_fetch(agent,url):raise RuntimeError('Robots policy disallows auction page')
        time.sleep(max(2,(rp.crawl_delay(agent) or rp.crawl_delay('*') or 0)))
        response=session.get(url,timeout=(9,20),allow_redirects=False)
        if response.status_code!=200:raise RuntimeError('Auction page HTTP '+str(response.status_code))
        return response.text
    html=get(base)
    links=maru_sale_links(html,base,dt.datetime.now(dt.timezone.utc))
    if not links:
        if not re.search(r'(hetkel (?:käimasolevaid )?enampakkumisi (?:ei ole|pole)|müügiobjekte on kokku\s+0\b)',clean(BeautifulSoup(html,'html.parser').get_text(' ',strip=True)),re.I):
            raise ValueError('No recognized active auction links; empty state unconfirmed')
        return [],{'result_count':0,'valid_empty_search':True}
    if len(links)>12:raise ValueError('Unexpected number of active auctions; review required')
    out={}
    for url,end in links.items():out.update(maru_sale_objects(get(url),source['id'],end))
    return list(out.values()),{'result_count':len(out),'active_auctions':len(links),'official_index':base}

HANDLERS={'maru_active_sales':maru_active_sales,'book_registry':book_registry,'rss':rss,'property_page':property_page,'maru_pdr':maru_pdr,'official_notices':official_notices}

def run(radar,session,before):
    now=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    results=[]
    new=[]
    alerts=[]
    seen=dict(before.get('seen',{}))
    quarantine=dict(before.get('quarantined',{}))
    quarantine_old(radar,seen,quarantine)
    old_health=before.get('source_health',{})
    baselined=set(before.get('baselined_sources',[])) | {k for k,v in old_health.items() if v=='verified'} | {v.get('source') for v in seen.values() if isinstance(v,dict)}
    health={}
    for src in CONFIG[radar]['sources']:
        sid=src['id']
        try:
            records,detail=HANDLERS[src['kind']](session,src)
            health[sid]='verified'
            count=0
            for rec in records:
                key=rec.get('key') or rec.get('url')
                if not key or key in quarantine:continue
                count+=1
                if sid in baselined and key not in seen:
                    new.append(rec)
                seen[key]={'title':rec['title'],'last_seen':now,'source':sid}
            baselined.add(sid)
            results.append({'source':sid,'status':'verified','records':count,**detail,'evidence_status':'relevant_candidates' if count else ('no_relevant_feed_results' if src['kind']=='rss' else 'parsed_empty')})
        except Exception as e:
            health[sid]='failed'
            results.append({'source':sid,'status':'failed','error':f'{type(e).__name__}: {e}'[:300]})
            if before.get('initialized') and old_health.get(sid)!='failed':
                alerts.append({'source':sid,'error':str(e)[:200]})
    overall=('verified' if all(x['status']=='verified' for x in results) else
             'partial_verified' if any(x['status']=='verified' for x in results) else 'failed')
    if before.get('initialized') and overall=='failed' and before.get('overall_health')!='failed':
        alerts.append({'source':'all','error':'All external sources failed'})
    if len(seen)>2500:
        seen=dict(sorted(seen.items(),key=lambda x:x[1].get('last_seen',''),reverse=True)[:2500])
    state={'initialized':True,'last_checked_utc':now,'overall_health':overall,'source_health':health,'baselined_sources':sorted(x for x in baselined if x),'seen':seen,'quarantined':quarantine,'source_evidence':{x['source']:x for x in results}}
    report={'radar':radar,'title':CONFIG[radar]['title'],'time_utc':now,
            'overall_health':overall,'source_checks':results,
            'new_count':len(new),'new':new,'health_alerts':alerts,
            'first_run':not before.get('initialized',False)}
    return report,state

def main():
    radar=sys.argv[1] if len(sys.argv)>1 else ''
    if radar=='--self-test':
        seen={'https://en.wikipedia.org/wiki/Katerini':{'source':'katerini_greece_bing'},'https://www.spitogatos.gr/en/property/123':{'source':'katerini_greece_bing'},'https://www.visitgreece.gr/':{'source':'katerini_greece_bing'}}
        q={};quarantine_old('kinnisvara',seen,q)
        assert len(q)==2 and len(seen)==1
        assert not relevant_link({},'https://en.wikipedia.org/wiki/Katerini','Katerini')
        assert relevant_link({'listing_only':True,'allowed_domains':['spitogatos.gr']},'https://www.spitogatos.gr/en/property/123','sale')
        base='https://maamyyk.maaruum.ee/'
        sample='<h2>Hetkel käimasolevad enampakkumised:</h2><a href="index.php?e_id=495&amp;lang_id=1">09.02.2027 10:00</a><a href="https://other.invalid/index.php?e_id=1">09.02.2027 10:00</a>'
        links=maru_sale_links(sample,base,dt.datetime(2026,12,13,tzinfo=dt.timezone.utc))
        assert len(links)==1
        assert not maru_sale_links(sample,base,dt.datetime(2027,3,1,tzinfo=dt.timezone.utc))
        objects=maru_sale_objects('<a href="https://riigimaaoksjon.ee/public/auction/1/object/2">Põltsamaa</a><a href="https://riigimaaoksjon.ee/">avaleht</a>','test',next(iter(links.values())))
        assert len(objects)==1 and next(iter(objects.values()))['title']=='Põltsamaa'
        print('Radar quality self-test passed');return 0
    if radar not in CONFIG:
        print('Valid radars: '+', '.join(CONFIG),file=sys.stderr)
        return 2
    path=BASE/'state'/(radar+'.json')
    path.parent.mkdir(exist_ok=True)
    before=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    session=requests.Session()
    session.headers.update({'User-Agent':'PublicPropertyRadar/1.0','Accept-Language':'et,en;q=0.8'})
    report,state=run(radar,session,before)
    (BASE/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    path.write_text(json.dumps(state,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='new'},ensure_ascii=False,indent=2))
    print('NEW ITEMS',len(report['new']))
    summary=os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary,'a',encoding='utf-8') as f:
            f.write('## '+report['title']+'\n\n')
            f.write(f"Coverage: {report['overall_health']}; new records: {report['new_count']}\n\n")
            for src in report['source_checks']:
                f.write(f"- {src['source']}: {src['status']}, {src.get('records',src.get('error'))}\n")
    return 2 if report['overall_health']=='failed' else 0

if __name__=='__main__':sys.exit(main())
