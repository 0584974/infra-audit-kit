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
        detail=BeautifulSoup(e.findtext('description') or '','html.parser').get_text(' ',strip=True)
        text=title+' '+detail
        if source.get('require') and not re.search(source['require'],text,re.I):continue
        if source.get('exclude') and re.search(source['exclude'],text,re.I):continue
        out.append(item(title,link,source['id'],detail,e.findtext('pubDate') or ''))
    return out,{'result_count':len(out),'feed_items':len(elements)}

def property_page(session,source):
    response=fetch(session,source['url'])
    soup=BeautifulSoup(response.text,'html.parser')
    links={}
    for anchor in soup.select('a[href]'):
        link=urllib.parse.urljoin(response.url,anchor.get('href',''))
        host=urllib.parse.urlsplit(link).hostname or ''
        if source['host'] not in host:continue
        path=urllib.parse.urlsplit(link).path
        if not re.search(source['path_regex'],path,re.I):continue
        title=clean(anchor.get_text(' ',strip=True) or anchor.get('title'))
        if len(title)<12:
            parent=anchor.find_parent(['article','li','div'])
            if parent:title=clean(parent.get_text(' ',strip=True))[:150]
        if source.get('require') and not re.search(source['require'],title+' '+path,re.I):continue
        record=item(title or path.rsplit('/',1)[-1].replace('_',' '),link,source['id'])
        if record['url']:links[record['url']]=record
    if not links:raise ValueError('HTML fetched; no listing links matched expected structure')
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
            results[key]=rec
    return list(results.values())[:150],{'result_count':len(results)}

HANDLERS={'rss':rss,'property_page':property_page,'maru_pdr':maru_pdr,'official_notices':official_notices}

def run(radar,session,before):
    now=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    results=[]
    new=[]
    alerts=[]
    seen=dict(before.get('seen',{}))
    old_health=before.get('source_health',{})
    health={}
    for src in CONFIG[radar]['sources']:
        sid=src['id']
        try:
            records,detail=HANDLERS[src['kind']](session,src)
            health[sid]='verified'
            count=0
            for rec in records:
                key=rec.get('key') or rec.get('url')
                if not key:continue
                count+=1
                if before.get('initialized') and old_health.get(sid)=='verified' and key not in seen:
                    new.append(rec)
                seen[key]={'title':rec['title'],'last_seen':now,'source':sid}
            results.append({'source':sid,'status':'verified','records':count,**detail})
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
    state={'initialized':True,'last_checked_utc':now,'overall_health':overall,'source_health':health,'seen':seen}
    report={'radar':radar,'title':CONFIG[radar]['title'],'time_utc':now,
            'overall_health':overall,'source_checks':results,
            'new_count':len(new),'new':new[:20],'health_alerts':alerts,
            'first_run':not before.get('initialized',False)}
    return report,state

def main():
    radar=sys.argv[1] if len(sys.argv)>1 else ''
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
,link)
                if match and not number:number=match.group(1)
                title=source.get('subcategory','enampakkumine').replace('-',' ').capitalize()
                title+=' – teade '+(number or day.isoformat())
            rec=item(title,link,source['id'],number+' '+text[:160],day.isoformat())
            key=source['id']+':'+(number or hashlib.sha256(text.encode()).hexdigest()[:20])
            rec['key']=key
            results[key]=rec
    return list(results.values())[:150],{'result_count':len(results)}

HANDLERS={'rss':rss,'property_page':property_page,'maru_pdr':maru_pdr,'official_notices':official_notices}

def run(radar,session,before):
    now=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    results=[]
    new=[]
    alerts=[]
    seen=dict(before.get('seen',{}))
    old_health=before.get('source_health',{})
    health={}
    for src in CONFIG[radar]['sources']:
        sid=src['id']
        try:
            records,detail=HANDLERS[src['kind']](session,src)
            health[sid]='verified'
            count=0
            for rec in records:
                key=rec.get('key') or rec.get('url')
                if not key:continue
                count+=1
                if before.get('initialized') and old_health.get(sid)=='verified' and key not in seen:
                    new.append(rec)
                seen[key]={'title':rec['title'],'last_seen':now,'source':sid}
            results.append({'source':sid,'status':'verified','records':count,**detail})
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
    state={'initialized':True,'last_checked_utc':now,'overall_health':overall,'source_health':health,'seen':seen}
    report={'radar':radar,'title':CONFIG[radar]['title'],'time_utc':now,
            'overall_health':overall,'source_checks':results,
            'new_count':len(new),'new':new[:20],'health_alerts':alerts,
            'first_run':not before.get('initialized',False)}
    return report,state

def main():
    radar=sys.argv[1] if len(sys.argv)>1 else ''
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
