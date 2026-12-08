#!/usr/bin/env python3
import urllib.parse, xml.etree.ElementTree as ET, requests
q=[
'"Thomas Aquinas" "1496" auction',
'"Thomas Aquinas" "Summa Theologiae" Catawiki 1496',
'"Missale Romanum" Drouot auction 1700',
'"Breviarium Rigense" 1513 for sale',
'site:abebooks.com "Thomas Aquinas" "1496"',
]
s=requests.Session()
s.headers.update({'User-Agent':'BibliothecaAntiquaCoverageProbe/1.0'})
for term in q:
    try:
        u='https://www.bing.com/search?'+urllib.parse.urlencode({'q':term,'format':'rss'})
        r=s.get(u,timeout=12);r.raise_for_status()
        root=ET.fromstring(r.content)
        hits=[((e.findtext('title') or '')[:110],(e.findtext('link') or '')[:130]) for e in root.findall('.//item')]
        print('BING',term,'total',len(hits),hits[:6],flush=True)
    except Exception as e:print('BING ERROR',term,str(e)[:160],flush=True)
pages=[
'https://www.antiquariat.de/',
'https://www.booklooker.de/',
'https://www.maremagnum.com/',
'https://www.zvab.com/servlet/SearchResults?tn=Missale+Romanum&yrl=1450&yrh=1800',
'https://www.biblio.com/search.php?keytitle=missale+romanum',
'https://www.ebay.de/sch/i.html?_nkw=missale+romanum+1700',
'https://www.invaluable.com/',
'https://www.christies.com/',
'https://auctionet.com/en',
]
for u in pages:
    try:
        r=s.get(u,timeout=12)
        print('PAGE',r.status_code,len(r.content),r.url[:110],u,flush=True)
    except Exception as e:print('PAGE ERROR',u,str(e)[:120],flush=True)

from bs4 import BeautifulSoup
for u in [
  'https://www.zvab.com/servlet/SearchResults?tn=Missale+Romanum&yrl=1450&yrh=1800',
  'https://www.zvab.com/servlet/SearchResults?an=Thomas+Aquinas&yrl=1450&yrh=1500',
  'https://www.zvab.com/servlet/SearchResults?tn=Breviarium+Monasticum&yrl=1450&yrh=1800',
  'https://www.booklooker.de/B%C3%BCcher/Angebote?autor=Thomas+Aquinas',
  'https://www.antiquariat.de/',
]:
    try:
        r=s.get(u,timeout=18);r.raise_for_status()
        soup=BeautifulSoup(r.text,'html.parser')
        matches=[a for a in soup.select('a[href]') if 'bookdetails' in a.get('href','').lower() or '/bd' in a.get('href','').lower() or '/buecher/' in a.get('href','').lower()]
        print('HTML',u,'matches',len(matches),'titles',[(a.get_text(' ',strip=True)[:85],a.get('href','')[:140],a.parent.get_text(' ',strip=True)[:110]) for a in matches[:5]],flush=True)
        for form in soup.select('form')[:3]:
            print('FORM',u,form.get('action'),[(inp.get('name'),inp.get('value','')[:40]) for inp in form.select('input[name]')[:15]],flush=True)
    except Exception as e:print('HTML ERROR',u,str(e)[:160],flush=True)
