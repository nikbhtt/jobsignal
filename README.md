# jobsignal

Turn a pile of job postings into a clean table: skills (required vs nice to have), seniority, years asked, salary normalised to annual INR, and remote policy with the regions it is open to. Then get a skill-demand report across all of them.

It is for recruiters and job boards cleaning scraped postings, for training teams deciding what to teach, and for anyone job hunting who wants to know which skills actually show up in the roles they want and what those roles pay.

## The problem

Job postings are free text written in a hundred styles. "₹25-35 LPA", "INR 28,00,000 - 36,00,000 per annum", "$120k-$150k" and "$75/hr" are all salaries. "Remote", "Remote (US only)" and "Remote-first, EMEA and India time zones" mean very different things to a candidate in India. "Docker is a plus" is not the same as "Must have: Docker". Counting keywords gets all of this wrong.

## What it does

- **Skills** from a YAML taxonomy (51 skills in 6 categories, with aliases such as Postgres → PostgreSQL, sklearn → scikit-learn). Short names like Go and R are matched case-sensitively and with proper boundaries, so "we go fast" and "R&D" are not counted.
- **Required vs nice to have**: a skill counts as nice to have only if every mention sits under a "Nice to have / Preferred / Bonus" heading or in a sentence like "Airflow is a plus". A skill in the job title is always required.
- **Years and seniority**: the strictest "N+ years" or "N-M years" in the text, and a level from the title (Senior, Sr., II, Lead, Staff, Intern...) or, failing that, from the years. An optional `llm` callable can fill in the level when neither gives one; its answer is accepted only if it is one of the known levels.
- **Salary**: INR (₹, Rs, INR, LPA, lakh, crore) and USD ($, USD, k), ranges or single values, per year, month or hour, normalised to annual INR at a rate you set (`--usd-to-inr`, default 85).
- **Remote policy**: remote, hybrid, onsite or unknown, and for remote roles the regions named in the location or next to the word "remote" (India, US, EU, UK, Anywhere).
- **Report**: postings per skill, share, required vs nice-to-have counts, median salary midpoint per skill, skills that appear together, and how many remote roles are open to India.

## Quick start

```bash
pip install -e ".[dev]"
jobsignal extract examples/postings.jsonl -o postings.csv     # one row per posting
jobsignal report examples/postings.jsonl                       # Markdown demand report
jobsignal report examples/postings.jsonl --format csv          # or json
pytest -q
```

Input can be JSON Lines, a JSON list, CSV (`title`/`job_title`, `description`/`text`, `company`, `location`, `id`) or a folder of `.txt`/`.md` files where the first line is the title and optional `Company:` and `Location:` lines follow. Use `--skills my_skills.yaml` to bring your own taxonomy.

## Example

`examples/postings.jsonl` holds 12 made-up postings (fictional companies). The report says:

```
12 postings. Remote: {'remote': 8, 'hybrid': 2, 'onsite': 2}. Remote and open to India: 6.
Annual salary stated in 6 (median midpoint 34.0 LPA); hourly rates left out of medians: 1.

| Skill  | Category  | Postings | Share | Required | Nice to have | Median mid salary |
| Python | languages | 9        | 75%   | 8        | 1            | 40.3 LPA (4)      |
| SQL    | languages | 4        | 33%   | 4        | 0            | 22.0 LPA (3)      |
```

## Design choices

- **Rules first, LLM optional.** Every field comes from deterministic rules you can test and explain. The LLM hook is only for seniority when nothing else says it, and it can only answer with a known level.
- **Nice to have is decided per mention.** If a skill is mentioned once as required and once as a bonus, it is required.
- **Strictest years win.** "2+ years Python, 5+ years overall" is a 5-year role.
- **Hourly rates stay out of salary medians.** Contract hourly rates are reported but not mixed with annual salaries.
- **One fixed exchange rate.** Converting at a rate you choose keeps runs reproducible; change it with `--usd-to-inr`.
- **Duplicate ids fail loudly** so the same posting scraped twice is not counted twice.

## Limits

The taxonomy is small on purpose; extend `skills.yaml` for your domain. Salary parsing takes the first money range in the text. Region detection looks at the location field and the text around "remote", so a region named elsewhere in the post is not picked up.

## License

MIT
