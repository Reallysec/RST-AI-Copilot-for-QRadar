// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/* 规则副驾页（DetectionRulePage）的文案。 */
export type DetectionRuleKey =
  | 'title'
  | 'handoffNote'
  | 'errGenerate'
  | 'okSaved'
  | 'errSave'
  | 'secIntent'
  | 'secResult'
  | 'cardIntentTitle'
  | 'fieldIntent'
  | 'intentPlaceholder'
  | 'fieldRuleType'
  | 'ruleTypeAuto'
  | 'generate'
  | 'generating'
  | 'examples'
  | 'ex1'
  | 'ex1q'
  | 'ex2'
  | 'ex2q'
  | 'ex3'
  | 'ex3q'
  | 'savedRules'
  | 'errLoadSaved'
  | 'errDeleteSaved'
  | 'confirmDelete'
  | 'loadFailed'
  | 'noSavedRules'
  | 'untitled'
  | 'cardRuleTitle'
  | 'confidence'
  | 'labelTags'
  | 'labelTests'
  | 'labelBuildingBlocks'
  | 'labelResponse'
  | 'labelValidationAql'
  | 'labelMitre'
  | 'labelFalsePositives'
  | 'labelTuning'
  | 'labelSimilar'
  | 'responseActions'
  | 'responseIndex'
  | 'responseName'
  | 'responseAnnotation'
  | 'responseRefSet'
  | 'dialSeverity'
  | 'dialCredibility'
  | 'dialRelevance'
  | 'runValidation'
  | 'runValidationTitle'
  | 'showFullJson'
  | 'copyJson'
  | 'copyTests'
  | 'copyFailed'
  | 'saveRule'
  | 'saveRuleTitle'
  | 'showDeploySteps'
  | 'step1'
  | 'step2'
  | 'step3Strong'
  | 'step3Rest'
  | 'step4'
  | 'enabledTitle'
  | 'refusalTitle'
  | 'suggestLabel'
  | 'suggestBody'

export const detectionRuleCopy = {
  zh: {
    title: '规则副驾',
    handoffNote: '已带入调查结论，可按需调整。',
    errGenerate: '生成失败',
    okSaved: '已存入规则库 · 全队可见',
    errSave: '保存失败',
    secIntent: '检测意图',
    secResult: '生成结果',
    cardIntentTitle: '描述检测意图',
    fieldIntent: '检测意图',
    intentPlaceholder: '例如：同一源 IP 5 分钟内对不同账号认证失败 ≥ 5 次，排除漏扫器',
    fieldRuleType: '规则类型',
    ruleTypeAuto: '规则类型：自动',
    generate: '生成规则设计',
    generating: '生成中…',
    examples: '示例',
    ex1: '5 分钟内同源 IP 认证失败 ≥ 5 次',
    ex1q: '同一源 IP 在 5 分钟内对不同账号认证失败至少 5 次，排除 BB:HostDefinition: Vulnerability Scanners 里的主机',
    ex2: '内网主机首次外联高危端口',
    ex2q: '内网主机向外网 445、3389、23 端口发起连接，且该目的 IP 在过去 7 天从未出现过',
    ex3: '非工作时间管理员账号登录成功',
    ex3q: '管理员组账号在 22:00 到 06:00 之间登录成功，且来源 IP 不在办公网段参考集里',
    savedRules: '已生成规则',
    errLoadSaved: '加载失败',
    errDeleteSaved: '删除失败',
    confirmDelete: '删除已保存的规则「{name}」？此操作不可撤销。',
    loadFailed: '加载失败：{err}',
    noSavedRules: '还没有保存的规则',
    untitled: '(未命名)',
    cardRuleTitle: '规则设计',
    confidence: '置信度 {level}',
    labelTags: '标签',
    labelTests: 'Rule Wizard 测试条件（按顺序添加）',
    labelBuildingBlocks: '用到的 Building Block',
    labelResponse: '规则响应',
    labelValidationAql: '回测 AQL（在历史数据上验证这条逻辑会命中什么）',
    labelMitre: 'MITRE ATT&CK',
    labelFalsePositives: '可能的误报',
    labelTuning: '调优建议',
    labelSimilar: '现网已有的相似规则',
    responseActions: '动作',
    responseIndex: 'Offense 索引字段',
    responseName: 'Offense 名称',
    responseAnnotation: '备注',
    responseRefSet: '写入参考集',
    dialSeverity: 'severity',
    dialCredibility: 'credibility',
    dialRelevance: 'relevance',
    runValidation: '在智能查询里跑回测',
    runValidationTitle: '把回测 AQL 带到智能查询页执行，先看命中量和误报再去向导里配',
    showFullJson: '查看完整设计 JSON',
    copyJson: '复制 JSON',
    copyTests: '复制测试条件',
    copyFailed: '复制失败',
    saveRule: '存为规则',
    saveRuleTitle: '存入团队规则库，稍后可加载回填',
    showDeploySteps: '查看在 QRadar 配置的步骤',
    step1: '先点「在智能查询里跑回测」，看最近 7 天命中多少、有没有明显误报',
    step2: '进入 QRadar → Offenses → Rules → Actions → New Event Rule，按上面的测试条件逐条添加',
    step3Strong: '规则响应按「规则响应」一节配置',
    step3Rest: '，Offense 索引字段决定同一攻击会不会合并成一个 Offense',
    step4: '先以 Rule 形式启用一周观察，误报多就按「调优建议」加 BB 或参考集白名单',
    enabledTitle: '本产品不会自动创建或启用 QRadar 规则，由分析师在向导里操作',
    refusalTitle: '模型选择拒答',
    suggestLabel: '建议：',
    suggestBody:
      '重新组织问题，明确触发条件、时间窗与字段（例如 sourceip / username / QID 名称），或用上方示例作为模板。',
  },
  en: {
    title: 'Rule copilot',
    handoffNote: 'Carried the investigation over — adjust it as needed.',
    errGenerate: 'Generation failed',
    okSaved: 'Saved to the rule library · visible to the whole team',
    errSave: 'Save failed',
    secIntent: 'Detection intent',
    secResult: 'Rule design',
    cardIntentTitle: 'Describe the detection',
    fieldIntent: 'Detection intent',
    intentPlaceholder: 'e.g. the same source IP fails authentication for different accounts 5+ times in 5 minutes, excluding scanners',
    fieldRuleType: 'Rule type',
    ruleTypeAuto: 'Rule type: auto',
    generate: 'Generate rule design',
    generating: 'Generating…',
    examples: 'Examples',
    ex1: 'Same source IP, 5+ auth failures in 5 minutes',
    ex1q: 'The same source IP fails authentication for at least 5 different accounts within 5 minutes, excluding hosts in BB:HostDefinition: Vulnerability Scanners',
    ex2: 'Internal host first contacts a risky external port',
    ex2q: 'An internal host connects outbound to port 445, 3389 or 23 and the destination IP has not been seen in the last 7 days',
    ex3: 'Admin login outside business hours',
    ex3q: 'An admin-group account logs in successfully between 22:00 and 06:00 from a source IP not in the office-network reference set',
    savedRules: 'Saved rules',
    errLoadSaved: 'Could not load',
    errDeleteSaved: 'Delete failed',
    confirmDelete: 'Delete the saved rule “{name}”? This cannot be undone.',
    loadFailed: 'Could not load: {err}',
    noSavedRules: 'No saved rules yet',
    untitled: '(untitled)',
    cardRuleTitle: 'Rule design',
    confidence: 'Confidence {level}',
    labelTags: 'Tags',
    labelTests: 'Rule Wizard tests (add in order)',
    labelBuildingBlocks: 'Building blocks used',
    labelResponse: 'Rule response',
    labelValidationAql: 'Back-test AQL (what this logic would have matched)',
    labelMitre: 'MITRE ATT&CK',
    labelFalsePositives: 'Likely false positives',
    labelTuning: 'Tuning',
    labelSimilar: 'Similar rules already on the Console',
    responseActions: 'Actions',
    responseIndex: 'Offense index field',
    responseName: 'Offense name',
    responseAnnotation: 'Annotation',
    responseRefSet: 'Add to reference set',
    dialSeverity: 'severity',
    dialCredibility: 'credibility',
    dialRelevance: 'relevance',
    runValidation: 'Back-test in Ask AI',
    runValidationTitle: 'Run the back-test AQL on the query page to see hits and false positives before building the rule',
    showFullJson: 'Show the full design JSON',
    copyJson: 'Copy JSON',
    copyTests: 'Copy tests',
    copyFailed: 'Could not copy',
    saveRule: 'Save rule',
    saveRuleTitle: 'Save to the team rule library to reload later',
    showDeploySteps: 'How to build it in QRadar',
    step1: 'Run the back-test first: how many hits over 7 days, any obvious false positives',
    step2: 'QRadar → Offenses → Rules → Actions → New Event Rule; add the tests above in order',
    step3Strong: 'Configure the response as listed',
    step3Rest: '; the offense index field decides whether one attack becomes one offense',
    step4: 'Enable as a Rule for a week; if noisy, add the BB / reference-set exclusions from Tuning',
    enabledTitle: 'This product never creates or enables QRadar rules — the analyst does that in the wizard',
    refusalTitle: 'The model declined',
    suggestLabel: 'Suggestion: ',
    suggestBody:
      'Rephrase with explicit trigger conditions, time window and fields (e.g. sourceip / username / QID name), or start from an example above.',
  },
} satisfies Bundle<DetectionRuleKey>
