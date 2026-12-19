# Junior Job Radar: case study

## The problem

Job ads labelled "junior" often ask for three years of experience, and real entry-level roles get lost among them. I wanted a list of IT jobs in Bulgaria where the level is not a guess: every label comes with the exact words from the ad that support it.

Live demo: http://13.51.109.57

## How it works

```mermaid
flowchart LR
    Boards["Company job boards<br>Greenhouse, SmartRecruiters, Recruitee"] --> Sync["Daily sync"]
    Sync --> DB[("PostgreSQL<br>on AWS")]
    DB --> Analysis["Local language model<br>on my laptop"]
    Analysis --> DB
    DB --> Site["Search page and API"]
```

A daily job reads each company's public job board and saves its Bulgarian IT jobs. Every 15 minutes, a small model on my laptop reads the new ads and saves their level and work mode. The website only reads what is already saved.

## Key decisions

**The model must quote its evidence.** A small model sometimes invents a level. The model returns a quote with every label, and the code checks that the quote appears word for word in the ad. A "junior" label also needs a junior word in its quote, such as "junior", "entry-level" or the Bulgarian "младши". An answer that fails these checks is rejected and retried later. The alternative was a larger paid model; the checks made a small free one usable.

**A local model instead of a paid API.** The model, Qwen3 4B, runs in Ollama on my laptop at no cost. The price is speed: about 6 seconds per ad on a CPU. I estimated that Claude Haiku through an API would cost about $0.30 per 1,000 ads, and Amazon Bedrock refused access on my account. For a few hundred ads a day, the free option is enough.

**A board is saved as a complete snapshot.** A job that disappears from a company's board is marked inactive. This happens only after the whole board was read successfully. A failed or partial read writes nothing, so a network error cannot hide every job of a company.

**No task queue framework.** Pending analyses are selected with a SQL query, and failures and retry times are stored in PostgreSQL. A systemd timer runs the batch. Celery and Redis would add two more services to run for the same result.

**Only official sources.** Jobs come from the companies' own job boards through their public APIs. jobs.bg blocks automated access, so I do not collect from it. I asked dev.bg by email for permission to use their ads for aggregate statistics.

**The database stays private.** PostgreSQL on the server listens only on the server itself. The laptop reaches it through an SSH tunnel. Backups are copied to the laptop daily.

## Results

On a labelled set of 16 Bulgarian and English ads (December 2026, `python -m app.evaluate_enrichment`):

| Check | Correct |
| --- | --- |
| Seniority | 13/16 |
| Work mode | 14/16 |
| All fields | 13/16 |

Two of the three failures were caught by the quote check: the model returned quotes such as "Sof:ia, Bulgaria" that do not appear in the ad. Without the check, both answers would have been saved as facts.

On 19 December 2026 the site held 34 active IT jobs from 6 companies. The test suite has 91 tests, including integration tests against PostgreSQL.

## What went wrong and how I fixed it

- **One slow ad stopped every batch.** When Ollama timed out, the ad was retried first in the next batch and timed out again. Timed-out ads now wait 15 minutes and go to the end of the queue. Two timeouts in a row stop the batch, because then the problem is Ollama, not the ad.
- **A city was taken as the work mode.** The model labelled "Sofia, Bulgaria" as on-site. A quote that only names a place is now rejected as evidence of the work mode.
- **Non-IT jobs filled the results.** Company boards also list sales, HR and accounting roles. A title filter now leaves them out. A title that is unclear is kept rather than dropped.
- **Seniority was folded into "other".** Mid and senior roles had no label of their own. They now have one, and a title that starts with "Senior" or "Старши" sets the level directly.

## What I would do next

- Grow the labelled set with real ads the model got wrong, and measure every prompt change against it.
- Add more Bulgarian IT companies.
- Publish a monthly summary of the junior market, if dev.bg agrees to share data.
