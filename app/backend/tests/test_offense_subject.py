# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Destination IP offenses whose source is the syslog collector get the log
source host as subject; everything else keeps offense_type / offense_source."""
from backend import log_sources
from backend.offenses import store

TYPES = {0: "Source IP", 1: "Destination IP", 3: "Username"}
LS = [{"type_name": "WindowsAuthServer", "name": "WindowsAuthServer @ DC01"},
      {"type_name": "EventCRE", "name": "Custom Rule Engine-8 :: qradar-ce"},
      {"type_name": "LinuxServer", "name": "Linux OS @ srv-app01"}]


def _offense(otype, source):
    return {"id": 5, "offense_type": otype, "offense_source": source, "log_sources": LS,
            "description": "Multiple Login Failures to the Same Destination", "magnitude": 5,
            "start_time": 1789757418019, "rules": [{"id": 100067}]}


def test_collector_ip_falls_back_to_log_source_host(monkeypatch):
    monkeypatch.setattr(log_sources, "collector_ips", lambda: {"172.19.160.1"})
    a = store.normalize(_offense(1, "172.19.160.1"), type_names=TYPES)
    assert a["subject_field"] == "log_source"
    assert a["subject_value"] == "WindowsAuthServer @ DC01, Linux OS @ srv-app01"
    assert a["raw"]["offense_source"] == "172.19.160.1"


def test_real_destination_and_other_types_untouched(monkeypatch):
    monkeypatch.setattr(log_sources, "collector_ips", lambda: {"172.19.160.1"})
    a = store.normalize(_offense(1, "10.10.1.20"), type_names=TYPES)
    assert (a["subject_field"], a["subject_value"]) == ("Destination IP", "10.10.1.20")
    # Source IP offense from the collector address is still the collector — only type 1 flips.
    a = store.normalize(_offense(0, "172.19.160.1"), type_names=TYPES)
    assert (a["subject_field"], a["subject_value"]) == ("Source IP", "172.19.160.1")
    # No non-CRE log source → nothing better to show, keep the IP.
    o = _offense(1, "172.19.160.1"); o["log_sources"] = [LS[1]]
    a = store.normalize(o, type_names=TYPES)
    assert a["subject_value"] == "172.19.160.1"


def test_collector_ips_reads_catalogue_cache(monkeypatch):
    monkeypatch.setitem(log_sources._CACHE, "items",
                        [{"sending_ip": "172.19.160.1"}, {"sending_ip": None}, {"sending_ip": "10.0.0.9"}])
    assert log_sources.collector_ips() == {"172.19.160.1", "10.0.0.9"}
