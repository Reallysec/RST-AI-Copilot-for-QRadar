// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 安全态势页。样板见 `shell.ts` 开头。 */
export type PostureKey =
  | 'title'
  | 'updatedAt'
  | 'pause'
  | 'resume'
  | 'secKpi'
  | 'kpiTotalLabel'
  | 'kpiTotalTitle'
  | 'kpiUrgentLabel'
  | 'kpiUrgentTitle'
  | 'kpiLogSourceNever'
  | 'kpiLogSourceLabel'
  | 'kpiLogSourceTitle'
  | 'kpiPlatformLabel'
  | 'kpiPlatformTitle'
  | 'kpiUrgentBadge'
  | 'kpiClearBadge'
  | 'kpiNeedsWork'
  | 'recentSearch'
  | 'colSeverity'
  | 'colRule'
  | 'colSubject'
  | 'colTime'
  | 'secTimeline'
  | 'timelineTitle'
  | 'unitAlerts'
  | 'noAlertsInWindow'
  | 'severityMix'
  | 'secLists'
  | 'noisyTitle'
  | 'noisyMeta'
  | 'recentTitle'
  | 'goTriage'
  | 'secArchive'
  | 'archivedCount'
  | 'goArchive'

export const postureCopy = {
  zh: {
    title: '安全态势',
    updatedAt: '更新于 {time}',
    pause: '暂停刷新',
    resume: '继续刷新',

    secKpi: '关键指标',
    kpiTotalLabel: '这个时间窗内',
    kpiTotalTitle: '告警总数',
    kpiUrgentLabel: '需要先看的',
    kpiUrgentTitle: '严重 + 高危',
    kpiLogSourceNever: '还没连上 QRadar',
    kpiLogSourceLabel: '状态异常或 6 小时无事件',
    kpiLogSourceTitle: '日志源异常',
    kpiPlatformLabel: '体检里非通过的检查项',
    kpiPlatformTitle: '平台异常',
    kpiUrgentBadge: '需先看',
    kpiClearBadge: '无高危',
    kpiNeedsWork: '需处理',
    recentSearch: '搜规则 / 主体…',
    colSeverity: '严重度',
    colRule: '规则',
    colSubject: '主体',
    colTime: '时间',

    secTimeline: '告警时间线与严重度分布',
    timelineTitle: '告警时间线',
    unitAlerts: '条',
    noAlertsInWindow: '这个时间窗内没有告警',
    severityMix: '严重度分布',

    secLists: '告警最多的规则与最新告警',
    noisyTitle: '告警最多的规则 Top 10',
    noisyMeta: '{n} 条',
    recentTitle: '最新告警 Top 10',
    goTriage: '去处置',

    secArchive: '分析记录归档',
    archivedCount: '已归档的调查与分诊 {n} 条',
    goArchive: '去分析记录',
  },
  en: {
    title: 'Security posture',
    updatedAt: 'Updated {time}',
    pause: 'Pause refresh',
    resume: 'Resume refresh',

    secKpi: 'Key figures',
    kpiTotalLabel: 'In this window',
    kpiTotalTitle: 'Offenses',
    kpiUrgentLabel: 'Look at these first',
    kpiUrgentTitle: 'Critical + high',
    kpiLogSourceNever: 'QRadar not connected',
    kpiLogSourceLabel: 'Errored or silent for 6h',
    kpiLogSourceTitle: 'Log sources at risk',
    kpiPlatformLabel: 'Health checks not passing',
    kpiPlatformTitle: 'Platform issues',
    kpiUrgentBadge: 'Look first',
    kpiClearBadge: 'None urgent',
    kpiNeedsWork: 'Needs work',
    recentSearch: 'Search rule / subject…',
    colSeverity: 'Severity',
    colRule: 'Rule',
    colSubject: 'Subject',
    colTime: 'Time',

    secTimeline: 'Offense timeline and severity mix',
    timelineTitle: 'Offense timeline',
    unitAlerts: 'offenses',
    noAlertsInWindow: 'No offenses in this window',
    severityMix: 'Severity mix',

    secLists: 'Top rules by offenses, and the latest offenses',
    noisyTitle: 'Top 10 rules by offenses',
    noisyMeta: '{n} offenses',
    recentTitle: 'Latest 10 offenses',
    goTriage: 'Work it',

    secArchive: 'Analysis archive',
    archivedCount: '{n} archived investigations and triages',
    goArchive: 'Open archive',
  },
} satisfies Bundle<PostureKey>
