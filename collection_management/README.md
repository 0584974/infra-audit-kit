# Kollektsioonide inventar ja eelarve

Tegelikud ostud, omand, asukoht, fotod, arved ja rahalised andmed jäävad kasutaja privaatsesse faili, mitte siia hoidlasse. Ühtegi tururadari leidu ei lisata automaatselt omandina.

## Sisend

JSON: {"items":[],"budgets":[]}. Iga eseme väljad:

- inventory_id: unikaalne püsiv tunnus
- category: book | banknote | ecclesiastical_document | other
- status: owned | ordered | sold | gifted | wishlist
- title, bibliographic_id / catalogue_id, year, description, condition, provenance, source_url
- acquisition (või null): date (YYYY-MM-DD), currency, item_price, buyer_fee, tax, shipping, other_cost. Teadmata = null; tõendatud puuduv kulu = "0".
- document_refs, image_refs (viited eraldi privaatsetele failidele).

Eelarve rida: year, category, currency, allocation, carry_in. Erinevaid valuutasid ei liideta. Järgmise aasta carry_in sisestatakse tegeliku jäägi põhjal, mitte automaatse oletusena. Eelarvet ega omandit ei ole kasutaja eest sisestatud.

## Kasutamine

```bash
python collection_management/inventory.py --self-test
python collection_management/inventory.py --input /private/inventory.json --output /private/annual-report.json --year 2027
```

Arvutus hõlmab soetamise kogukulu ja eelarvejääki. Müüdud eseme soetuskulu jääb ajalooliseks kuluks. Tundmatu kulu korral on jääk ülempiir, mitte lõplik saldo. Müügitulu ja turuväärtus ei ole veel realiseeritud.

