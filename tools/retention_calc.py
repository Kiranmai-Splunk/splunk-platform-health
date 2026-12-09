#!/usr/bin/env python3
"""Size an index for a retention policy and emit an indexes.conf stanza.

Rule-of-thumb model (adjust ratios to your own data with `dbinspect`):
  rawdata (compressed journal) ~= 15% of ingested volume
  index files (tsidx etc.)     ~= 35% of ingested volume
In an indexer cluster, rawdata is stored replication_factor times and
searchable index files search_factor times.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from dataclasses import dataclass

INDEX_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")


@dataclass
class Sizing:
    index: str
    daily_gb: float
    hot_warm_days: int
    cold_days: int
    indexers: int = 1
    replication_factor: int = 1
    search_factor: int = 1
    raw_ratio: float = 0.15
    tsidx_ratio: float = 0.35
    headroom: float = 0.20

    def validate(self) -> None:
        if not INDEX_RE.match(self.index):
            raise ValueError("index name must be lowercase letters, digits, _ or -")
        if self.daily_gb <= 0:
            raise ValueError("daily_gb must be > 0")
        if self.hot_warm_days < 1 or self.cold_days < 0:
            raise ValueError("hot_warm_days must be >= 1 and cold_days >= 0")
        if self.indexers < 1 or self.replication_factor < 1 or self.search_factor < 1:
            raise ValueError("indexers, RF and SF must be >= 1")
        if self.search_factor > self.replication_factor:
            raise ValueError("search factor cannot exceed replication factor")
        if self.replication_factor > self.indexers:
            raise ValueError("replication factor cannot exceed number of indexers")

    @property
    def total_days(self) -> int:
        return self.hot_warm_days + self.cold_days

    def cluster_gb_per_day(self) -> float:
        return self.daily_gb * (self.raw_ratio * self.replication_factor
                                + self.tsidx_ratio * self.search_factor)

    def per_indexer_mb(self, days: int) -> int:
        gb = self.cluster_gb_per_day() * days * (1 + self.headroom) / self.indexers
        return int(math.ceil(gb * 1024))


def stanza(s: Sizing) -> str:
    s.validate()
    home_mb = s.per_indexer_mb(s.hot_warm_days)
    cold_mb = s.per_indexer_mb(s.cold_days) if s.cold_days else 0
    lines = [
        f"# {s.index}: {s.daily_gb} GB/day, {s.hot_warm_days}d hot/warm + {s.cold_days}d cold, "
        f"{s.indexers} indexer(s), RF={s.replication_factor} SF={s.search_factor}",
        f"[{s.index}]",
        f"homePath   = volume:hot/{s.index}/db",
        f"coldPath   = volume:cold/{s.index}/colddb",
        f"thawedPath = $SPLUNK_DB/{s.index}/thaweddb",
        f"frozenTimePeriodInSecs = {s.total_days * 86400}",
        f"homePath.maxDataSizeMB = {home_mb}",
    ]
    if cold_mb:
        lines.append(f"coldPath.maxDataSizeMB = {cold_mb}")
    lines.append(f"maxTotalDataSizeMB = {home_mb + cold_mb}")
    if s.replication_factor > 1:
        lines.append("repFactor = auto")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("index")
    p.add_argument("--daily-gb", type=float, required=True)
    p.add_argument("--hot-warm-days", type=int, required=True)
    p.add_argument("--cold-days", type=int, default=0)
    p.add_argument("--indexers", type=int, default=1)
    p.add_argument("--rf", type=int, default=1, help="replication factor")
    p.add_argument("--sf", type=int, default=1, help="search factor")
    p.add_argument("--headroom", type=float, default=0.20)
    a = p.parse_args(argv)
    s = Sizing(a.index, a.daily_gb, a.hot_warm_days, a.cold_days, a.indexers, a.rf, a.sf,
               headroom=a.headroom)
    try:
        print(stanza(s))
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    total_gb = s.cluster_gb_per_day() * s.total_days * (1 + s.headroom)
    print(f"# estimated cluster storage: {total_gb:,.0f} GB "
          f"({total_gb / s.indexers:,.0f} GB per indexer)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
