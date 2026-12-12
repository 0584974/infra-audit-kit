"""Extract conservative, source-labelled auction fields; unknowns remain unknown."""
import csv
import json
import re
import subprocess
from pathlib import Path
from runner import BASE, CONFIG, official_notices
import requests

FIELDS = {
    'address': r'(?:aadress(?:il)?|asukohaga|asukoht)\s*[:–-]?\s*([^.;\n]{5,180})',
    'cadastral': r'(\d{5}:\d{3}:\d{4})',
    'area': r'(?:pindala|üldpind|eluruumi pind)\s*[:–-]?\s*(\d[\d ,.]*\s*(?:m²|m2|ha))',
    'price': r'(?:alghind|alghinnaga)\s*[:–-]?\s*(\d[\d ,.]*\s*(?:eurot|EUR|€))',
    'deposit': r'tagatisraha\s*[:–-]?\s*(\d[\d ,.]*\s*(?:eurot|EUR|€))',
    'end': r'(?:enampakkumine lõpeb|enampakkumise lõpp|pakkumiste lõpp)\s*[:–-]?\s*([^.;]{5,100})',
    'ownership': r'(\d+/\d+\s*(?:mõttelist osa|mõtteline osa))',
}
def extract(record):
    text = record.get('notice_text','')
    out = {k:record.get(k,'') for k in ('title','url','source','date','key')}
    for name, pattern in FIELDS.items():
        matches = list(dict.fromkeys(m.strip() for m in re.findall(pattern,text,re.I)))
        out[name] = '; '.join(matches) if matches else ''
    types = re.findall(r'\b(?:korteriomand|elamu|garaaž|maatükk|kirik|klooster|äriruum|hoonestamata kinnistu)\w*\b',text,re.I)
    out['type'] = '; '.join(dict.fromkeys(t.lower() for t in types))
    out['status'] = 'XML: väljad automaatselt eraldatud' if text and any(out[k] for k in FIELDS) else 'detailid kinnitamata'
    return out

def table(rows):
    def cell(v): return str(v or '—').replace('|','/').replace('\n',' ')
    lines=['| Teade | Objekt | Aadress | Katastritunnus | Pindala | Alghind | Tagatis | Oksjoni lõpp | Omand | Staatus |',
           '|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        lines.append('| '+' | '.join(cell(v) for v in [f"[{r['title']}]({r['url']})",r['type'],r['address'],r['cadastral'],r['area'],r['price'],r['deposit'],r['end'],r['ownership'],r['status']])+' |')
    return '\n'.join(lines)+'\n\n— = allikast automaatselt tuvastamata; kontrolli enne pakkumist. Aktiivsus ei ole eraldi kinnitatud.\n'

def main():
    report=json.loads((BASE/'report.json').read_text())
    rows=[extract(r) for r in report.get('new',[])]
    (BASE/'property-details.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    with (BASE/'property-details.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(extract({})))
        writer.writeheader()
        writer.writerows(rows)
    (BASE/'property-summary.md').write_text(table(rows))
    # Backfill issue 30 from the same official XML feeds, not the JS detail pages.
    try:
        issue=json.loads(subprocess.check_output(['gh','issue','view','30','--json','body,comments'],text=True))
        if any('<!-- property-enrichment-v1 -->' in c['body'] for c in issue['comments']): return
        ids=set(re.findall(r'teade (\d+)',issue['body']))
        found={}
        with requests.Session() as session:
            session.headers['User-Agent']='PublicPropertyRadar/1.0'
            for source in CONFIG['riigioksjonid']['sources']:
                if source['kind']!='official_notices': continue
                try:
                    records,_=official_notices(session,source)
                    for record in records:
                        number=record.get('key','').rsplit(':',1)[-1]
                        if number in ids: found[number]=extract(record)
                except Exception as exc:
                    print('Backfill source failed:',source['id'],str(exc)[:150])
        if found:
            body='<!-- property-enrichment-v1 -->\n### Objektide detailanalüüs\n\n'+table(list(found.values()))+'\nPuuduvad teated: '+(', '.join(sorted(ids-found.keys())) or 'puuduvad')
            subprocess.run(['gh','issue','comment','30','--body',body],check=True)
    except Exception as exc:
        print('Backfill pending:',str(exc)[:200])

if __name__=='__main__': main()
