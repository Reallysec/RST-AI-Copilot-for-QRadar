// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 系统设置页。样板见 `shell.ts` 开头。 */
export type SettingsKey =
  | 'title'
  | 'secCluster'
  | 'secDataAccess'
  | 'secVersion'
  | 'cardEsTitle'
  | 'cardDataTitle'
  | 'fieldWhitelist'
  | 'fieldMasking'
  | 'maskCloud'
  | 'maskPrivate'
  | 'maskAirgapped'
  | 'mustTestFirst'
  | 'mustFillConnection'
  | 'maskingBlocked'
  // ES 连接表单
  | 'fieldClusterUrl'
  | 'errConnect'
  | 'connOk'
  | 'connFail'
  | 'connTesting'
  | 'connUnverified'
  | 'connNotConfigured'
  | 'noUrlYet'
  | 'testing'
  | 'testConnection'
  | 'fieldToken'
  | 'tokenDesc'
  | 'fieldApiVersion'
  | 'apiVersionDesc'
  | 'fieldVerifyCerts'
  | 'verifyCertsDesc'
  | 'fieldCaPath'
  | 'caPathDesc'
  | 'noListPerm'
  // 首次安装弹窗
  | 'setupOk'
  | 'setupTitle'
  | 'setupDesc'
  | 'setupLater'
  | 'setupSaving'
  | 'setupSave'
  // 审计卡
  | 'auditCardTitle'
  | 'auditEnable'
  | 'auditIndex'
  | 'auditIndexDesc'
  | 'syslogDesc'
  | 'webhookDesc'
  | 'keepCurrent'
  | 'secretSet'
  | 'secretReplacePh'
  | 'secretClear'
  | 'secretUndoClear'
  | 'secretWillClear'
  | 'tlsVerify'
  | 'tlsVerifyDesc'
  | 'tlsDefault'
  | 'tlsOn'
  | 'tlsOff'
  // 在线更新
  | 'updateStaged'
  | 'updateCardTitle'
  | 'updateReady'
  | 'updateCurrentVersion'
  | 'updateFound'
  | 'updateStagedPending'
  | 'updateLatest'
  | 'updateUnchecked'
  | 'updateUncheckedShort'
  | 'updateCheckOff'
  | 'updateCheckOffShort'
  | 'updateDownloadTitle'
  | 'updateDownloading'
  | 'updateDownload'
  | 'updateStagedShort'
  // 保存浮条
  | 'unsavedChanges'
  | 'discard'
  | 'saveAndApply'

export const settingsCopy = {
  zh: {
    title: '系统设置',
    secCluster: 'QRadar 连接',
    secDataAccess: '数据访问范围与脱敏',
    secVersion: '版本与更新',
    cardEsTitle: 'QRadar Console 连接',
    cardDataTitle: '数据访问',
    fieldWhitelist: '日志源白名单',
    fieldMasking: '字段脱敏模式',
    /* 档位名括号里留英文 —— 这三个值要和后端设置里的值对得上，排障时截图给到的
       也是同一个词。英文那边不需要括号，档位名本来就是那个词。 */
    maskCloud: '云端（cloud）',
    maskPrivate: '私有（private）',
    maskAirgapped: '离线（airgapped）',
    mustTestFirst: '请先点「测试连接」，通过后才能保存',
    mustFillConnection: '「Console 地址」和「SEC Token」不能为空 —— 清空后保存会断开 QRadar 连接',
    maskingBlocked: '当前 license 不允许「{mode}」，可用：{available}',

    fieldClusterUrl: 'Console 地址',
    errConnect: '连接失败',
    connOk: '已连接',
    connFail: '连不上',
    connTesting: '测试中',
    connUnverified: '未验证',
    connNotConfigured: '未配置',
    noUrlYet: '尚未填写地址',
    testing: '测试中',
    testConnection: '测试连接',
    fieldToken: 'SEC Token',
    tokenDesc: 'Admin → Authorized Services 里生成的授权服务令牌；它的安全配置决定了本产品能看到哪些日志源和 Offense',
    fieldApiVersion: 'REST API 版本',
    apiVersionDesc: '留空按 20.0（QRadar 7.5）。7.4 请填 16.0',
    fieldVerifyCerts: '校验服务端证书',
    verifyCertsDesc: '建议打开：不校验时 SEC Token 走未经验证的 TLS。自签证书的 Console 在下面填签发它的 CA 路径',
    fieldCaPath: 'CA 证书路径',
    caPathDesc: '容器内路径，通常是 /certs/qradar-ca.pem；填了就自动开启校验',
    noListPerm:
      '连接成功，但这个 Token 访问不了：{apis}。到 Admin → Authorized Services 换一个安全配置更宽的令牌，否则对应页面会是空的。',

    setupOk: '已连接 · 正在加载数据',
    setupTitle: '连接到你的 QRadar',
    setupDesc: '这是使用前唯一必需的一步。事件、网络流和 Offense 都从你现有的 Console 里读，本产品不改任何 QRadar 配置。',
    setupLater: '稍后配置',
    setupSaving: '连接中',
    setupSave: '保存并连接',

    auditCardTitle: '审计 + 多通道转发',
    auditEnable: '启用审计',
    auditIndex: '审计保留天数',
    auditIndexDesc: '默认 180 天，到期自动清理',
    syslogDesc: '可选；RFC 5424',
    webhookDesc: '可选；POST JSON',
    keepCurrent: '已保存的值不回显：替换框留空保持不变，填新值替换，点「清除」删除',
    secretSet: '已设置（{n} 个字符）',
    secretReplacePh: '输入新值以替换；留空保持不变',
    secretClear: '清除',
    secretUndoClear: '撤销清除',
    secretWillClear: '保存后将删除此项',
    tlsVerify: 'TLS 校验',
    tlsVerifyDesc: '只影响 webhook sink',
    tlsDefault: '默认（校验）',
    tlsOn: '校验',
    tlsOff: '不校验',

    updateStaged: '镜像已下载并暂存',
    updateCardTitle: '在线更新',
    updateReady: '镜像已就绪（暂存版本 {version}）。请运维在宿主机执行 ./rst-update.sh 完成安装。',
    updateCurrentVersion: '当前版本',
    updateFound: '发现新版本 {version}',
    updateStagedPending: '已暂存 {version} · 待安装',
    updateLatest: '已是最新',
    updateUnchecked: '还没连上更新源（每天自动检查一次；离线环境用离线包升级）',
    updateUncheckedShort: '未检查',
    updateCheckOff: '更新检查已关闭（RST_UPDATE_CHECK=0），请用离线包升级',
    updateCheckOffShort: '检查已关闭',
    updateDownloadTitle: '下载并暂存',
    updateDownloading: '下载并暂存中',
    updateDownload: '下载并暂存',
    updateStagedShort: '已暂存',

    unsavedChanges: '有未保存的更改',
    discard: '撤销',
    saveAndApply: '保存并应用',
  },
  en: {
    title: 'Settings',
    secCluster: 'QRadar connection',
    secDataAccess: 'Data scope and masking',
    secVersion: 'Version and updates',
    cardEsTitle: 'QRadar Console connection',
    cardDataTitle: 'Data access',
    fieldWhitelist: 'Log source whitelist',
    fieldMasking: 'Field masking',
    maskCloud: 'Cloud',
    maskPrivate: 'Private',
    maskAirgapped: 'Air-gapped',
    mustTestFirst: 'Test the connection first — it has to pass before this can be saved',
    mustFillConnection: 'Console URL and SEC token cannot be empty — saving them blank would disconnect QRadar',
    maskingBlocked: 'This license does not allow "{mode}". Available: {available}',

    fieldClusterUrl: 'Console URL',
    errConnect: 'Connection failed',
    connOk: 'Connected',
    connFail: 'Unreachable',
    connTesting: 'Testing',
    connUnverified: 'Not verified',
    connNotConfigured: 'Not configured',
    noUrlYet: 'No URL yet',
    testing: 'Testing',
    testConnection: 'Test connection',
    fieldToken: 'SEC token',
    tokenDesc: 'An authorized-service token from Admin → Authorized Services; its security profile bounds which log sources and offenses this product can see',
    fieldApiVersion: 'REST API version',
    apiVersionDesc: 'Blank means 20.0 (QRadar 7.5). Use 16.0 for 7.4',
    fieldVerifyCerts: 'Verify the server certificate',
    verifyCertsDesc: 'Keep this on: without it the SEC token travels over unverified TLS. For a self-signed Console, give the path of the CA that issued it below',
    fieldCaPath: 'CA certificate path',
    caPathDesc: 'Path inside the container, usually /certs/qradar-ca.pem; setting it turns verification on',
    noListPerm:
      'Connected, but this token cannot reach: {apis}. Issue a token with a wider security profile under Admin → Authorized Services, or those pages will stay empty.',

    setupOk: 'Connected · loading data',
    setupTitle: 'Connect to your QRadar',
    setupDesc: 'The one required step. Events, flows and offenses are read from the Console you already run; nothing in QRadar is changed.',
    setupLater: 'Later',
    setupSaving: 'Connecting',
    setupSave: 'Save and connect',

    auditCardTitle: 'Audit and forwarding',
    auditEnable: 'Enable auditing',
    auditIndex: 'Audit retention (days)',
    auditIndexDesc: 'Default 180 days; older events are purged',
    syslogDesc: 'Optional; RFC 5424',
    webhookDesc: 'Optional; POSTs JSON',
    keepCurrent: 'Saved values are not shown: leave the replace box empty to keep it, type a new value to replace it, or Clear to delete it',
    secretSet: 'Set ({n} characters)',
    secretReplacePh: 'Type a new value to replace; leave empty to keep',
    secretClear: 'Clear',
    secretUndoClear: 'Undo clear',
    secretWillClear: 'Will be deleted on save',
    tlsVerify: 'TLS verification',
    tlsVerifyDesc: 'Applies to the webhook sink only',
    tlsDefault: 'Default (verify)',
    tlsOn: 'Verify',
    tlsOff: "Don't verify",

    updateStaged: 'Image downloaded and staged',
    updateCardTitle: 'Online update',
    updateReady:
      'The image is ready (staged version {version}). Ops runs ./rst-update.sh on the host to install it.',
    updateCurrentVersion: 'Current version',
    updateFound: 'Version {version} available',
    updateStagedPending: '{version} staged · not installed',
    updateLatest: 'Up to date',
    updateUnchecked: 'Not connected to the update source yet (checked daily; offline hosts upgrade with the bundle)',
    updateUncheckedShort: 'Not checked',
    updateCheckOff: 'Update checks are off (RST_UPDATE_CHECK=0); upgrade with the delivery bundle',
    updateCheckOffShort: 'Checks off',
    updateDownloadTitle: 'Download and stage',
    updateDownloading: 'Downloading',
    updateDownload: 'Download and stage',
    updateStagedShort: 'Staged',

    unsavedChanges: 'Unsaved changes',
    discard: 'Discard',
    saveAndApply: 'Save and apply',
  },
} satisfies Bundle<SettingsKey>
