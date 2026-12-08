# Viis avalikku kinnisvara- ja dokumendiradarit

Kõik viis töövoogu asuvad hoidlas 0584974/infra-audit-kit ja kasutavad mootorit monitoring/radars/runner.py ning seadistust monitoring/radars/config.json.

| Radar | GitHub Actions | UTC graafik |
|---|---|---|
| Kirikud (Juuru, Kastolatsi) | radar-kirikud.yml | E–R 07:40 |
| Kloostrid (Euroopa) | radar-kloostrid.yml | iga päev 08:15 |
| Riigi- ja kinnisvaraoksjonid | radar-riigioksjonid.yml | iga päev 08:25 |
| Kinnisvara (Eesti, Kreeka, USA, Itaalia) | radar-kinnisvara.yml | iga päev 08:35 |
| Dokumendiregistrid | radar-dokumendid.yml | E–R 08:45 |

Eestis muutuvad kellajad suve- ja talveaja tõttu; GitHubi scheduled käivitused võivad hilineda.

## Töö

* Oleku- ja varasemate leidude failid: monitoring/radars/state/
* Ebaõnnestunud allika puhul ei väideta, et uusi dokumente ei ole.
* Esimene edukas kontroll salvestab algandmed. Uued kirjed tekitavad GitHubi issue. Eraldi märgitakse allika vead.
* GitHubi e-kirjade saamiseks vali hoidlas Watch → Custom → Issues ning luba teavitused GitHubi kontol.
* Avaliku GitHubi hoidla standardne Actions runner on GitHubi praeguste tingimuste järgi tasuta.

## Piirangud

Kanepi valla ADR on robotikaitse taga; seda ei üritata mööda minna. Maa- ja Ruumiameti PDR-i otse-API on varasema Maaritsa kontrolliga kinnitatud. Riigimaaoksjon.ee on JavaScripti rakendus, mille otsingu otsekatet pole tõestatud. Ametlike Teadaannete XML katab lisaks RMK-le ka kohtutäiturite ja pankrotihaldurite kinnisvaraoksjonid, mis ei ole automaatselt riigi vara. Bing/Google RSS-otsing võib olulisi kuulutusi mitte leida. Hinnad, pakkumise kehtivus ja objektide terviklikkus tuleb üle kontrollida. Eraldi viie radari töövood ei muuda olemasolevat Maaritsa jälgijat.
