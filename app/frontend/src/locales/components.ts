// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * 跨页共用的部件文案：时间区间选择器、结果表、索引选择器、查询历史抽屉、
 * 命令面板、DSL 预览、错误边界。
 *
 * 它们跟页面不是一对一的（时间选择器在四个页面上、结果表在两个），所以不跟着
 * 任何一页的文件走；但也不属于 `common.ts` —— 那里放的是「改一处该影响所有页」
 * 的词，这里是具体部件自己的说法。
 */
export type ComponentsKey =
  // 时间区间选择器
  | 'unitMinute'
  | 'unitHour'
  | 'unitDay'
  | 'recentN'
  | 'allTime'
  | 'now'
  | 'pickOnCalendar'
  | 'errPickDay'
  | 'errEndBeforeStart'
  | 'presets'
  | 'startTime'
  | 'endTime'
  | 'apply'
  // 结果表
  | 'copyFailed'
  | 'noDocs'
  | 'noDocsHint'
  | 'selectedRows'
  | 'copyJson'
  | 'exportCsv'
  | 'clear'
  | 'clickToSort'
  | 'notSortable'
  | 'colActions'
  | 'selectRow'
  | 'explainWithAi'
  | 'explain'
  | 'investigateAsAlert'
  | 'investigate'
  | 'columnsCount'
  | 'filterFields'
  | 'noMatchingField'
  | 'selectAll'
  | 'restoreDefault'
  | 'perPage'
  | 'prevPage'
  | 'nextPage'
  | 'paginationInfo'
  | 'collapse'
  // 索引选择器
  | 'indexPlaceholder'
  // 查询历史
  | 'recentLocal'
  | 'queryHistory'
  | 'confirmClearHistory'
  | 'clearHistory'
  | 'emptyShort'
  | 'historyEmpty'
  | 'confidence'
  | 'confHigh'
  | 'confMedium'
  | 'confLow'
  | 'replay'
  | 'replayTitle'
  // 命令面板
  | 'newThread'
  | 'newThreadHint'
  | 'palettePlaceholder'
  | 'paletteSearchAria'
  | 'commandsAria'
  | 'noMatchingCommand'
  | 'hintMove'
  | 'hintRun'
  | 'hintClose'
  | 'nItems'
  // DSL 预览
  | 'errEmpty'
  | 'errNotSelect'
  | 'errNoSource'
  | 'editAqlTitle'
  | 'edit'
  | 'saveTitleInvalid'
  | 'saveTitleValid'
  | 'expandAll'
  | 'aqlValid'
  | 'saveHint'
  // 首页运营概览
  | 'ovAlerts'
  | 'ovUrgent'
  | 'ovNoUrgent'
  | 'ovAlertsSummary'
  | 'ovLogSources'
  | 'ovNotScored'
  | 'ovEps'
  | 'ovNeverRan'
  | 'ovLogSourcesSummary'
  | 'ovPlatform'
  | 'ovAllPass'
  | 'ovNeedsWork'
  | 'ovPlatformSummary'
  | 'ovAnalysis'
  | 'ovReplayable'
  | 'ovAnalysisSummary'
  | 'ovSeeAll'
  | 'ovUnreadable'
  // 图表块
  | 'chartEmpty'
  | 'donutTotalAria'
  // 会话列表 / 输入框
  | 'threadAll'
  | 'threadPinned'
  | 'threadToday'
  | 'threadEarlier'
  | 'newThreadAria'
  | 'noThreads'
  | 'inProgress'
  | 'recentThreads'
  | 'deleteThreadAria'
  | 'starterOptionsTitle'
  | 'starterOptionsClose'
  | 'starterOptionsCustom'
  | 'starterMoreAngles'
  | 'starterMoreAnglesBusy'
  | 'starterMoreAnglesNone'
  | 'starterAngleJoin'
  | 'askCopilot'
  | 'stopGenerating'
  | 'send'
  // 首屏搜索框
  // 错误边界
  | 'boundaryTitle'
  | 'boundaryBody'
  | 'retryRender'
  | 'reloadPage'
  // 首页「初始配置」清单（与 Elastic 产品线同文同序）
  | 'setupTitle'
  | 'setupProgress'
  | 'setupLater'
  | 'setupDone'
  | 'setupTodo'
  | 'setupOptional'
  | 'setupQradarTitle'
  | 'setupQradarDesc'
  | 'setupLlmTitle'
  | 'setupLlmDesc'
  | 'setupLicTitle'
  | 'setupLicDesc'

export const componentsCopy = {
  zh: {
    unitMinute: '分钟',
    unitHour: '小时',
    unitDay: '天',
    recentN: '近 {n} {unit}',
    allTime: '全部时间',
    now: '现在',
    pickOnCalendar: '在日历上点一天，或点两天选一段',
    errPickDay: '请先在日历上选一天',
    errEndBeforeStart: '结束时间要晚于开始时间',
    presets: '快捷',
    startTime: '开始时间',
    endTime: '结束时间',
    apply: '应用',

    copyFailed: '复制失败',
    noDocs: '没有匹配的文档',
    noDocsHint:
      '没命中不一定是出错。可试：放宽时间窗（如 now-24h → now-7d）、放松过滤条件、换一个索引，或换个问法后重新生成 AQL。',
    selectedRows: '已选 {n} 行',
    copyJson: '复制 JSON',
    exportCsv: '导出 CSV',
    clear: '清除',
    clickToSort: '点击排序',
    notSortable: '该字段不支持排序',
    colActions: '操作',
    selectRow: '选择此行',
    explainWithAi: '用 AI 解释这条日志',
    explain: '解释',
    investigateAsAlert: '把这条作为 Offense 调查',
    investigate: '调查',
    columnsCount: '列 {shown}/{total}',
    filterFields: '过滤字段…',
    noMatchingField: '无匹配字段',
    selectAll: '全选',
    restoreDefault: '恢复默认',
    perPage: '每页',
    prevPage: '上一页',
    nextPage: '下一页',
    paginationInfo: '{from} - {to} / 共 {count} 条',
    collapse: '收起',

    indexPlaceholder: '索引名（支持 * 通配）',

    recentLocal: '本机最近 {n} 条',
    queryHistory: '查询历史',
    confirmClearHistory: '清空所有历史？',
    clearHistory: '清空',
    emptyShort: '空',
    historyEmpty: '历史是空的。运行一次查询后，问题、索引和 DSL 会自动落到这里，方便你回放。',
    confidence: '置信度 {level}',
    confHigh: '高',
    confMedium: '中',
    confLow: '低',
    replay: '重放',
    replayTitle: '把这条问题填回查询页',

    newThread: '新建会话',
    newThreadHint: '清空并回到智能查询',
    palettePlaceholder: '跳转页面或执行操作…',
    paletteSearchAria: '命令面板搜索',
    commandsAria: '命令',
    noMatchingCommand: '没有匹配 “{q}” 的命令',
    hintMove: '移动',
    hintRun: '执行',
    hintClose: '关闭',
    nItems: '{n} 项',

    errEmpty: '不能为空',
    errNotSelect: '只能是 SELECT 语句',
    errNoSource: '缺少 FROM events 或 FROM flows',
    editAqlTitle: '手动编辑 AQL',
    edit: '编辑',
    saveTitleInvalid: '修正 JSON 后才能保存',
    saveTitleValid: '保存并替换当前查询语句',
    expandAll: '展开全部 · {n} 行',
    aqlValid: 'AQL 形状合法，可保存',
    saveHint: '保存后执行你修改的版本。',

    ovAlerts: '待处置告警',
    ovUrgent: '{n} 条高危以上',
    ovNoUrgent: '无高危',
    ovAlertsSummary: '过去 24 小时进来的',
    ovLogSources: '日志源异常',
    ovNotScored: '未连接',
    ovEps: '{eps} EPS',
    ovNeverRan: '还没连上 QRadar',
    ovLogSourcesSummary: '状态异常或 6 小时没有新事件的日志源',
    ovPlatform: '平台异常',
    ovAllPass: '全部通过',
    ovNeedsWork: '需要处理',
    ovPlatformSummary: '体检里非通过的检查项',
    ovAnalysis: '分析记录',
    ovReplayable: '可回看',
    ovAnalysisSummary: '已归档的调查与分诊',
    ovSeeAll: '查看全部问题',
    ovUnreadable: '读不出来',

    chartEmpty: '这个时间窗里没有记录',
    donutTotalAria: '{title}：共 {total}',

    threadAll: '全部',
    threadPinned: '已置顶',
    threadToday: '今天',
    threadEarlier: '更早',
    newThreadAria: '新会话',
    noThreads: '还没有会话',
    inProgress: '进行中',
    recentThreads: '最近的会话',
    deleteThreadAria: '删除会话「{title}」',
    starterOptionsTitle: '{question} 可以从这几个角度看：',
    starterOptionsClose: '收起',
    starterOptionsCustom: '都不是我想问的，自己写一句…',
    starterMoreAngles: '让 AI 再想几个角度',
    starterMoreAnglesBusy: '在想…',
    starterMoreAnglesNone: '没想出新的了',
    starterAngleJoin: '',
    askCopilot: '向 Copilot 提问',
    stopGenerating: '停止生成',
    send: '发送',


    boundaryTitle: '这个页面出了点问题',
    boundaryBody: '页面在渲染时抛了异常。其他页面不受影响，可以切换导航继续使用，或重载本页。',
    retryRender: '重试渲染',
    reloadPage: '重载整页',

    setupTitle: '初始配置',
    setupProgress: '已完成 {done}/{total}',
    setupLater: '稍后',
    setupDone: '已完成',
    setupTodo: '待配置',
    setupOptional: '可选',
    setupQradarTitle: 'QRadar 连接',
    setupQradarDesc: '在「系统设置」里连上你的 QRadar Console，查询和 Offense 才有数据。',
    setupLlmTitle: '大模型',
    setupLlmDesc: '在「AI 配置」里添加一个模型供应商，才能用自然语言提问。',
    setupLicTitle: '产品激活',
    setupLicDesc: '导入 license 解锁企业版；不导入就是开源版。',
  },
  en: {
    unitMinute: 'min',
    unitHour: 'h',
    unitDay: 'd',
    recentN: 'Last {n}{unit}',
    allTime: 'All time',
    now: 'now',
    pickOnCalendar: 'Click a day, or two days for a range',
    errPickDay: 'Pick a day on the calendar first',
    errEndBeforeStart: 'The end has to be after the start',
    presets: 'Presets',
    startTime: 'Start',
    endTime: 'End',
    apply: 'Apply',

    copyFailed: 'Could not copy',
    noDocs: 'No matching documents',
    noDocsHint:
      'No hits does not mean something broke. Try widening the window (now-24h → now-7d), relaxing a filter, switching index, or rephrasing the question so the DSL is regenerated.',
    selectedRows: '{n} rows selected',
    copyJson: 'Copy JSON',
    exportCsv: 'Export CSV',
    clear: 'Clear',
    clickToSort: 'Click to sort',
    notSortable: 'This field cannot be sorted on',
    colActions: 'Actions',
    selectRow: 'Select this row',
    explainWithAi: 'Explain this log with AI',
    explain: 'Explain',
    investigateAsAlert: 'Open an Offense investigation for this',
    investigate: 'Investigate',
    columnsCount: 'Columns {shown}/{total}',
    filterFields: 'Filter fields…',
    noMatchingField: 'No field matches',
    selectAll: 'Select all',
    restoreDefault: 'Restore defaults',
    perPage: 'per page',
    prevPage: 'Previous page',
    nextPage: 'Next page',
    paginationInfo: '{from} - {to} of {count} rows',
    collapse: 'Collapse',

    indexPlaceholder: 'Index name (* wildcards allowed)',

    recentLocal: 'Last {n} on this machine',
    queryHistory: 'Query history',
    confirmClearHistory: 'Clear the whole history?',
    clearHistory: 'Clear',
    emptyShort: 'empty',
    historyEmpty:
      'The history is empty. Run a query and its question, index and DSL land here for replay.',
    confidence: 'Confidence: {level}',
    confHigh: 'high',
    confMedium: 'medium',
    confLow: 'low',
    replay: 'Replay',
    replayTitle: 'Put this question back in the query box',

    newThread: 'New conversation',
    newThreadHint: 'Clear and go back to Ask',
    palettePlaceholder: 'Go to a page or run an action…',
    paletteSearchAria: 'Command palette search',
    commandsAria: 'Commands',
    noMatchingCommand: 'No command matches "{q}"',
    hintMove: 'move',
    hintRun: 'run',
    hintClose: 'close',
    nItems: '{n} items',

    errEmpty: 'Cannot be empty',
    errNotSelect: 'Only SELECT statements are allowed',
    errNoSource: 'Missing FROM events / FROM flows',
    editAqlTitle: 'Edit the AQL by hand',
    edit: 'Edit',
    saveTitleInvalid: 'Fix the JSON before saving',
    saveTitleValid: 'Save and replace the current query',
    expandAll: 'Expand · {n} lines',
    aqlValid: 'Looks like valid AQL — ready to save',
    saveHint: 'Saving runs your edited version.',

    ovAlerts: 'Offenses to work',
    ovUrgent: '{n} high and above',
    ovNoUrgent: 'none urgent',
    ovAlertsSummary: 'arrived in the last 24 hours',
    ovLogSources: 'Log sources at risk',
    ovNotScored: 'Not connected',
    ovEps: '{eps} EPS',
    ovNeverRan: 'QRadar not connected yet',
    ovLogSourcesSummary: 'Sources errored or silent for 6 hours',
    ovPlatform: 'Platform issues',
    ovAllPass: 'all passing',
    ovNeedsWork: 'needs work',
    ovPlatformSummary: 'health checks not passing',
    ovAnalysis: 'Investigations',
    ovReplayable: 'replayable',
    ovAnalysisSummary: 'archived investigations and triages',
    ovSeeAll: 'See everything',
    ovUnreadable: 'unreadable',

    chartEmpty: 'Nothing in this window',
    donutTotalAria: '{title}: {total} total',

    threadAll: 'All',
    threadPinned: 'Pinned',
    threadToday: 'Today',
    threadEarlier: 'Earlier',
    newThreadAria: 'New conversation',
    noThreads: 'No conversations yet',
    inProgress: 'In progress',
    recentThreads: 'Recent conversations',
    deleteThreadAria: 'Delete conversation “{title}”',
    starterOptionsTitle: '{question} A few ways to look at it:',
    starterOptionsClose: 'Close',
    starterOptionsCustom: 'None of these. Let me write my own…',
    starterMoreAngles: 'Ask AI for a few more angles',
    starterMoreAnglesBusy: 'Thinking…',
    starterMoreAnglesNone: 'Nothing new came up',
    starterAngleJoin: ' ',
    askCopilot: 'Ask the copilot',
    stopGenerating: 'Stop',
    send: 'Send',

    boundaryTitle: 'This page hit a problem',

    boundaryBody:
      'The page threw while rendering. Other pages are unaffected — navigate away and keep working, or reload this one.',
    retryRender: 'Render again',
    reloadPage: 'Reload the page',

    setupTitle: 'Initial setup',
    setupProgress: '{done} of {total} done',
    setupLater: 'Later',
    setupDone: 'Done',
    setupTodo: 'To do',
    setupOptional: 'Optional',
    setupQradarTitle: 'QRadar connection',
    setupQradarDesc: 'Connect your QRadar Console under Settings so queries and offenses have data.',
    setupLlmTitle: 'Model',
    setupLlmDesc: 'Add a model provider under AI settings to ask questions in plain language.',
    setupLicTitle: 'License',
    setupLicDesc: 'Import a license to unlock Enterprise; without one it runs as the open source edition.',
  },
} satisfies Bundle<ComponentsKey>
