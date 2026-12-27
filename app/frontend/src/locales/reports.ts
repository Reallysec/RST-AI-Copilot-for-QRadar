// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 运营报告页。样板见 `shell.ts` 开头。 */
export type ReportsKey =
  | 'title'
  | 'secPeriod'
  | 'periodDaily'
  | 'periodDailyHint'
  | 'periodWeekly'
  | 'periodWeeklyHint'
  | 'periodMonthly'
  | 'periodMonthlyHint'
  | 'selected'
  | 'regenerate'
  | 'emptyPick'
  | 'generating'
  | 'secPatrol'
  | 'patrolTitle'
  | 'patrolEmpty'
  | 'patrolLocked'
  | 'aboutEnterprise'
  | 'noBody'
  | 'downloadMd'
  | 'healthTitle'
  | 'healthQradarOk'
  | 'healthQradarFail'
  | 'historyLoadFailed'
  | 'degradedTitle'
  | 'degradedBody'
  | 'provDisabled'
  | 'provFailing'
  | 'provHealthy'
  | 'colConsecFail'
  | 'healthAuditOn'
  | 'healthAuditOff'
  | 'triageTitle'
  | 'triageSummary'
  | 'triageHigh'
  | 'legacyPill'
  | 'legacyBody'
  | 'reportRange'
  | 'secExec'
  | 'secTimeline'
  | 'timelineTitle'
  | 'unitAlerts'
  | 'noAlertsInPeriod'
  | 'severityMix'
  | 'centerAlerts'
  | 'secTopRulesEntities'
  | 'topRules'
  | 'topEntities'
  | 'secByAction'
  | 'byActionTitle'
  | 'noActionData'
  | 'secTopIndexUser'
  | 'topIndexes'
  | 'successRate'
  | 'topUsers'
  | 'secProviders'
  | 'providersTitle'
  | 'providersEmpty'
  | 'colStatus'
  | 'secFullReport'
  | 'markdownTitle'
  | 'noData'
  | 'kpiTotalLabel'
  | 'kpiTotal'
  | 'kpiUrgentLabel'
  | 'kpiUrgent'
  | 'kpiEntitiesLabel'
  | 'kpiEntities'
  | 'kpiAnalyzedLabel'
  | 'kpiAnalyzed'
  | 'chartCount'

export const reportsCopy = {
  zh: {
    title: '运营报告',
    secPeriod: '报告周期与时间区间',
    periodDaily: '日报',
    periodDailyHint: '过去 24 小时',
    periodWeekly: '周报',
    periodWeeklyHint: '过去 7 天',
    periodMonthly: '月报',
    periodMonthlyHint: '过去 30 天',
    selected: '选中',
    regenerate: '重新生成',
    emptyPick: '选一个周期，生成本期安全运营报告',
    generating: '正在汇总告警态势与合规数据…',

    secPatrol: '自动巡检归档',
    patrolTitle: '自动巡检历史',
    patrolEmpty:
      '还没有自动巡检报告。在「对外通道 → 推送排期」里选周期和时间即可自动生成归档（也可用环境变量 RST_REPORT_SCHEDULE=daily,weekly,monthly）；可选 RST_REPORT_TRIAGE=1 开启分诊。',
    patrolLocked: '定时生成和推送报表是企业版功能。在本页手动生成报表不受影响。',
    aboutEnterprise: '了解企业版',
    historyLoadFailed: '巡检历史加载失败：{error}',
    noBody: '（无正文）',
    downloadMd: '下载 .md',
    healthTitle: '系统健康巡检',
    healthQradarOk: 'QRadar 可达',
    healthQradarFail: 'QRadar 不可达',
    healthAuditOn: '审计已开',
    healthAuditOff: '审计未开',
    triageTitle: '告警分诊巡检',
    triageSummary: '分诊 {n} 簇',
    triageHigh: ' · 高危 {n}',

    legacyPill: '旧格式报告',
    legacyBody: '此报告为旧版结构，无法显示分层卡片。若刚更新后端，请重启网关进程后重新生成。',
    reportRange: '{start} → {end} · 生成于 {generated}',
    degradedTitle: '部分数据没取到，下面的数字不完整',
    degradedBody: '{sources}：这些来源读取失败，相应的 0 不代表这段时间真的没有。',

    secExec: '执行摘要',
    secTimeline: '告警时间线与严重度分布',
    timelineTitle: '告警时间线',
    unitAlerts: '条',
    noAlertsInPeriod: '这个周期没有告警',
    severityMix: '严重度分布',
    centerAlerts: '告警',

    secTopRulesEntities: 'Top 规则与 Top 实体',
    topRules: 'Top 规则',
    topEntities: 'Top 实体',


    secByAction: '调用按动作分布',
    byActionTitle: '按动作分布',
    noActionData: '无 action 数据',

    secTopIndexUser: 'Top 数据源与 Top 用户',
    topIndexes: 'Top 数据源',
    successRate: '调用成功率 {rate}%',
    topUsers: 'Top 用户',

    secProviders: '模型服务健康',
    providersTitle: 'Provider 健康',
    providersEmpty: '暂无可用的模型服务',
    colStatus: '状态',
    colConsecFail: '连续失败',
    provDisabled: '已停用',
    provFailing: '故障',
    provHealthy: '正常',

    secFullReport: '报告全文',
    markdownTitle: 'Markdown 全文',
    noData: '无数据',

    kpiTotalLabel: '这个周期',
    kpiTotal: '告警总数',
    kpiUrgentLabel: '需要先看的',
    kpiUrgent: '严重 + 高危',
    kpiEntitiesLabel: '涉及主机 / 账号 / IP',
    kpiEntities: '受影响实体',
    kpiAnalyzedLabel: '走过调查或分诊',
    kpiAnalyzed: '已分析',
    chartCount: '次数',
  },
  en: {
    title: 'Reports',
    secPeriod: 'Reporting period',
    periodDaily: 'Daily',
    periodDailyHint: 'Last 24 hours',
    periodWeekly: 'Weekly',
    periodWeeklyHint: 'Last 7 days',
    periodMonthly: 'Monthly',
    periodMonthlyHint: 'Last 30 days',
    selected: 'Selected',
    regenerate: 'Regenerate',
    emptyPick: 'Pick a period to generate its security operations report',
    generating: 'Aggregating offense posture and compliance data…',

    secPatrol: 'Scheduled report archive',
    patrolTitle: 'Scheduled reports',
    patrolEmpty:
      'No scheduled reports yet. Pick periods and a time under Outbound channels → Schedule to generate and archive them (or set RST_REPORT_SCHEDULE=daily,weekly,monthly); RST_REPORT_TRIAGE=1 turns on triage.',
    patrolLocked: 'Generating and sending reports on a schedule is an Enterprise feature. You can still generate reports by hand on this page.',
    aboutEnterprise: 'About Enterprise',
    historyLoadFailed: 'Could not load scheduled reports: {error}',
    noBody: '(no body)',
    downloadMd: 'Download .md',
    healthTitle: 'System health check',
    healthQradarOk: 'QRadar reachable',
    healthQradarFail: 'QRadar unreachable',
    healthAuditOn: 'Audit on',
    healthAuditOff: 'Audit off',
    triageTitle: 'Offense triage sweep',
    triageSummary: '{n} triage clusters',
    triageHigh: ' · {n} high',

    legacyPill: 'Legacy format',
    legacyBody:
      'This report uses the old structure and cannot be shown as tiered cards. If you just updated the backend, restart the gateway process and regenerate it.',
    reportRange: '{start} → {end} · generated {generated}',
    degradedTitle: 'Some data could not be read — the numbers below are incomplete',
    degradedBody: '{sources}: these sources failed to load, so their zeros do not mean the period was quiet.',

    secExec: 'Executive summary',
    secTimeline: 'Offense timeline and severity mix',
    timelineTitle: 'Offense timeline',
    unitAlerts: 'offenses',
    noAlertsInPeriod: 'No offenses in this period',
    severityMix: 'Severity mix',
    centerAlerts: 'offenses',

    secTopRulesEntities: 'Top rules and top entities',
    topRules: 'Top rules',
    topEntities: 'Top entities',


    secByAction: 'Calls by action',
    byActionTitle: 'By action',
    noActionData: 'No action data',

    secTopIndexUser: 'Top data sources and top users',
    topIndexes: 'Top data sources',
    successRate: '{rate}% of calls succeeded',
    topUsers: 'Top users',

    secProviders: 'Model provider health',
    providersTitle: 'Provider health',
    providersEmpty: 'No model provider available',
    colStatus: 'Status',
    colConsecFail: 'Consec. fail',
    provDisabled: 'disabled',
    provFailing: 'failing',
    provHealthy: 'healthy',

    secFullReport: 'Full report',
    markdownTitle: 'Markdown source',
    noData: 'No data',

    kpiTotalLabel: 'This period',
    kpiTotal: 'Offenses',
    kpiUrgentLabel: 'Look at these first',
    kpiUrgent: 'Critical + high',
    kpiEntitiesLabel: 'Hosts / accounts / IPs involved',
    kpiEntities: 'Entities affected',
    kpiAnalyzedLabel: 'Went through investigation or triage',
    kpiAnalyzed: 'Analysed',
    chartCount: 'Calls',
  },
} satisfies Bundle<ReportsKey>
