#!/usr/bin/env python3
"""Public job-board monitor. Read-only collection; no applications or personal data."""
import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from html.parser import HTMLParser
from concurrent.futures import ThreadPoolExecutor

BASE = Path(__file__).resolve().parent
UTC = dt.timezone.utc

class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)
    def handle_starttag(self, tag, attrs):
        if tag in ('p','br','li','div','h1','h2','h3','tr'): self.parts.append('\n')

def clean(value):
    p = Text()
    p.feed(html.unescape(str(value or '')))
    return re.sub(r'\s+', ' ', ' '.join(p.parts)).strip()

def read_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)+'\n', encoding='utf-8')

def get_json(url):
    request = urllib.request.Request(url, headers={'User-Agent':'JobRadar/1.0 (public job listing monitor)', 'Accept':'application/json'})
    with urllib.request.urlopen(request, timeout=16) as response:
        return json.load(response)

def stable_url(url):
    u = urllib.parse.urlsplit(str(url or ''))
    return urllib.parse.urlunsplit((u.scheme,u.netloc.lower(),u.path.rstrip('/'),'','')) if u.scheme=='https' and u.hostname and u.path.strip('/') else ''

def joined(*values):
    return '; '.join(str(v) for v in values if v)

def normalize(source, raw):
    provider = source['provider']
    if provider == 'ashby':
        if raw.get('isListed') is False: return None
        locations = joined(raw.get('location'), *[d.get('location') for d in raw.get('secondaryLocations',[]) if isinstance(d,dict)])
        desc = clean(raw.get('descriptionPlain') or raw.get('descriptionHtml'))
        work = raw.get('workplaceType') or ('Remote' if raw.get('isRemote') else '')
        compensation = raw.get('compensation') or {}
        pay = clean(compensation.get('compensationTierSummary') or compensation.get('scrapeableCompensationSalarySummary'))
        if not pay:
            pay = joined(*[x.get('title') for x in compensation.get('compensationTiers',[]) if isinstance(x,dict)])
        url = raw.get('jobUrl') or raw.get('applyUrl')
        date, date_kind = raw.get('publishedAt'), 'published'
        title = raw.get('title')
        employment = raw.get('employmentType')
    elif provider == 'greenhouse':
        locations = (raw.get('location') or {}).get('name','')
        desc = clean(raw.get('content'))
        work = ''
        pay = ''
        url = raw.get('absolute_url')
        date, date_kind = raw.get('updated_at'), 'updated_not_publication'
        title, employment = raw.get('title'), ''
    elif provider == 'workable':
        locations = joined(raw.get('city'),raw.get('state'),raw.get('country'))
        desc = clean(raw.get('description'))
        work = raw.get('workplace_type') or ('Remote' if raw.get('telecommuting') else '')
        pay = ''
        url = raw.get('shortlink') or raw.get('application_url') or raw.get('url')
        date, date_kind = raw.get('published_on'),'published'
        title = raw.get('title')
        employment = raw.get('employment_type')
    elif provider == 'lever':
        cat = raw.get('categories') or {}
        locations = joined(cat.get('location'), *cat.get('allLocations',[]))
        desc = clean(joined(raw.get('descriptionPlain') or raw.get('description'), *[d.get('content') for d in raw.get('lists',[]) if isinstance(d,dict)]))
        work = raw.get('workplaceType')
        pay = clean(raw.get('salaryDescriptionPlain'))
        if not pay and raw.get('salaryRange'):
            pay = json.dumps(raw['salaryRange'],ensure_ascii=False)
        url = raw.get('hostedUrl')
        date, date_kind = None, 'unknown'
        title, employment = raw.get('text'),cat.get('commitment')
    else:
        raise ValueError(f'Unsupported provider: {provider}')
    url = stable_url(url)
    if not title or not url: return None
    return dict(company=source['name'],source=source['name'],title=clean(title),url=url,location=clean(locations),workplace=clean(work),employment=clean(employment),date=date or '',date_kind=date_kind,description=desc,pay=pay, active_evidence='published employer board')

ROLE = re.compile(r'\b(?:dba|dbre|database|data[- ](?:engineer|platform|warehouse|architect|infrastructure)|dwh|etl|devops|sre|site reliability|cloud(?:ops| operations| infrastructure| engineer| architect| platform| security)|platform(?:s)?(?: software)? (?:engineer|architect)|infrastructure|systems? (?:engineer|admin|architect)|linux|unix|network(?:ing)? (?:engineer|admin|architect|security)|netzwerk|datenbank|systemadministrator|süsteemiadministraator|võrguadministraator|andmeinsener|pilveinsener|it[- ]system)\b',re.I)
JUNIOR = re.compile(r'\b(?:junior|intern(?:ship)?|graduate|trainee|praktikant|werkstudent|apprentice)\b',re.I)
SENIOR = re.compile(r'\b(?:senior|staff|principal|lead|architect|expert|sr\.?)\b',re.I)
EE = re.compile(r'\b(?:estonia|tallinn|tartu|eesti|estland)\b',re.I)
CH = re.compile(r'\b(?:switzerland|schweiz|suisse|zürich|zurich|zug|lausanne|bern|basel|luzern|lucerne|winterthur|aargau|geneva|genève|st\. gallen|st gallen|lugano)\b',re.I)
EU = re.compile(r'\b(?:european union|europe|eu|emea|worldwide|global|anywhere)\b',re.I)
REMOTE = re.compile(r'\b(?:remote|home[- ]office|telecommut\w*|kaugtöö|fern(?:arbeit)?)\b',re.I)
HYBRID = re.compile(r'\bhybrid\b|hübriid',re.I)
ONSITE = re.compile(r'on[-_ ]?site|office[- ]based|vor ort',re.I)
COUNTRY_RESTRICTED = re.compile(r'(?:must (?:be based|reside|live)|permanent residence|only (?:in|within)|remote (?:only )?within|wohnhaft|wohnsitz).{0,80}(?:switzerland|schweiz|united states|usa|united kingdom|uk|germany|deutschland|spain|france|poland|netherlands|portugal)',re.I)
SIGNALS = {
    'on_call':r'\b(?:on[- ]call|pagerduty|opsgenie|pikett|rufbereitschaft|valvekohustus)\b',
    'sla_incident':r'\b(?:sla|incident response|incident management|24/7|production support|incident escalation)\b',
    'client_contact':r'\b(?:customer[- ]facing|external customers|client[- ]facing|customers directly|kundensupport|kundenkontakt)\b',
    'office_presence':r'\b(?:office days|days (?:per week )?in (?:the )?office|in[- ]office|onsite|on-site|office presence)\b',
    'language_german':r'\b(?:german|deutsch)\b.{0,45}\b(?:required|fluent|native|c1|c2|b2|verhandlungssicher|muttersprache)\b',
    'language_english':r'\b(?:english|englisch)\b'
}
PAY = re.compile(r'(?:€|EUR|CHF|USD|\$|£|GBP)\s*\d[\d., ]{1,15}(?:[kK])?(?:\s*[-–—~to]+\s*(?:€|EUR|CHF|USD|\$|£|GBP)?\s*\d[\d., ]{1,15}[kK]?)?(?:\s*(?:per (?:month|year|annum|hour)|/month|/year|/hr|p\.a\.|monthly|annually|bruto|gross|a year|a month))?|\d[\d., ]{1,15}[kK]?\s*(?:€|EUR|CHF)\b',re.I)
DEADLINE = re.compile(r'(?:(?:application|apply(?:ing)?|kandideerimise|bewerbung)\s*(?:deadline|by|tähtaeg|bis)|closing date)\s*[:\-]?\s*[^.;]{3,48}',re.I)

def qualify(row):
    title, loc, work, desc = (row[k] for k in ('title','location','workplace','description'))
    if not ROLE.search(title) or JUNIOR.search(title) or re.search(r'\b(?:product (?:lead|manager)|sales|marketing|recruiter|business development)\b',title,re.I): return None
    geographic = []
    place = joined(loc,work)
    remote = bool(REMOTE.search(place))
    hybrid = bool(HYBRID.search(place))
    if ONSITE.search(work): remote = False
    if EE.search(loc):
        geographic.append('EE')
    if CH.search(loc) and (hybrid or remote):
        geographic.append('CH')
    elif CH.search(loc):
        geographic.append('CH-onsite-or-unknown')
    if remote and EU.search(loc) and not COUNTRY_RESTRICTED.search(desc):
        geographic.append('EU-remote-eligibility-unconfirmed' if not EE.search(loc) else 'EU-remote-EE-listed')
    if remote and not geographic and re.search(r'\b(?:remote|anywhere|worldwide)\b',loc,re.I):
        geographic.append('remote-location-unconfirmed')
    if not geographic: return None
    if not row['workplace']:
        row['workplace'] = 'Remote (location label)' if remote else 'Hybrid (location label)' if hybrid else 'Unknown'
    row['regions'] = geographic
    row['remote_eligibility'] = ('Estonia listed; hiring arrangement unconfirmed' if EE.search(loc) and remote else
                                 'EU/EMEA remote label; country eligibility unconfirmed' if remote and EU.search(loc) else
                                 'Swiss local employment/remote scope requires verification' if CH.search(loc) else 'Not established')
    flags = {}
    for key, pattern in SIGNALS.items():
        match = re.search(pattern, desc, re.I)
        if match:
            start,end=max(0,match.start()-35),min(len(desc),match.end()+45)
            flags[key]=desc[start:end]
    restriction=COUNTRY_RESTRICTED.search(desc)
    if restriction: flags['residency_restriction']=restriction.group(0)
    row['flags']=flags
    row['compatibility']='Not established; check contractual hours, office presence, on-call, and local employment terms'
    deadline=DEADLINE.search(desc)
    row['deadline_evidence']=deadline.group(0) if deadline else ''
    if not row['pay']:
        match=next((m for m in PAY.finditer(desc) if re.search(r'\b(?:base salary|salary range|gross salary|annual salary|monthly salary|salary|brutopalk|gehalt|salär|remuneration|pay range)\b',desc[max(0,m.start()-70):m.start()],re.I) and re.search(r'\d\s*[kK]|\d[,. ]\d{3}|\d{4,}|per (?:month|year|annum|hour)|monthly|annually',m.group(0),re.I)),None)
        row['pay']=match.group(0).strip() if match else ''
        row['pay_kind']='description mention; currency/period/role applicability must be verified' if match else 'not published in board data'
    else:
        row['pay_kind']='employer board compensation; verify period/location and base vs total'
    score = 10 + (4 if SENIOR.search(title) else 0) + (4 if re.search(r'\b(?:DBA|DBRE|database|data platform|data engineer|dwh)\b',title,re.I) else 0)
    score += 4 if EE.search(loc) else 2 if CH.search(loc) else 0
    score += 3 if remote else 1 if hybrid else 0
    score += 1 if row['pay'] else 0
    score -= 2 if 'on_call' in flags else 0
    score -= 3 if 'residency_restriction' in flags and not CH.search(loc) else 0
    score -= 4 if 'remote-location-unconfirmed' in geographic else 0
    row['score']=score
    row.pop('description',None)
    return row

def fetch_source(source):
    board=urllib.parse.quote(source['board'],safe='')
    provider=source['provider']
    try:
        if provider=='ashby':
            payload=get_json(f'https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true')
            jobs=payload['jobs']
        elif provider=='greenhouse':
            payload=get_json(f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true')
            jobs=payload['jobs']
            if payload.get('meta',{}).get('total',len(jobs)) != len(jobs): raise ValueError('incomplete board response')
        elif provider=='workable':
            jobs=get_json(f'https://www.workable.com/api/accounts/{board}?details=true')['jobs']
        elif provider=='lever':
            host='api.eu.lever.co' if source.get('eu') else 'api.lever.co'
            jobs=[]
            for offset in range(0,2000,100):
                page=get_json(f'https://{host}/v0/postings/{board}?mode=json&skip={offset}&limit=100')
                if not isinstance(page,list): raise ValueError('unexpected Lever response')
                jobs+=page
                if len(page)<100: break
            else: raise ValueError('pagination limit; incomplete')
        else: raise ValueError('unknown provider')
        if not isinstance(jobs,list): raise ValueError('unexpected board schema')
        normalized=[normalize(source,j) for j in jobs]
        if jobs and not any(normalized): raise ValueError('no recognized job records; schema check required')
        qualified=[q for row in normalized if row is not None and (q:=qualify(row))]
        return {'source':source['name'],'status':'ok','board_jobs':len(jobs),'qualified':len(qualified)},qualified
    except Exception as e:
        return {'source':source['name'],'status':'failed','error':str(e)[:250]},[]

SIGNIFICANT=('title','location','workplace','pay','deadline_evidence','employment','regions')

def changes(old,row):
    fields=[k for k in SIGNIFICANT if old.get(k)!=row.get(k)]
    if set(old.get('flags',{})) != set(row.get('flags',{})): fields.append('risk_flags')
    return fields
def reconcile(previous,checks,rows,now):
    existing = previous.get('jobs',{})
    known=previous.get('source_health',{})
    events=[]
    health={}
    for s in checks:
        name=s['source']; old=known.get(name,{})
        failed=s['status']!='ok'
        count=(int(old.get('consecutive_failures',0))+1) if failed else 0
        health[name]=dict(s,consecutive_failures=count,last_success=old.get('last_success') if failed else now)
        if count==2: events.append({'type':'source_failure','source':name,'error':s.get('error','')})
        if not failed and old.get('consecutive_failures',0)>=2: events.append({'type':'source_recovered','source':name})
    successful={s['source'] for s in checks if s['status']=='ok'}
    first_success={s for s in successful if not known.get(s,{}).get('last_success')}
    current={x['url']:x for x in rows}
    merged=dict(existing)
    for key,row in current.items():
        old=existing.get(key)
        latest=dict(row,first_seen=old.get('first_seen',now) if old else now,last_seen=now,missing_count=0,status='listed')
        if not old and row['source'] not in first_success: events.append({'type':'new','job':latest})
        elif old and old.get('status')=='removed': events.append({'type':'relisted','job':latest})
        elif old and (fields:=changes(old,row)): events.append({'type':'changed','job':latest,'fields':fields})
        merged[key]=latest
    for key,old in existing.items():
        if key in current or old['source'] not in successful or old.get('status')=='removed': continue
        missing=old.get('missing_count',0)+1
        latest=dict(old,missing_count=missing,status='removed' if missing>=2 else 'not_seen_once')
        if missing==2: events.append({'type':'no_longer_matching_or_listed','job':latest})
        merged[key]=latest
    return {'checked_at':now,'source_health':health,'jobs':merged},events

def markdown(state, events):
    checks=state['source_health'].values()
    rows=sorted((r for r in state['jobs'].values() if r['status']=='listed' and state['source_health'].get(r['source'],{}).get('status')=='ok'), key=lambda r:(-r['score'],r['company'],r['title']))
    lines=['# IT job radar',f"UTC: {state['checked_at']}",'',f"Successful boards: {sum(c['status']=='ok' for c in checks)}/{len(state['source_health'])}; currently listed matching candidates on successfully read boards: {len(rows)}.",'','Qualification is a heuristic, not a confirmed suitable employment arrangement. Unknown is not no obligation.','']
    for region in ('EE','CH','EU-remote'):
        selected=[r for r in rows if any(x.startswith(region) for x in r['regions'])][:12]
        lines += [f'## {region}','']
        for r in selected:
            lines += [f"- [{r['company']} — {r['title']}]({r['url']}) | {r['location']} | {r['workplace']} | {r['pay'] or 'salary not published'} | flags: {', '.join(r['flags']) or 'none detected; unknown'}"]
        lines += ['']
    lines+=['## Sources','']+[f"- {s['source']}: {s['status']} ({s.get('board_jobs',s.get('error',''))})" for s in checks]
    lines+=['','## Changes','']+[f"- {e['type']}: {e.get('job',{}).get('title',e.get('source',''))}" for e in events]
    return '\n'.join(lines)+'\n'

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',type=Path,default=BASE/'sources.json')
    parser.add_argument('--data',type=Path,default=BASE/'data')
    args=parser.parse_args()
    config=read_json(args.config,{})
    sources=config['sources']
    if len({s['name'] for s in sources})!=len(sources): raise ValueError('duplicate source names')
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(fetch_source,sources))
    checks=[c for c,_ in results]
    rows=[row for _,rs in results for row in rs]
    old=read_json(args.data/'state.json',{})
    now=dt.datetime.now(UTC).isoformat()
    state,events=reconcile(old,checks,rows,now)
    write_json(args.data/'state.json',state)
    prior=read_json(args.data/'events.json',{}).get('events',[])
    write_json(args.data/'events.json',{'checked_at':now,'events':(prior+[dict(event,observed_at=now) for event in events])[-500:]})
    (args.data/'REPORT.md').write_text(markdown(state,events),encoding='utf-8')
    print(f"{sum(s['status']=='ok' for s in checks)}/{len(checks)} sources read; {len(rows)} matching candidates; {len(events)} changes.")
    return 0 if any(s['status']=='ok' for s in checks) else 2

if __name__=='__main__': sys.exit(main())
