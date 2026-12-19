# IT job radar — three tracks, one notification channel

Public, read-only collection of published employer job boards. It does not apply to roles, access accounts, bypass challenges, or store personal candidate information.

- **EE:** Estonia-based senior infrastructure, database, data, cloud, SRE, DevOps and network roles.
- **CH:** Swiss local opportunities, hybrid/remote in particular. A Swiss location is not proof of Swiss payroll, social insurance, or overseas telework permission.
- **International:** remote roles with EU/EMEA/worldwide location labels; country eligibility, contract type and hours still require confirmation. Contract and freelance jobs are included only where listed by supported boards; this is not yet a comprehensive freelance portal scanner.

## Run and inspect

Workflow: `.github/workflows/job-radar.yml`, Monday/Wednesday/Friday 06:17 UTC (08:17 winter / 09:17 summer Tallinn). Push of radar source changes triggers the first run; manual dispatch is available.
`python -m unittest discover -s job_radar -p 'test_*.py'` tests deterministic normalization, qualification, baseline/delta logic, and failure handling.
`python job_radar/scan.py` performs real API requests.

- `data/REPORT.md` current filtered shortlist and per-board health.
- `data/state.json` source checks, publication/updated dates, compensation evidence, workplace, risk snippets and job history.
- `data/events.json` accumulated recent changes (last 500), including source failure/recovery.
- A first successful board read is a baseline, not a notification flood. After that, a missing matching result is not marked removed until two successful checks of that board. Missing can mean no longer listed **or** no longer matches, not proof of a filled position. Failed boards cannot retire jobs.
- All results remain candidates. Absence of a keyword is not evidence that there is no on-call, SLA, customer contact or office attendance. Compensation mentioned in description may be unrelated or total compensation, not confirmed base salary. Actual date, salary, eligibility and active application should be verified before recommendation.

## Coverage

15 initial employer boards with public listing APIs. The source registry separately records manual-discovery sites; they are not claimed as automated checks. Extend the registry using documented APIs or permitted public feeds. Do not circumvent robots, CAPTCHA, login or account restrictions. An entire world's job market or 100-portal scan is not implied by this pilot.

API documentation:
- https://developers.ashbyhq.com/docs/public-job-posting-api
- https://developers.greenhouse.io/job-board.html
- https://workable.readme.io/reference/jobs-1
- https://github.com/lever/postings-api

## Unified notification contract

The notification consumer should read `data/events.json` and `data/state.json`; report up to three meaningful changes with direct links, verify detail on employer site, and de-duplicate by event type + canonical URL + observed_at. Do not report unchanged baseline candidates as new; explicitly label initial shortlist. Check staleness and errors before asserting no new opportunities. Keep application history, target pay, CVs and personal employment constraints outside this public repository.
