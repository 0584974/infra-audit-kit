# Maaritsa maareformi registriradar

Käivitub GitHub Actionsis iga tööpäev kell 07:10 UTC (talvel Eesti aja järgi 09:10; suvel 10:10).

**Põhikontroll:** Maa- ja Ruumiameti PDR-i avaliku API reaalpäring; töötavaks lugemiseks peab leidma kontrollkirje `6-8/25/4159-5`. Otsingud kasutavad `Kiriku tee 5`, `Maaritsa` ja `6-8/25/4159` ning filtreerivad välja samanimelised kinnistud teistes omavalitsustes.

**Kanepi vald:** registri kiirotsing tagastab Anubise robotikaitse. Skript ei ürita CAPTCHA-st või juurdepääsutõkkest mööduda ning märgib kanali `blocked_antibot`. Seetõttu on otsejälgimise katvus **osaline**. Menetluse võtmesündmus — Maa- ja Ruumiameti ametlik pöördumine Kanepi vallale — peab üldjuhul olema leitav ka MaRu enda väljamineva kirjana, kuigi registris avaldamise viivitus ja pealkirjade eripärad võivad põhjustada avastamislünki.

Iga kontrolli tulemus salvestatakse GitHub Actions artefakti `maaritsa-kontrollraport`; `state.json` salvestab kontrollkanalite terviseseisundi ja nähtud avalike dokumentide URL-id. Kui tekib uus kinnitatud dokument või kanalite kontrolliseisund muutub, avatakse GitHub Issues teavitus. Kui MaRu enda kontrollviidet ei leita, läheb töövoog veaseisundisse.

**Allikas:** [Maa- ja Ruumiameti dokumendiregister](https://adr.envir.ee/). See GitHub Actionsi radar täiendab, mitte ei asenda ChatGPT automaatikat (mis saab kontrollida ka ühendatud Gmaili).

Vastutustundlikult: ei sisalda Gmaili mandaate, ei kogu AK-dokumentide tekste ega ürita robotikaitset ületada.
