# Book auction history / Vanaraamatute hinnaregister

Independent from the existing book radar. This first version collects **public Rare Book Hub auction reports for Catawiki** without paid API keys. Historical start date: 2021-12-12. The initial 47 known report IDs cover calendar years 2022–2026; this is a seed list, not an exhaustive catalogue. New IDs can be provided through workflow_dispatch. The collector does not bypass login, robots.txt, CAPTCHA or rate limits.

## Outputs

* data/reports.json: persistent source reports, source URLs, dates, aggregate totals, visible lots and coverage flags.
* data/lots.csv: deduplicated lot/date observations, author, title, raw publication year, estimate, archived sale price and status.
* data/history.sqlite: lots and reports tables (download the Actions artifact).
* data/summary.json: annual aggregate sales, sell-through, quartiles, median and mean of observed individual transactions, errors.
* data/REPORT.md: concise Estonian report.

Only exact printed years are assigned to a period. Ambiguous publication dates are retained, but excluded from period statistics. The theology flag is a keyword candidate, not an authoritative bibliographic classification. Archive prices may include fees; do not compare them directly with Catawiki hammer prices. An absent price is not proof of an unsold lot. Public reports may list only the 25 most expensive sales; those observations are a biased sample, NOT a reliable market-wide price distribution. Auction-level aggregates are kept separate from observed individual transactions.

## Run

```sh
python -m pip install requests beautifulsoup4
python book_auction_history/collect.py --self-test
python book_auction_history/collect.py
python book_auction_history/collect.py --ids 48181 --refresh
```

The daily GitHub Actions workflow runs at 05:35 UTC (07:35 EET / 08:35 EEST) and can be launched manually. It also triggers when collector or workflow code changes. Successfully collected reports and generated CSV/JSON/Markdown are committed to main; the SQLite database is distributed as an artifact. If source access is blocked, the workflow exposes the error and does not fabricate transactions. The initial seed is the 18 sold lots from report 48181, dated 2026-01-04, entered from the public archive; the remaining 12 unsold lots are known only in aggregate.

## Examples

```sql
SELECT author, title, year, archive_price_eur, day, catawiki_url
FROM lots
WHERE theology_candidate = 1 AND status = 'sold'
ORDER BY archive_price_eur;
```

## Next steps

Validate archive discovery on real historical index pages, validate older report formats, build separate hammer-price import and edition/condition normalization, and connect the live book radar to the historical comparison layer. No automatic purchase or paid API usage. No claim of complete five-year data coverage.

## Incremental discovery and classification

`discover.py` scans completed weekly public archive index windows, remembers successful windows and retries unsuccessful ones. It rechecks the latest two completed weeks, scans up to 12 unprocessed windows per invocation and queues up to 40 previously uncollected report IDs. Nine additional independently located report IDs are seeded. `data/discovery.json` records source links, coverage and errors. The weekly index's completeness and pagination are not assumed. `classify.py` writes `classified_lots.csv` and `classification.json` with conservative title-based fragment, incomplete, volume, other/reproduction, complete-claim and unverified signals. These are not verified physical condition or completeness. The daily workflow persists the new outputs after a successful run. No paid API is used.

## Historical comparable-sale lookup

`compare.py` normalizes a curated set of author aliases (Scotus/Scoto, Aquinas, Augustine, Fumo and others), work-title families and known part numbers. It retains original source strings. `watchlist.json` contains four manually selected Catawiki lots; update it to add queries. The workflow produces `normalized_lots.csv`, `comparisons.json` and `COMPARISONS.md`. Matches distinguish author/year-only from work/year/part candidates and exclude explicit fragment, incomplete and reproduction signals. No observed median is shown for fewer than three same-work/year candidates. No match is authenticated as the same edition without imprint/collation; no automatic bid or value prediction is produced. Live radar integration remains a separate next step.
