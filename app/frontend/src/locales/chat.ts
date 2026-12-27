// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/* 智能查询页（ChatPage）的文案。键名说这句话在干什么，不是中文原文。 */
export type ChatKey =
  | 'srTitle'
  | 'viewerName'
  | 'opener1'
  | 'opener1Opt1'
  | 'opener1Opt2'
  | 'opener1Opt3'
  | 'opener1Opt4'
  | 'opener2'
  | 'opener2Opt1'
  | 'opener2Opt2'
  | 'opener2Opt3'
  | 'opener2Opt4'
  | 'opener3'
  | 'opener3Opt1'
  | 'opener3Opt2'
  | 'opener3Opt3'
  | 'opener3Opt4'
  | 'opener4'
  | 'opener4Opt1'
  | 'opener4Opt2'
  | 'opener4Opt3'
  | 'opener4Opt4'
  | 'opener5'
  | 'opener5Opt1'
  | 'opener5Opt2'
  | 'opener5Opt3'
  | 'opener5Opt4'
  | 'opener6'
  | 'opener6Opt1'
  | 'opener6Opt2'
  | 'opener6Opt3'
  | 'opener6Opt4'
  | 'openerJoin'
  | 'heading'
  | 'subheading'
  | 'composerPlaceholder'
  | 'sourceEvents'
  | 'sourceFlows'
  | 'sourceTitle'
  | 'starterSaved'
  | 'starterSamples'
  | 'emptyThreadTitle'
  | 'currentThread'
  | 'newThread'
  | 'turnCount'
  | 'interrupted'
  | 'fixContextPrompt'
  | 'stopped'
  | 'errNoAql'
  | 'errGenerate'
  | 'promptSaveName'
  | 'okSavedQuery'
  | 'errFeedback'
  | 'triageSourceNote'
  | 'triageTruncated'
  | 'errNoReplayableQuery'
  | 'turnFailedReplay'
  | 'turnAbortedReplay'
  | 'turnPendingReplay'
  | 'threadLastFailed'
  | 'threadLastAborted'
  | 'threadLastPending'
  | 'errOpenThread'
  | 'activityGenerating'
  | 'activityExecuting'
  | 'stageUnderstand'
  | 'stageWrite'
  | 'stageRun'
  | 'stageRunPlain'
  | 'stageThinkingLabel'
  | 'stageThinkingShow'
  | 'stageThinkingHide'
  | 'stageProgressAria'
  | 'activityIdle'
  | 'phaseGenerating'
  | 'phaseExecuting'
  | 'phaseDone'
  | 'phaseError'
  | 'replay'
  | 'genCostTitle'
  | 'confidenceTitle'
  | 'confidence'
  | 'confLow'
  | 'confMedium'
  | 'confHigh'
  | 'runQuery'
  | 'gotIt'
  | 'aggRows'
  | 'hitCount'
  | 'truncatedNote'
  | 'explainResults'
  | 'sendToTriage'
  | 'emptyLead'
  | 'emptyHint'
  | 'widenWindow'
  | 'showGeneratedQuery'
  | 'handEdited'
  | 'openInConsole'
  | 'saveAsQuery'
  | 'takeFirst'
  | 'sizeTitle'
  | 'unitRows'
  | 'errConsoleLink'
  | 'windowQuestionText'
  | 'windowSynced'
  | 'windowReplaced'
  | 'windowIntersected'
  | 'retry'
  | 'repairWithError'
  | 'feedbackUpDone'
  | 'feedbackDownDone'
  | 'feedbackUpTitle'
  | 'feedbackDownTitle'
  | 'errBadAql'
  | 'negHeading'
  | 'negCommentPlaceholder'
  | 'negAqlPlaceholder'
  | 'submitFeedback'

export const chatCopy = {
  zh: {
    srTitle: '智能查询',
    /* 头像里那两个字：这个产品的账号是管理员建的，没有头像图，缩写就是全部。 */
    viewerName: '我',
    /* 六张开场卡：小白会问的那句 + 四条 AQL 一条就能答的具体问法。 */
    opener1: '有人在攻击我们吗？',
    opener1Opt1: '看看最近 24 小时认证失败最多的源 IP',
    opener1Opt2: '看看最近 24 小时对多个账号反复尝试登录的源 IP',
    opener1Opt3: '看看最近 1 小时事件量最大的源 IP 和它们触发的事件类型',
    opener1Opt4: '看看最近 24 小时 magnitude 大于 7 的事件，按 QID 名称数一下',
    opener2: '现在环境有没有异常？',
    opener2Opt1: '看看最近 1 小时每个高级类别的事件量，和昨天同一时段比',
    opener2Opt2: '看看最近 6 小时哪些日志源的事件量异常增长',
    opener2Opt3: '看看最近 1 小时被防火墙拒绝最多的目的端口',
    opener2Opt4: '看看最近 24 小时系统类别里的错误 / 崩溃事件',
    opener3: '资产有没有潜在威胁？',
    opener3Opt1: '看看最近 24 小时内网主机访问外网高危端口（445、3389、23）的流',
    opener3Opt2: '看看最近 24 小时哪些内网主机被最多不同外部 IP 连接',
    opener3Opt3: '看看最近 24 小时触发规则最多的目的主机',
    opener3Opt4: '看看最近 7 天新出现的、以前没见过的目的 IP 外联',
    opener4: '账号有没有被盗用？',
    opener4Opt1: '看看最近 24 小时同一账号从多个源 IP 登录成功的情况',
    opener4Opt2: '看看最近 24 小时非工作时间（22:00–06:00）登录成功的账号',
    opener4Opt3: '看看最近 24 小时先认证失败多次、随后成功的账号',
    opener4Opt4: '看看最近 7 天管理员账号的登录来源 IP 分布',
    opener5: '有没有人半夜偷偷操作？',
    opener5Opt1: '看看最近 7 天凌晨 0 点到 6 点的账号创建 / 权限变更事件',
    opener5Opt2: '看看最近 7 天凌晨的远程桌面登录成功事件',
    opener5Opt3: '看看最近 7 天凌晨的防火墙策略变更事件',
    opener5Opt4: '看看最近 7 天凌晨的大流量外传（按目的 IP 汇总字节数）',
    opener6: '日志接入正常吗？',
    opener6Opt1: '看看最近 1 小时每个日志源的事件量',
    opener6Opt2: '看看最近 24 小时事件量骤降到零的日志源',
    opener6Opt3: '看看最近 1 小时未解析（Unknown / Stored）的事件占比',
    opener6Opt4: '看看最近 24 小时每个日志源类型的 EPS 峰值',
    openerJoin: '',
    heading: '想查什么，直接问',
    subheading: '一句话说清你要看什么，AQL 和结果一起给你。',
    composerPlaceholder: '用一句话问，比如：最近 24 小时认证失败次数最多的 10 个源 IP',
    sourceEvents: '事件',
    sourceFlows: '网络流',
    sourceTitle: '查 Ariel 的哪张表：events（事件）或 flows（网络流）',

    starterSaved: '我的常用',
    starterSamples: '不知道从哪问起？点一张试试',
    emptyThreadTitle: '(空会话)',
    currentThread: '当前会话',
    newThread: '新会话',
    turnCount: '{n} 轮',

    interrupted: '已被新的提问打断',
    fixContextPrompt: '[上一次执行该 AQL 报错，请据此修正后重新生成]:',
    stopped: '已停止',
    errNoAql: '模型没有给出可执行的查询，换个说法再试试。',
    errGenerate: '生成失败',
    promptSaveName: '给这个查询起个名字',
    okSavedQuery: '已存为快捷查询「{name}」，新会话的起始页里一键复用',
    errFeedback: '反馈提交失败',
    triageSourceNote: '来自查询「{question}」· {source}{truncated}',
    triageTruncated: ' · 仅取前 {max}/{total} 条',
    errNoReplayableQuery: '这一轮没有留下可重跑的查询。',
    turnFailedReplay: '这一轮生成失败：{msg}',
    turnAbortedReplay: '这一轮被中断了，没有生成查询。',
    turnPendingReplay: '这一轮没有完成（网关可能在生成时重启了）。',
    threadLastFailed: '上次失败',
    threadLastAborted: '已中断',
    threadLastPending: '生成中',
    errOpenThread: '打开会话失败',

    activityGenerating: '正在把这句话翻译成 AQL…',
    activityExecuting: '正在 {scope} 上执行…',
    stageUnderstand: '理解问题',
    stageWrite: '生成 AQL',
    stageRun: '在 {scope} 上执行',
    stageRunPlain: '执行查询',
    stageThinkingLabel: 'AI 在想',
    stageThinkingShow: '展开',
    stageThinkingHide: '收起',
    stageProgressAria: '生成进度',
    activityIdle: '等待提问',

    phaseGenerating: '生成中',
    phaseExecuting: '执行中',
    phaseDone: '回答',
    phaseError: '失败',
    replay: '历史回放',
    genCostTitle: '本次生成成本：耗时 / token（或输出字符数）',
    confidenceTitle: '模型对这条查询是否问对了的自评：高 可直接用，中 建议展开核对查询，低 多半要换个说法',
    confidence: '可信度 {level}',
    confLow: '低',
    confMedium: '中',
    confHigh: '高',
    runQuery: '运行这条查询',
    gotIt: '知道了',

    aggRows: '{n} 行统计结果',
    hitCount: '命中 {n} 条',
    truncatedNote: ' · 只取了前 {shown} 条',
    explainResults: '解读这批结果',
    sendToTriage: '送去研判',
    emptyLead: '没有匹配的记录。',
    emptyHint: '常见原因：时间窗太窄、日志源名字写得和 Console 里不一致、或事件类型还没被这台 QRadar 解析出来。',
    widenWindow: '把时间放宽到最近 7 天再问一次',

    showGeneratedQuery: '查看生成的 AQL',
    handEdited: '已手改',
    openInConsole: '在 QRadar Console 中打开',
    saveAsQuery: '存为快捷查询',
    takeFirst: '取前',
    sizeTitle: '取多少行。改动会立即重新执行',
    unitRows: '行',
    errConsoleLink: 'Console 链接生成失败：{err}',

    windowQuestionText: ' · 问题里说的「{text}」',
    windowSynced: ' · 筛选器已同步',
    windowReplaced: ' · 已覆盖问题里的时间条件',
    windowIntersected: ' · 在问题的时间条件之内',

    retry: '重试',
    repairWithError: '让 AI 带着报错重修',

    feedbackUpDone: '已记录',
    feedbackDownDone: '反馈已记录',
    feedbackUpTitle: '查询是对的',
    feedbackDownTitle: '查询有问题',
    errBadAql: '这段不像一条 AQL（要以 SELECT 开头），改好再提交；或者清空它，只提交文字说明。',
    negHeading: '哪里有问题（可选）',
    negCommentPlaceholder: '说明哪里不对。例：登录失败要看 category 名 “User Login Failure”，不是 QID 4625',
    negAqlPlaceholder: '可选：粘贴正确的 AQL',
    submitFeedback: '提交反馈',
  },
  en: {
    srTitle: 'Ask AI',
    viewerName: 'Me',
    opener1: 'Is someone attacking us?',
    opener1Opt1: 'Show the source IPs with the most authentication failures in the last 24 hours',
    opener1Opt2: 'Show source IPs that tried many different accounts in the last 24 hours',
    opener1Opt3: 'Show the noisiest source IPs in the last hour and the event types they triggered',
    opener1Opt4: 'Show events with magnitude above 7 in the last 24 hours, counted by QID name',
    opener2: 'Is anything wrong right now?',
    opener2Opt1: 'Event volume per high-level category in the last hour versus the same hour yesterday',
    opener2Opt2: 'Which log sources grew abnormally in the last 6 hours',
    opener2Opt3: 'The destination ports the firewall denied most in the last hour',
    opener2Opt4: 'Error / crash events in the System category in the last 24 hours',
    opener3: 'Are our assets at risk?',
    opener3Opt1: 'Flows from internal hosts to risky external ports (445, 3389, 23) in the last 24 hours',
    opener3Opt2: 'Internal hosts contacted by the most distinct external IPs in the last 24 hours',
    opener3Opt3: 'Destination hosts that triggered the most rules in the last 24 hours',
    opener3Opt4: 'Outbound destination IPs first seen in the last 7 days',
    opener4: 'Has an account been compromised?',
    opener4Opt1: 'Accounts that logged in successfully from several source IPs in the last 24 hours',
    opener4Opt2: 'Accounts that logged in outside business hours (22:00–06:00) in the last 24 hours',
    opener4Opt3: 'Accounts with many failures followed by a success in the last 24 hours',
    opener4Opt4: 'Login source IPs of admin accounts over the last 7 days',
    opener5: 'Is anyone working at night?',
    opener5Opt1: 'Account creation / privilege changes between 00:00 and 06:00 in the last 7 days',
    opener5Opt2: 'Successful RDP logins overnight in the last 7 days',
    opener5Opt3: 'Firewall policy changes overnight in the last 7 days',
    opener5Opt4: 'Large outbound transfers overnight (bytes by destination IP) in the last 7 days',
    opener6: 'Is log collection healthy?',
    opener6Opt1: 'Event volume per log source in the last hour',
    opener6Opt2: 'Log sources whose volume dropped to zero in the last 24 hours',
    opener6Opt3: 'Share of unparsed (Unknown / Stored) events in the last hour',
    opener6Opt4: 'Peak EPS per log source type in the last 24 hours',
    openerJoin: ': ',
    heading: 'Ask what you want to see',
    subheading: 'One sentence in; the AQL and its results out.',
    composerPlaceholder: 'Ask in one sentence, e.g. top 10 source IPs by failed logins in the last 24 hours',
    sourceEvents: 'Events',
    sourceFlows: 'Flows',
    sourceTitle: 'Which Ariel table to query: events or flows',

    starterSaved: 'My saved queries',
    starterSamples: 'Not sure where to start? Try one',
    emptyThreadTitle: '(empty thread)',
    currentThread: 'Current thread',
    newThread: 'New thread',
    turnCount: '{n} turns',

    interrupted: 'Interrupted by a new question',
    fixContextPrompt: '[The previous AQL failed with this error — fix it and generate again]:',
    stopped: 'Stopped',
    errNoAql: 'The model did not produce a runnable query. Try rephrasing.',
    errGenerate: 'Generation failed',
    promptSaveName: 'Name this query',
    okSavedQuery: 'Saved as “{name}” — one click away on the start page of a new thread',
    errFeedback: 'Feedback could not be sent',
    triageSourceNote: 'From query “{question}” · {source}{truncated}',
    triageTruncated: ' · first {max} of {total} rows only',
    errNoReplayableQuery: 'This turn left no query to rerun.',
    turnFailedReplay: 'Generation failed on this turn: {msg}',
    turnAbortedReplay: 'This turn was interrupted before a query was produced.',
    turnPendingReplay: 'This turn never finished (the gateway may have restarted mid-generation).',
    threadLastFailed: 'last failed',
    threadLastAborted: 'aborted',
    threadLastPending: 'generating',
    errOpenThread: 'Could not open the thread',

    activityGenerating: 'Translating your question into AQL…',
    activityExecuting: 'Running on {scope}…',
    stageUnderstand: 'Understand',
    stageWrite: 'Write AQL',
    stageRun: 'Run on {scope}',
    stageRunPlain: 'Run the query',
    stageThinkingLabel: 'Thinking',
    stageThinkingShow: 'Show',
    stageThinkingHide: 'Hide',
    stageProgressAria: 'Generation progress',
    activityIdle: 'Waiting for a question',

    phaseGenerating: 'Generating',
    phaseExecuting: 'Running',
    phaseDone: 'Answer',
    phaseError: 'Failed',
    replay: 'Replay',
    genCostTitle: 'Cost of this generation: time / tokens (or output characters)',
    confidenceTitle: 'The model’s own confidence that it understood the question: high — use as is, medium — review the query, low — probably rephrase',
    confidence: 'Confidence {level}',
    confLow: 'low',
    confMedium: 'medium',
    confHigh: 'high',
    runQuery: 'Run this query',
    gotIt: 'Got it',

    aggRows: '{n} result rows',
    hitCount: '{n} matches',
    truncatedNote: ' · showing the first {shown}',
    explainResults: 'Interpret these results',
    sendToTriage: 'Send to triage',
    emptyLead: 'Nothing matched.',
    emptyHint: 'Usual causes: the time window is too narrow, a log source name differs from the Console, or the event type is not parsed on this QRadar yet.',
    widenWindow: 'Ask again over the last 7 days',

    showGeneratedQuery: 'Show the generated AQL',
    handEdited: 'edited',
    openInConsole: 'Open in QRadar Console',
    saveAsQuery: 'Save as a query',
    takeFirst: 'First',
    sizeTitle: 'How many rows to fetch. Changing it reruns immediately',
    unitRows: 'rows',
    errConsoleLink: 'Could not build the Console link: {err}',

    windowQuestionText: ' · “{text}” from the question',
    windowSynced: ' · filter synced',
    windowReplaced: ' · overrides the time in the question',
    windowIntersected: ' · within the question’s own time condition',

    retry: 'Retry',
    repairWithError: 'Let AI fix it using the error',

    feedbackUpDone: 'Recorded',
    feedbackDownDone: 'Feedback recorded',
    feedbackUpTitle: 'The query is right',
    feedbackDownTitle: 'The query is wrong',
    errBadAql: 'That does not look like AQL (it has to start with SELECT). Fix it, or clear it and submit the note alone.',
    negHeading: 'What went wrong (optional)',
    negCommentPlaceholder: 'Say what is wrong, e.g. failed logins are the category “User Login Failure”, not QID 4625',
    negAqlPlaceholder: 'Optional: paste the correct AQL',
    submitFeedback: 'Send feedback',
  },
} satisfies Bundle<ChatKey>
