# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Deterministic QRadar deployment check-up. Each check returns one verdict
(ok / warn / fail / unknown) with a Chinese summary and advice the page shows
as-is; `interpret.py` adds the cross-check reading on top.

Thresholds are env-tunable (RST_PLATFORM_*), defaults are what an experienced
QRadar admin would pick for a mid-size deployment.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone

from .. import output_lang
from . import probe

logger = logging.getLogger("rst.platform_ops.checks")

OK = "ok"
WARN = "warn"
FAIL = "fail"
UNKNOWN = "unknown"
_SEVERITY = {OK: 0, UNKNOWN: 1, WARN: 2, FAIL: 3}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _result(id_: str, title: str, verdict: str, summary: str, detail: dict, advice: str) -> dict:
    return {"id": id_, "title": title, "verdict": verdict, "summary": summary, "detail": detail, "advice": advice}


def _unknown(id_: str, title: str, reason: str) -> dict:
    return _result(id_, title, UNKNOWN, output_lang.t(f"无法检查：{reason}", f"Could not check: {reason}"), {}, "")


def _title(name: str) -> str:
    zh, en = _TITLES.get(name, (name, name))
    return output_lang.t(zh, en)


# ─────────────────────────── checks ───────────────────────────


async def check_console() -> dict:
    title = _title("check_console")
    data, err = await probe.about()
    if err:
        return _result("console", title, FAIL, output_lang.t(f"Console 不可达：{err}", f"Console unreachable: {err}"), {},
                       output_lang.t("确认 QRADAR_URL 指向 Console、SEC Token 未过期，网关到 Console 443 端口可达。",
                                     "Check that QRADAR_URL points at the Console, the SEC token has not expired, and the gateway can reach the Console on port 443."))
    ver = data.get("external_version") or data.get("release_name") or "?"
    detail = {"version": ver, "build": data.get("build_version"), "fips": data.get("fips_enabled")}
    major = str(ver).split(".")[:2]
    if major and major[0].isdigit() and (int(major[0]) < 7 or (int(major[0]) == 7 and len(major) > 1 and major[1].isdigit() and int(major[1]) < 4)):
        return _result("console", title, WARN,
                       output_lang.t(f"QRadar {ver}：低于本产品验证过的 7.4 / 7.5。",
                                     f"QRadar {ver} is older than the 7.4 / 7.5 this product is validated on."), detail,
                       output_lang.t("部分 API（日志源管理 v20、Offense 字段）在旧版本上可能缺失；建议升级或联系我们确认兼容性。",
                                     "Some APIs (log source management v20, offense fields) may be missing on older versions; upgrade, or contact us to confirm compatibility."))
    return _result("console", title, OK, output_lang.t(f"Console 在线，QRadar {ver}。", f"Console online, QRadar {ver}."), detail, "")


async def check_hosts() -> dict:
    title = _title("check_hosts")
    hosts, err = await probe.deployment_hosts()
    if err:
        return _unknown("hosts", title, err)
    bad = [h for h in hosts if str(h.get("status") or "").upper() not in ("ACTIVE", "ONLINE", "OK", "")]
    detail = {"hosts": [{"hostname": h.get("hostname"), "status": h.get("status"), "appliance": (h.get("appliance") or {}).get("type") if isinstance(h.get("appliance"), dict) else h.get("appliance"),
                         "average_eps": h.get("average_eps"), "eps_allocation": h.get("eps_allocation")} for h in hosts]}
    if bad:
        names = output_lang.t("、", ", ").join(str(h.get("hostname")) for h in bad[:5])
        return _result("hosts", title, FAIL,
                       output_lang.t(f"{len(bad)} 台主机状态异常：{names}。", f"{len(bad)} host(s) in a bad state: {names}."), detail,
                       output_lang.t("到 Admin → System and License Management 查看该主机；Event Processor 离线期间其采集的事件不可搜索。",
                                     "Check the host in Admin → System and License Management; events collected by an offline Event Processor cannot be searched until it is back."))
    return _result("hosts", title, OK, output_lang.t(f"{len(hosts)} 台受管主机全部在线。", f"All {len(hosts)} managed hosts are online."), detail, "")


async def check_eps_license() -> dict:
    title = _title("check_eps_license")
    hosts, err = await probe.deployment_hosts()
    if err:
        return _unknown("eps_license", title, err)
    warn_pct = _env_int("RST_PLATFORM_EPS_WARN_PCT", 85)
    fail_pct = _env_int("RST_PLATFORM_EPS_FAIL_PCT", 100)
    worst = None
    rows = []
    for h in hosts:
        alloc = h.get("eps_allocation")
        # average_eps is null on a freshly deployed host until the first stats
        # window closes (7.6 CE, 2026-09-19) — treat as 0, the allocation is real.
        avg = h.get("average_eps")
        try:
            alloc_f, avg_f = float(alloc), float(avg if avg is not None else 0)
        except (TypeError, ValueError):
            continue
        if alloc_f <= 0:
            continue
        pct = avg_f / alloc_f * 100
        rows.append({"hostname": h.get("hostname"), "average_eps": avg_f, "eps_allocation": alloc_f, "pct": round(pct, 1)})
        if worst is None or pct > worst["pct"]:
            worst = rows[-1]
    detail = {"hosts": rows}
    if not rows:
        return _unknown("eps_license", title, output_lang.t(
            "主机未返回 EPS 分配数据（Token 可能没有部署管理权限）",
            "hosts returned no EPS allocation (the token may lack deployment admin permission)"))
    if worst["pct"] >= fail_pct:
        return _result("eps_license", title, FAIL,
                       output_lang.t(
                           f"{worst['hostname']} 平均 EPS {worst['average_eps']:.0f} 已达许可分配 {worst['eps_allocation']:.0f} 的 {worst['pct']}%。",
                           f"{worst['hostname']} averages {worst['average_eps']:.0f} EPS, {worst['pct']}% of its licensed allocation of {worst['eps_allocation']:.0f}."),
                       detail, output_lang.t(
                           "超出许可的事件会进入 burst 缓冲，持续超额将被丢弃；先降噪（关闭无用日志源 / 调整采集）再考虑扩容许可。",
                           "Events over the license go into the burst buffer and are dropped if the overage persists; cut noise first (disable useless log sources, tune collection), then consider more license."))
    if worst["pct"] >= warn_pct:
        return _result("eps_license", title, WARN,
                       output_lang.t(f"{worst['hostname']} 平均 EPS 已用许可分配的 {worst['pct']}%。",
                                     f"{worst['hostname']} average EPS is at {worst['pct']}% of its licensed allocation."), detail,
                       output_lang.t("接近上限时高峰期会丢事件，评估是否需要在 License Pool 里重新分配 EPS。",
                                     "Near the limit, events get dropped at peak times; consider reallocating EPS in the License Pool."))
    return _result("eps_license", title, OK,
                   output_lang.t(f"最高 EPS 占用 {worst['pct']}%（{worst['hostname']}）。",
                                 f"Highest EPS usage {worst['pct']}% ({worst['hostname']})."), detail, "")


async def check_log_sources() -> dict:
    title = _title("check_log_sources")
    items, err = await probe.log_sources()
    if err:
        return _unknown("log_sources", title, err)
    enabled = [ls for ls in items if ls.get("enabled", True) and not ls.get("internal")]
    bad = []
    for ls in enabled:
        st = ls.get("status")
        st_name = (st.get("status") if isinstance(st, dict) else st) or ""
        if str(st_name).upper() in ("ERROR", "DISCONNECTED", "WARN", "WARNING", "NA"):
            bad.append({"name": ls.get("name"), "status": st_name, "id": ls.get("id")})
    detail = {"total": len(items), "enabled": len(enabled), "problem": bad[:50]}
    if not enabled:
        return _result("log_sources", title, WARN, output_lang.t("没有启用的日志源。", "No enabled log sources."), detail,
                       output_lang.t("确认日志源是否被批量禁用，或 Token 的安全配置看不到它们。",
                                     "Check whether the log sources were disabled in bulk, or the token's security profile cannot see them."))
    ratio = len(bad) / len(enabled)
    if bad and (ratio >= 0.2 or len(bad) >= 20):
        return _result("log_sources", title, FAIL,
                       output_lang.t(f"{len(bad)}/{len(enabled)} 个启用日志源处于 Error / Disconnected。",
                                     f"{len(bad)}/{len(enabled)} enabled log sources are in Error / Disconnected."), detail,
                       output_lang.t("到 Admin → Log Sources 按状态排序；成批失联通常是采集口被防火墙拦、凭据过期或 Event Collector 掉线。",
                                     "Sort by status in Admin → Log Sources; many sources dropping at once usually means a firewall blocking collection, expired credentials, or an Event Collector down."))
    if bad:
        return _result("log_sources", title, WARN,
                       output_lang.t(f"{len(bad)} 个日志源状态异常。", f"{len(bad)} log source(s) in a bad state."), detail,
                       output_lang.t("逐个核对协议配置；长期 Error 的源等于该源上的规则全部失效。",
                                     "Check each protocol configuration; a source stuck in Error means every rule on it is dead."))
    return _result("log_sources", title, OK,
                   output_lang.t(f"{len(enabled)} 个启用日志源状态正常。", f"All {len(enabled)} enabled log sources are healthy."), detail, "")


async def check_ingest_freshness() -> dict:
    title = _title("check_ingest_freshness")
    items, err = await probe.log_sources()
    if err:
        return _unknown("ingest_freshness", title, err)
    warn_h = _env_int("RST_PLATFORM_STALE_WARN_H", 6)
    fail_h = _env_int("RST_PLATFORM_STALE_FAIL_H", 24)
    now_ms = time.time() * 1000
    stale_warn, stale_fail = [], []
    for ls in items:
        if not ls.get("enabled", True) or ls.get("internal") or ls.get("auto_discovered"):
            continue
        last = ls.get("last_event_time")
        try:
            age_h = (now_ms - float(last)) / 3_600_000
        except (TypeError, ValueError):
            continue
        if age_h >= fail_h:
            stale_fail.append({"name": ls.get("name"), "hours": round(age_h, 1)})
        elif age_h >= warn_h:
            stale_warn.append({"name": ls.get("name"), "hours": round(age_h, 1)})
    detail = {"stale_fail": sorted(stale_fail, key=lambda x: -x["hours"])[:50],
              "stale_warn": sorted(stale_warn, key=lambda x: -x["hours"])[:50]}
    if stale_fail:
        return _result("ingest_freshness", title, FAIL,
                       output_lang.t(f"{len(stale_fail)} 个日志源超过 {fail_h} 小时没有新事件。",
                                     f"{len(stale_fail)} log source(s) have sent no events for over {fail_h} hours."), detail,
                       output_lang.t("先看这些源对应的采集器/代理是否还在跑；QRadar 不会为静默的源报警，规则也就不会触发。",
                                     "First check that the collectors / agents behind these sources are still running; QRadar does not alert on a silent source, so its rules never fire."))
    if stale_warn:
        return _result("ingest_freshness", title, WARN,
                       output_lang.t(f"{len(stale_warn)} 个日志源 {warn_h}–{fail_h} 小时没有新事件。",
                                     f"{len(stale_warn)} log source(s) have sent no events for {warn_h}–{fail_h} hours."), detail,
                       output_lang.t("低频源可能正常；高频源（防火墙、AD）静默几小时就是采集故障。",
                                     "Low-volume sources may be fine; a high-volume source (firewall, AD) silent for hours is a collection failure."))
    return _result("ingest_freshness", title, OK,
                   output_lang.t("启用日志源都在持续上报。", "All enabled log sources are reporting."), detail, "")


async def check_offense_backlog() -> dict:
    title = _title("check_offense_backlog")
    rows, err = await probe.open_offense_count()
    if err:
        return _unknown("offense_backlog", title, err)
    warn_n = _env_int("RST_PLATFORM_OFFENSE_WARN", 200)
    fail_n = _env_int("RST_PLATFORM_OFFENSE_FAIL", 800)
    old_days = _env_int("RST_PLATFORM_OFFENSE_OLD_DAYS", 7)
    now_ms = time.time() * 1000
    old = [r for r in rows if r.get("start_time") and (now_ms - float(r["start_time"])) > old_days * 86_400_000]
    unassigned = [r for r in rows if not r.get("assigned_to")]
    n = len(rows)
    detail = {"open": n, "older_than_days": old_days, "old": len(old), "unassigned": len(unassigned), "capped": n >= 1000}
    if n >= fail_n:
        return _result("offense_backlog", title, FAIL,
                       output_lang.t(f"OPEN Offense ≥ {n}，其中 {len(old)} 个超过 {old_days} 天未处置。",
                                     f"OPEN offenses ≥ {n}, {len(old)} of them untouched for over {old_days} days."), detail,
                       output_lang.t("用「批量研判」按规则+来源聚类后成批关闭；对反复产生的规则先调优（BB 白名单、阈值）。",
                                     "Use Triage to cluster by rule + source and close them in batches; tune the rules that keep firing first (BB allowlists, thresholds)."))
    if n >= warn_n or (n and len(old) / n > 0.5):
        return _result("offense_backlog", title, WARN,
                       output_lang.t(f"OPEN Offense {n} 个，{len(old)} 个超过 {old_days} 天，{len(unassigned)} 个未分配。",
                                     f"{n} OPEN offenses, {len(old)} older than {old_days} days, {len(unassigned)} unassigned."), detail,
                       output_lang.t("积压意味着新 Offense 淹没在旧 Offense 里；分配责任人并按周清理。",
                                     "A backlog buries new offenses under old ones; assign owners and clear it weekly."))
    return _result("offense_backlog", title, OK,
                   output_lang.t(f"OPEN Offense {n} 个，{len(unassigned)} 个未分配。",
                                 f"{n} OPEN offenses, {len(unassigned)} unassigned."), detail, "")


async def check_auto_discovered() -> dict:
    title = _title("check_auto_discovered")
    items, err = await probe.log_sources()
    if err:
        return _unknown("auto_discovered", title, err)
    auto = [ls for ls in items if ls.get("auto_discovered") and ls.get("enabled", True)]
    generic = [ls for ls in auto if "unknown" in str(ls.get("name") or "").lower()
               or "generic" in str(ls.get("name") or "").lower() or str(ls.get("type_id")) in ("2", "18", "42")]
    detail = {"auto_discovered": len(auto), "generic_like": [ls.get("name") for ls in generic[:30]]}
    if generic:
        return _result("auto_discovered", title, WARN,
                       output_lang.t(f"{len(generic)} 个自动发现的日志源类型不明确（Unknown/Generic）。",
                                     f"{len(generic)} auto-discovered log source(s) have an unclear type (Unknown/Generic)."), detail,
                       output_lang.t("这些源的事件多半解析成 Stored/Unknown，规则匹配不到；到 Log Sources 里改成正确的类型并确认。",
                                     "Their events mostly parse as Stored/Unknown, so rules never match; set the correct type in Log Sources and confirm."))
    return _result("auto_discovered", title, OK,
                   output_lang.t(f"{len(auto)} 个自动发现日志源，类型均已识别。",
                                 f"{len(auto)} auto-discovered log sources, all types recognized."), detail, "")


_CHECK_FNS = ("check_console", "check_hosts", "check_eps_license", "check_log_sources",
              "check_ingest_freshness", "check_offense_backlog", "check_auto_discovered")

# (zh, en), resolved per request by _title().
_TITLES = {
    "check_console": ("Console 连接与版本", "Console connection and version"),
    "check_hosts": ("受管主机状态", "Managed hosts"),
    "check_eps_license": ("EPS 许可占用", "EPS license usage"),
    "check_log_sources": ("日志源状态", "Log source status"),
    "check_ingest_freshness": ("日志接入新鲜度", "Ingest freshness"),
    "check_offense_backlog": ("Offense 积压", "Offense backlog"),
    "check_auto_discovered": ("自动发现日志源", "Auto-discovered log sources"),
}


async def run_all() -> dict:
    results: list[dict] = []
    console = await _safe_run("check_console", check_console())
    results.append(console)
    if console["verdict"] == FAIL:
        # Nothing else can answer while the Console is down; report that once.
        for name in _CHECK_FNS[1:]:
            results.append(_unknown(name.removeprefix("check_"), _title(name),
                                    output_lang.t("Console 不可达", "Console unreachable")))
    else:
        for name in _CHECK_FNS[1:]:
            results.append(await _safe_run(name, globals()[name]()))

    counts = {OK: 0, WARN: 0, FAIL: 0, UNKNOWN: 0}
    overall = OK
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        if _SEVERITY[r["verdict"]] > _SEVERITY[overall]:
            overall = r["verdict"]
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "verdict": overall,
            "counts": counts, "checks": results}


async def _safe_run(name: str, coro) -> dict:
    try:
        return await coro
    except Exception as e:  # noqa: BLE001
        logger.warning("check_failed", extra={"check": name, "error": str(e)})
        return _unknown(name.removeprefix("check_"), _title(name), output_lang.t(f"内部错误：{e}", f"internal error: {e}"))
