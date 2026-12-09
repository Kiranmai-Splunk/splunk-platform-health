# splunk-platform-health

[![CI](https://github.com/Kiranmai-Splunk/splunk-platform-health/actions/workflows/ci.yml/badge.svg)](https://github.com/Kiranmai-Splunk/splunk-platform-health/actions/workflows/ci.yml)

A Splunk app (`platform_health`) that gives Splunk administrators one dashboard and four alerts for the problems that most often hurt a Splunk platform — **silent forwarders, late critical data sources, license overage, skipped scheduled searches and saturated pipeline queues** — plus a **retention and storage sizing tool** that turns a retention policy into an `indexes.conf` stanza.

> Representative portfolio project. Built independently against Splunk's own `_internal` logs and REST endpoints; the lookup contents are fictional. No employer or client configuration is included.

## Business problem

Platform problems are usually discovered by users ("my dashboard is empty") rather than by the Splunk team. Each of the issues covered here has a clear signal in `_internal`, but those signals are spread across `metrics.log`, `license_usage.log`, the scheduler log and `tcpin_connections`. This app puts them in one place with thresholds and owners, so problems are found and routed before users notice.

Retention sizing addresses the other recurring question — *how much disk does a 1-year retention policy for this index need in our cluster?* — with an explicit, reviewable calculation instead of a guess.

## What's in the app

| Component | What it shows / does |
|---|---|
| **Platform Health Overview** dashboard | Silent-forwarder count, license GB today, skipped searches, license by index (7 days), queue fill % for parsing/agg/typing/index queues, critical-source freshness vs SLA, top skipped searches with reasons |
| `PH - Forwarder Not Reporting` | Forwarders with no `tcpin_connections` for > 15 min (macro `ph_forwarder_silence_minutes`) |
| `PH - Critical Source Late` | Index/sourcetype pairs in `critical_sources.csv` that exceed their allowed delay, with the owning team |
| `PH - License Usage Above Threshold` | Today's usage per pool vs effective quota (macro `ph_license_alert_pct`, default 80%) |
| `PH - Skipped Scheduled Searches` | More than 5 skipped searches in an hour, with the scheduler's reason |
| `lookups/critical_sources.csv` | The SLA list: index, sourcetype, max delay, owner |

```
_internal (splunkd, metrics, license_usage, scheduler) ─┐
REST /services/licenser/pools ──────────────────────────┼──► savedsearches ──► alerts → owner
tstats over all indexes + critical_sources.csv ─────────┘          └──► Platform Health Overview
```

Alert actions are left unset so you can attach email, ServiceNow or webhook actions that fit your environment.

## Retention sizing

```bash
python tools/retention_calc.py netfw --daily-gb 250 --hot-warm-days 30 --cold-days 335 \
    --indexers 6 --rf 3 --sf 2
```

```
# netfw: 250.0 GB/day, 30d hot/warm + 335d cold, 6 indexer(s), RF=3 SF=2
[netfw]
homePath   = volume:hot/netfw/db
coldPath   = volume:cold/netfw/colddb
thawedPath = $SPLUNK_DB/netfw/thaweddb
frozenTimePeriodInSecs = 31536000
homePath.maxDataSizeMB = 1766400
coldPath.maxDataSizeMB = 19724800
maxTotalDataSizeMB = 21491200
repFactor = auto

# estimated cluster storage: 125,925 GB (20,988 GB per indexer)
```

The model uses common rule-of-thumb ratios (rawdata ≈ 15%, index files ≈ 35% of ingest), stores rawdata RF times and index files SF times, and adds 20% headroom. Replace the ratios with values measured from your own data (`| dbinspect index=<name>`) before committing to hardware.

## Try it locally

```bash
git clone https://github.com/Kiranmai-Splunk/splunk-platform-health.git
cd splunk-platform-health
pip install pytest && pytest -q            # validates .conf, XML, macros, lookups, sizing maths

cp .env.example .env                        # set your own lab password; read and accept Splunk's terms
docker compose up -d                        # Splunk lab at http://127.0.0.1:8000 with the app mounted
```

To install on a real search head, package `platform_health/` (CI builds `platform_health.tgz` on every push) and deploy it through your normal change process.

## Tests

`pytest` checks that every `.conf` file parses (including backslash continuations), every saved search has a schedule, time range and description, every macro used is defined, the lookup file exists, dashboards and nav are well-formed XML and reference real views, and the sizing calculation is correct for single-indexer and clustered cases, including invalid input.

## Security considerations

- Saved searches are readable and writable only by `admin` / `sc_admin` (see `metadata/default.meta`).
- The Docker lab binds to `127.0.0.1` only, and the password comes from an untracked `.env`.
- No hostnames, IPs, tokens or data from any real environment.

## Limitations

- Searches assume access to `_internal` and the licenser REST endpoint (admin-level roles). In Splunk Cloud, some `_internal` sources differ; use the Cloud Monitoring Console where it overlaps.
- The dashboard is Simple XML; a Dashboard Studio version is on the roadmap.
- Sizing ratios are estimates, not guarantees.

## Roadmap

- Dashboard Studio version
- Indexer cluster health panel (bucket fix-ups, search factor met)
- Per-index ingestion trend with anomaly detection (MLTK)

## License

MIT — see [LICENSE](LICENSE).
