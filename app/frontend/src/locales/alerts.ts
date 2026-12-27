// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 实时告警页。严重度和处置状态不在这里 —— 它们在 `common.ts`。 */
export type AlertsKey =
  | 'title'
  | 'originPoll'
  | 'originWebhook'
  | 'range1h'
  | 'range6h'
  | 'range24h'
  | 'range7d'
  | 'errLoad'
  | 'errLoadMore'
  | 'syncScopeStatus'
  | 'markedToast'
  | 'undo'
  | 'secOverview'
  | 'chartRate'
  | 'unitAlerts'
  | 'statsError'
  | 'noAlertsInWindow'
  | 'statsErrorDonut'
  | 'severityMix'
  | 'centerAlerts'
  | 'kpiAlerts'
  | 'kpiAlertsUnit'
  | 'kpiUrgent'
  | 'kpiNoisiest'
  | 'secFeed'
  | 'feedTitle'
  | 'secSummary'
  | 'sumTotalDesc'
  | 'sumUrgentDesc'
  | 'sumClosedDesc'
  | 'sumStreamLive'
  | 'sumStreamPaused'
  | 'sumStreamDown'
  | 'showClosed'
  | 'hiddenClosed'
  | 'picked'
  | 'markHandled'
  | 'markFp'
  | 'markOpen'
  | 'clearSelection'
  | 'allClosed'
  | 'loadingMoreInline'
  | 'fetchingOlder'
  | 'loadMore'
  | 'noAlertsYet'
  | 'newAlerts'
  | 'noMore'
  | 'secIngest'
  | 'filterSeverity'
  | 'filterAll'
  | 'sevWithCode'
  | 'rulePlaceholder'
  | 'views'
  | 'deleteView'
  | 'viewNamePlaceholder'
  | 'saveView'
  | 'countAlerts'
  | 'group'
  | 'paused'
  | 'pausedOffTop'
  | 'live'
  | 'resume'
  | 'pause'
  | 'sseConnected'
  | 'sseDisconnected'
  | 'liveShort'
  | 'reconnecting'
  | 'selectAlert'
  | 'collapseGroup'
  | 'expandGroup'
  | 'dispoAria'
  | 'errLoadIngest'
  | 'errSave'
  | 'ingestTitle'
  | 'fieldPollInterval'
  | 'cursor'
  | 'pillPoll'
  | 'pillEnabled'
  | 'pillNotConfigured'
  | 'rowSummarySkipped'
  | 'rowSummary'
  | 'rowRule'
  | 'unnamedOffense'
  | 'rowSubject'
  | 'rowSubjectField'
  | 'rowTime'
  | 'rowIngestedAt'
  | 'fieldEnabled'
  | 'fieldMinMagnitude'
  | 'minMagnitudeDesc'
  | 'syncNow'
  | 'syncDone'
  | 'pillDisabled'
  | 'pillMinMagnitude'
  | 'rowDescription'
  | 'rowMagnitude'
  | 'rowStatus'
  | 'rowCounts'
  | 'countsValue'
  | 'rowCategories'
  | 'rowLogSources'
  | 'rowNetworks'
  | 'rowUpdated'
  | 'notesTitle'
  | 'noNotes'
  | 'actionsTitle'
  | 'notePlaceholder'
  | 'addNote'
  | 'closeReason'
  | 'closeOffense'
  | 'noteAdded'
  | 'offenseClosed'
  | 'assignPlaceholder'
  | 'assign'
  | 'offenseAssigned'
  | 'followUp'
  | 'followUpClear'
  | 'followUpSet'
  | 'followUpCleared'
  | 'viewEvents'
  | 'viewEventsTitle'
  | 'eventsQuestion'
  | 'rawJson'
  | 'investigateTitle'
  | 'investigate'
  | 'sendToTriageTitle'
  | 'sendToTriage'
  | 'triageSourceNote'

export const alertsCopy = {
  zh: {
    title: 'Offenses 告警',
    originPoll: '定时拉取',
    originWebhook: 'Webhook 推送',

    range1h: '1 小时',
    range6h: '6 小时',
    range24h: '24 小时',
    range7d: '7 天',

    errLoad: '加载告警失败',
    errLoadMore: '加载更多告警失败',
    syncScopeStatus: '处置状态',
    markedToast: '已标记 {n} 条为「{status}」',
    undo: '撤销',

    secOverview: '告警概览',
    chartRate: '告警速率',
    unitAlerts: '条',
    statsError: '概览算不出来：{err}',
    noAlertsInWindow: '这个时间窗里没有告警',
    statsErrorDonut: '概览算不出来，下面的告警流不受影响',
    severityMix: '严重度分布',
    centerAlerts: '告警',
    kpiAlerts: '告警',
    kpiAlertsUnit: '条',
    kpiUrgent: '高危以上',
    kpiNoisiest: '告警最多的规则',

    secFeed: '告警流',
    feedTitle: '告警流',
    secSummary: '摘要',
    sumTotalDesc: '{range}内进来的告警',
    sumUrgentDesc: '严重 + 高危',
    sumClosedDesc: '已处置 / 误报（这条流共 {n} 条）',
    sumStreamLive: '实时推送中，新告警自动进流',
    sumStreamPaused: '已手动暂停，新告警先攒着',
    sumStreamDown: '连接断开，正在重连',
    showClosed: '显示已处置 / 误报',
    hiddenClosed: '已隐藏 {n} 条已处置 / 误报',
    picked: '已选 {n} 条',
    markHandled: '标记已处置',
    markFp: '标记误报',
    markOpen: '恢复未处置',
    clearSelection: '清除选择',
    allClosed: '已加载的 {n} 条告警都已处置 / 标记误报。',
    loadingMoreInline: '正在加载更多…',
    fetchingOlder: '正在拉取更早的告警…',
    loadMore: '加载更多',
    noAlertsYet: '还没有同步到 Offense。确认系统设置里已连上 QRadar，再在上方同步配置里启用轮询，或点「立即同步」。',
    newAlerts: '{n} 条新告警',
    noMore: '没有更多了',
    secIngest: '告警摄取配置',

    filterSeverity: '严重度',
    filterAll: '全部',
    sevWithCode: '{name}（{code}）',
    rulePlaceholder: '规则名/ID…',
    views: '视图',
    deleteView: '删除视图 {name}',
    viewNamePlaceholder: '视图名…',
    saveView: '保存当前',
    countAlerts: '共 {n} 条',
    group: '分组',
    paused: '已暂停',
    pausedOffTop: '离顶暂停中',
    live: '实时',
    resume: '继续',
    pause: '暂停',
    sseConnected: 'SSE 已连接',
    sseDisconnected: 'SSE 断开，自动重连中',
    liveShort: '实时',
    reconnecting: '断开重连中',
    selectAlert: '选择此告警',
    collapseGroup: '收起分组',
    expandGroup: '展开分组',
    dispoAria: '处置状态（团队共享）',

    errLoadIngest: '加载摄取配置失败',
    errSave: '保存失败',
    ingestTitle: '同步设置',
    fieldPollInterval: '轮询间隔',
    cursor: '游标：{ts}',
    pillPoll: '轮询拉取',
    pillEnabled: '启用',
    pillNotConfigured: '未配置',
    rowSummarySkipped: '未生成（超出摘要时间预算）',

    rowSummary: 'AI 摘要',
    rowRule: '规则',
    unnamedOffense: '未命名 Offense',
    rowSubject: '主体',
    rowSubjectField: '主体 · {field}',
    rowTime: '发生时间',
    rowIngestedAt: '入库时间',
    fieldEnabled: '启用轮询',
    fieldMinMagnitude: '最低 magnitude',
    minMagnitudeDesc: '低于这个值的 Offense 不入库、不推送（0 = 全部）。',
    syncNow: '立即同步',
    syncDone: '同步完成，新增 {n} 个 Offense',
    pillDisabled: '已停用',
    pillMinMagnitude: 'magnitude ≥ {n}',
    rowDescription: '描述',
    rowMagnitude: 'Magnitude',
    rowStatus: '状态',
    rowCounts: '事件 / 流 / 设备',
    countsValue: '{events} 事件 · {flows} 流 · {devices} 设备',
    rowCategories: '类别',
    rowLogSources: '日志源',
    rowNetworks: '网络',
    rowUpdated: '最后更新',
    notesTitle: 'QRadar 备注',
    noNotes: '还没有备注',
    actionsTitle: '写回 QRadar',
    notePlaceholder: '备注会以「RST Copilot · 用户名」前缀写入 Offense；关闭时可留空。',
    addNote: '添加备注',
    closeReason: '关闭原因…',
    closeOffense: '关闭 Offense',
    noteAdded: '备注已写入 QRadar',
    offenseClosed: 'Offense 已关闭',
    assignPlaceholder: 'QRadar 用户名',
    assign: '分配',
    offenseAssigned: 'Offense 已分配',
    followUp: '标记跟进',
    followUpClear: '取消跟进',
    followUpSet: '已标记跟进',
    followUpCleared: '已取消跟进',
    viewEvents: '关联事件',
    viewEventsTitle: '在智能查询里用 INOFFENSE 拉出构成这个 Offense 的事件',
    eventsQuestion: 'Offense #{id} 的关联事件',

    rawJson: '原始 JSON',
    investigateTitle: '用 INOFFENSE 拉取构成该 Offense 的事件做深入调查',
    investigate: '深入调查',
    sendToTriageTitle: '把该 Offense 送去批量研判排优先级',
    sendToTriage: '送去研判',
    triageSourceNote: '来自 Offense「{name}」',
  },
  en: {
    title: 'Offenses',
    originPoll: 'Polled',
    originWebhook: 'Webhook',

    range1h: '1 hour',
    range6h: '6 hours',
    range24h: '24 hours',
    range7d: '7 days',

    errLoad: 'Could not load offenses',
    errLoadMore: 'Could not load more offenses',
    syncScopeStatus: 'Disposition',
    markedToast: 'Marked {n} as "{status}"',
    undo: 'Undo',

    secOverview: 'Offense overview',
    chartRate: 'Offense rate',
    unitAlerts: 'offenses',
    statsError: 'Overview could not be computed: {err}',
    noAlertsInWindow: 'No offenses in this window',
    statsErrorDonut: 'The overview could not be computed; the feed below is unaffected',
    severityMix: 'Severity mix',
    centerAlerts: 'offenses',
    kpiAlerts: 'Offenses',
    kpiAlertsUnit: 'offenses',
    kpiUrgent: 'High and above',
    kpiNoisiest: 'Noisiest rule',

    secFeed: 'Offense feed',
    feedTitle: 'Offense feed',
    secSummary: 'Summary',
    sumTotalDesc: 'offenses in the {range}',
    sumUrgentDesc: 'critical + high',
    sumClosedDesc: 'handled / false positive (of {n} in the stream)',
    sumStreamLive: 'live, new offenses flow in automatically',
    sumStreamPaused: 'paused by you, new offenses are buffered',
    sumStreamDown: 'disconnected, reconnecting',
    showClosed: 'Show handled / false positives',
    hiddenClosed: '{n} handled / false positives hidden',
    picked: '{n} selected',
    markHandled: 'Mark handled',
    markFp: 'Mark false positive',
    markOpen: 'Reopen',
    clearSelection: 'Clear selection',
    allClosed: 'All {n} loaded offenses are handled or marked false positive.',
    loadingMoreInline: 'Loading more…',
    fetchingOlder: 'Fetching older offenses…',
    loadMore: 'Load more',
    noAlertsYet:
      'No offenses synced yet. Check that QRadar is connected under Settings, then enable polling in the sync settings above or press Sync now.',
    newAlerts: '{n} new offenses',
    noMore: 'Nothing older',
    secIngest: 'Offense ingest configuration',

    filterSeverity: 'Severity',
    filterAll: 'All',
    sevWithCode: '{name} ({code})',
    rulePlaceholder: 'Rule name / ID…',
    views: 'Views',
    deleteView: 'Delete the view {name}',
    viewNamePlaceholder: 'View name…',
    saveView: 'Save current',
    countAlerts: '{n} loaded',
    group: 'Group',
    paused: 'Paused',
    pausedOffTop: 'Paused (scrolled away from the top)',
    live: 'Live',
    resume: 'Resume',
    pause: 'Pause',
    sseConnected: 'SSE connected',
    sseDisconnected: 'SSE disconnected, reconnecting',
    liveShort: 'Live',
    reconnecting: 'Reconnecting',
    selectAlert: 'Select this offense',
    collapseGroup: 'Collapse the group',
    expandGroup: 'Expand the group',
    dispoAria: 'Disposition (shared with the team)',

    errLoadIngest: 'Could not load the ingest configuration',
    errSave: 'Save failed',
    ingestTitle: 'Sync settings',
    fieldPollInterval: 'Poll interval',
    cursor: 'Cursor: {ts}',
    pillPoll: 'Polling',
    pillEnabled: 'on',
    pillNotConfigured: 'not configured',
    rowSummarySkipped: 'not generated (past the summary time budget)',

    rowSummary: 'AI summary',
    rowRule: 'Rule',
    unnamedOffense: 'Unnamed offense',
    rowSubject: 'Subject',
    rowSubjectField: 'Subject · {field}',
    rowTime: 'Occurred',
    rowIngestedAt: 'Ingested',
    fieldEnabled: 'Polling on',
    fieldMinMagnitude: 'Minimum magnitude',
    minMagnitudeDesc: 'Offenses below this are neither stored nor pushed (0 = all).',
    syncNow: 'Sync now',
    syncDone: 'Synced — {n} new offenses',
    pillDisabled: 'off',
    pillMinMagnitude: 'magnitude ≥ {n}',
    rowDescription: 'Description',
    rowMagnitude: 'Magnitude',
    rowStatus: 'Status',
    rowCounts: 'Events / flows / devices',
    countsValue: '{events} events · {flows} flows · {devices} devices',
    rowCategories: 'Categories',
    rowLogSources: 'Log sources',
    rowNetworks: 'Networks',
    rowUpdated: 'Last updated',
    notesTitle: 'QRadar notes',
    noNotes: 'No notes yet',
    actionsTitle: 'Write back to QRadar',
    notePlaceholder: 'Notes are written to the offense with an “RST Copilot · user” prefix; optional when closing.',
    addNote: 'Add note',
    closeReason: 'Closing reason…',
    closeOffense: 'Close offense',
    noteAdded: 'Note written to QRadar',
    offenseClosed: 'Offense closed',
    assignPlaceholder: 'QRadar username',
    assign: 'Assign',
    offenseAssigned: 'Offense assigned',
    followUp: 'Flag for follow-up',
    followUpClear: 'Clear follow-up',
    followUpSet: 'Flagged for follow-up',
    followUpCleared: 'Follow-up cleared',
    viewEvents: 'Events',
    viewEventsTitle: 'Pull the events behind this offense (INOFFENSE) in Ask AI',
    eventsQuestion: 'Events behind offense #{id}',

    rawJson: 'Raw JSON',
    investigateTitle: 'Pull context around this offense’s subject and investigate',
    investigate: 'Investigate',
    sendToTriageTitle: 'Send this offense to bulk triage for prioritisation',
    sendToTriage: 'Send to triage',
    triageSourceNote: 'From the offense "{name}"',
  },
} satisfies Bundle<AlertsKey>
