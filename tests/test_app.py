import configparser
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "platform_health"
sys.path.insert(0, str(ROOT / "tools"))
import retention_calc as rc  # noqa: E402


def read_conf(path):
    """Parse a Splunk .conf (handles backslash line continuations)."""
    text = re.sub(r"\\\n", " ", path.read_text())
    cp = configparser.RawConfigParser(strict=True, delimiters=("=",), interpolation=None)
    cp.optionxform = str
    cp.read_string(text)
    return cp


@pytest.mark.parametrize("conf", sorted(p.name for p in (APP / "default").glob("*.conf")))
def test_conf_files_parse(conf):
    read_conf(APP / "default" / conf)


def test_saved_searches_are_complete():
    cp = read_conf(APP / "default" / "savedsearches.conf")
    assert len(cp.sections()) >= 4
    for s in cp.sections():
        for key in ("search", "cron_schedule", "description", "dispatch.earliest_time"):
            assert cp.has_option(s, key), f"{s} missing {key}"
        assert s.startswith("PH - ")


def test_macros_used_are_defined():
    macros = set(read_conf(APP / "default" / "macros.conf").sections())
    text = (APP / "default" / "savedsearches.conf").read_text()
    for used in re.findall(r"`([a-z_]+)`", text):
        assert used in macros


def test_lookup_definition_has_file():
    cp = read_conf(APP / "default" / "transforms.conf")
    for s in cp.sections():
        assert (APP / "lookups" / cp.get(s, "filename")).exists()


def test_dashboards_are_well_formed_xml():
    views = list((APP / "default" / "data" / "ui" / "views").glob("*.xml"))
    assert views
    for v in views:
        root = ET.parse(v).getroot()
        assert root.tag in ("form", "dashboard")
        assert root.findall(".//query")


def test_nav_points_to_existing_views():
    nav = ET.parse(APP / "default" / "data" / "ui" / "nav" / "default.xml").getroot()
    names = {p.stem for p in (APP / "default" / "data" / "ui" / "views").glob("*.xml")} | {"search"}
    for v in nav.iter("view"):
        assert v.get("name") in names


def test_retention_single_indexer():
    s = rc.Sizing("netfw", daily_gb=100, hot_warm_days=30, cold_days=60, headroom=0)
    # 100 GB * 0.5 * 90 days = 4500 GB
    assert s.cluster_gb_per_day() == pytest.approx(50)
    out = rc.stanza(s)
    assert "frozenTimePeriodInSecs = 7776000" in out
    assert "maxTotalDataSizeMB = 4608000" in out


def test_retention_cluster_rf_sf():
    s = rc.Sizing("aws", 100, 30, 0, indexers=4, replication_factor=3, search_factor=2, headroom=0)
    assert s.cluster_gb_per_day() == pytest.approx(100 * (0.15 * 3 + 0.35 * 2))
    assert "repFactor = auto" in rc.stanza(s)


@pytest.mark.parametrize("kw", [
    dict(index="Bad Name"), dict(daily_gb=0), dict(search_factor=3, replication_factor=2, indexers=3),
    dict(replication_factor=3, indexers=2),
])
def test_retention_rejects_bad_input(kw):
    base = dict(index="ok", daily_gb=10, hot_warm_days=7, cold_days=0, indexers=1,
                replication_factor=1, search_factor=1)
    base.update(kw)
    with pytest.raises(ValueError):
        rc.stanza(rc.Sizing(**base))
