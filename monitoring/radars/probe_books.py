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
