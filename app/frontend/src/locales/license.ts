// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 产品激活页。样板见 `shell.ts` 开头。 */
export type LicenseKey =
  | 'title'
  | 'stUnactivated'
  | 'stValid'
  | 'stExpiring'
  | 'stGrace'
  | 'stExpired'
  | 'stRevoked'
  | 'stInvalid'
  | 'stHeartbeatLost'
  | 'stUnknown'
  | 'errStatus'
  | 'errNeedAdmin'
  | 'errPasteKey'
  | 'errFileTooLarge'
  | 'errNoToken'
  | 'errReadFile'
  | 'secMode'
  | 'modeOnline'
  | 'modeOffline'
  | 'secSwap'
  | 'deactivateHint'
  | 'confirmDeactivate'
  | 'deactivate'
  | 'secStatus'
  | 'secReactivate'
  | 'secActivate'
  | 'currentNoEe'
  | 'secBinding'
  | 'noticeHeartbeatTitle'
  | 'noticeHeartbeatDesc'
  | 'noticeExpiredTitle'
  | 'noticeExpiredDesc'
  | 'noticeRevokedTitle'
  | 'noticeRevokedDesc'
  | 'noticeInvalidTitle'
  | 'noticeInvalidDesc'
  | 'fieldLicenseId'
  | 'fieldType'
  | 'fieldEmail'
  | 'fieldExpiry'
  | 'fieldLastHeartbeat'
  | 'fieldFeatures'
  | 'secOverview'
  | 'secDetail'
  | 'detailTitle'
  | 'kpiNoType'
  | 'kpiExpiry'
  | 'kpiNoExpiry'
  | 'expiredDays'
  | 'daysLeft'
  | 'renewSoon'
  | 'kpiFeatures'
  | 'featuresWildcardLabel'
  | 'featuresPerIdLabel'
  | 'featuresAll'
  | 'featureAllBadge'
  | 'featureWildcardTitle'
  | 'secUsage'
  | 'factDaysLeft'
  | 'edition_community'
  | 'edition_trial'
  | 'edition_enterprise'
  | 'secEditions'
  | 'cmpTitle'
  | 'cmpSiteLink'
  | 'trialTitle'
  | 'trialBadge'
  | 'trialDesc'
  | 'trialApply'
  | 'cmpFeature'
  | 'cmpCurrent'
  | 'cmpTrialing'
  | 'cmpIncluded'
  | 'cmpNotIncluded'
  | 'cmpBase'
  | 'cmpUsers'
  | 'cmpNodes'
  | 'cmpNodesNoLicense'
  | 'cmpNodesEnterprise'
  | 'cmpModelCalls'
  | 'cmpUnlimited'
  | 'metricHeartbeatDesc'
  | 'cardPasteTitle'
  | 'cardUploadTitle'
  | 'badgeOnline'
  | 'badgeOffline'
  | 'uploadFile'
  | 'keyPlaceholder'
  | 'termsAgree'
  | 'termsLink'
  | 'termsTitle'
  | 'termsClose'
  | 'activate'
  | 'activating'
  | 'fingerprintTitle'
  | 'fingerprintBadge'
  | 'copyFingerprint'
  | 'okCopiedFingerprint'
  | 'errCopyFingerprint'
  | 'fingerprintOnlineNote'

export const licenseCopy = {
  zh: {
    title: '产品激活',

    stUnactivated: '未激活',
    stValid: '有效',
    stExpiring: '即将到期',
    stGrace: '宽限期内',
    stExpired: '已过期',
    stRevoked: '已吊销',
    stInvalid: '无效',
    stHeartbeatLost: '心跳丢失',
    stUnknown: '状态未知',

    errStatus: '无法获取 license 状态：{detail}',
    errNeedAdmin: '需要管理员权限',
    errPasteKey: '请粘贴 license key',
    errFileTooLarge: '文件过大，请确认选择的是 license token 文件（.lic / .txt / .json）。',
    errNoToken: '未在文件中找到 license token，请检查文件，或直接粘贴密钥。',
    errReadFile: '读取文件失败，请重试或直接粘贴。',

    secMode: '激活方式',
    modeOnline: '在线激活',
    modeOffline: '离线激活',
    secSwap: '更换或续期',
    deactivateHint: '撤销后回到未激活状态，可以重新激活。',
    confirmDeactivate: '确认撤销',
    deactivate: '撤销当前 license',
    secStatus: '许可证状态',
    secReactivate: '重新激活',
    secActivate: '激活',
    currentNoEe: '当前：开源版。这份构建不含企业版功能；要使用企业版功能，请安装官方安装包，再在这里激活。',
    secBinding: '主机绑定',

    noticeHeartbeatTitle: '许可证心跳丢失',
    noticeHeartbeatDesc:
      '本机与许可服务器失联已超过离线宽限期，已回到开源版：开源版功能照常使用，企业版功能已锁定。请检查本机到许可服务器的网络，恢复联系后自动还原。',
    noticeExpiredTitle: '许可证已过期',
    noticeExpiredDesc: '当前许可证已超过有效期，已回到开源版：开源版功能照常使用，企业版功能已锁定。请联系销售续期后，粘贴新的 license key 重新激活。',
    noticeRevokedTitle: '许可证已被吊销',
    noticeRevokedDesc: '该许可证已被签发方吊销，已回到开源版：开源版功能照常使用，企业版功能已锁定。如需恢复，请联系销售获取新的 license key 后重新激活。',
    noticeInvalidTitle: '许可证无效',
    noticeInvalidDesc:
      '许可证校验未通过（签名、所属产品或主机绑定不匹配），已回到开源版：开源版功能照常使用，企业版功能已锁定。请确认粘贴的是与本机绑定的正确 license key 后重新激活。',

    fieldLicenseId: '许可证 ID',
    fieldType: '类型',
    fieldEmail: '邮箱',
    fieldExpiry: '到期',
    fieldLastHeartbeat: '最后一次心跳',
    fieldFeatures: '功能',

    secOverview: '许可证概览',
    secDetail: '许可证详情',
    detailTitle: '许可证详情',
    kpiNoType: '未标注类型',
    kpiExpiry: '到期',
    kpiNoExpiry: '没有到期日',
    expiredDays: '已过期 {n} 天',
    daysLeft: '还剩 {n} 天',
    renewSoon: '该续期了',
    kpiFeatures: '已解锁功能',
    featuresWildcardLabel: '通配符 *（企业版）',
    featuresPerIdLabel: '按 feature id 逐项授权',
    featuresAll: '全部',
    featureAllBadge: '全部功能',
    featureWildcardTitle: '通配符：解锁全部功能（企业版）',
    secUsage: '用量',
    factDaysLeft: '剩余',
    edition_community: '开源版',
    edition_trial: '试用版',
    edition_enterprise: '企业版',
    secEditions: '版本对比',
    cmpTitle: '版本对比',
    cmpSiteLink: '了解企业版',
    trialTitle: '申请 14 天试用',
    trialBadge: '免费',
    trialDesc: '申请后把控制台里的许可密钥粘贴到下方「在线激活」。',
    trialApply: '到官网申请试用',
    cmpFeature: '功能',
    cmpCurrent: '当前',
    cmpTrialing: '试用中',
    cmpIncluded: '包含',
    cmpNotIncluded: '不包含',
    cmpBase: '智能查询、Offenses 告警、安全态势、处置手册、基线巡检等基础功能',
    cmpUsers: '用户数',
    cmpNodes: '授权节点数',
    cmpNodesNoLicense: '无需授权',
    cmpNodesEnterprise: '1 个，可另购',
    cmpModelCalls: '模型调用次数',
    cmpUnlimited: '不限',
    metricHeartbeatDesc: '与许可服务器最近一次成功校验',

    cardPasteTitle: '粘贴 license key',
    cardUploadTitle: '上传离线 license',
    badgeOnline: '在线 · 联网激活',
    badgeOffline: '离线 · 主机绑定',
    uploadFile: '上传 license 文件',
    keyPlaceholder: 'ey…（粘贴销售提供的 license key）',
    termsAgree: '我已阅读并同意',
    termsLink: '企业版商业许可协议 v{version}（英文）',
    termsTitle: '企业版商业许可协议',
    termsClose: '关闭',
    activate: '激活',
    activating: '激活中…',

    fingerprintTitle: '主机指纹',
    fingerprintBadge: '本机标识 · 仅供参考',
    copyFingerprint: '复制主机指纹',
    okCopiedFingerprint: '已复制主机指纹',
    errCopyFingerprint: '复制失败，请手动选中复制',
    fingerprintOnlineNote:
      '在线激活时会自动绑定本机，无需把任何标识符发给销售。此指纹仅供排查参考。',
  },
  en: {
    title: 'License',

    stUnactivated: 'Not activated',
    stValid: 'Valid',
    stExpiring: 'Expiring soon',
    stGrace: 'In grace period',
    stExpired: 'Expired',
    stRevoked: 'Revoked',
    stInvalid: 'Invalid',
    stHeartbeatLost: 'Heartbeat lost',
    stUnknown: 'Unknown',

    errStatus: 'Could not read the license status: {detail}',
    errNeedAdmin: 'Administrator permission required',
    errPasteKey: 'Paste a license key',
    errFileTooLarge: 'That file is too large — pick the license token file (.lic / .txt / .json).',
    errNoToken: 'No license token found in that file. Check the file, or paste the key directly.',
    errReadFile: 'Could not read the file. Try again, or paste the key directly.',

    secMode: 'Activation method',
    modeOnline: 'Online',
    modeOffline: 'Offline',
    secSwap: 'Replace or renew',
    deactivateHint: 'Deactivating returns to the unactivated state; you can activate again.',
    confirmDeactivate: 'Confirm',
    deactivate: 'Deactivate this license',
    secStatus: 'License status',
    secReactivate: 'Activate again',
    secActivate: 'Activate',
    currentNoEe: 'Current: open source edition. This build does not include the Enterprise features. To use them, install the official package and activate it here.',
    secBinding: 'Host binding',

    noticeHeartbeatTitle: 'License heartbeat lost',
    noticeHeartbeatDesc:
      'This host has been out of contact with the license server for longer than the offline grace period, so this installation is back on the open source edition: its features keep working, Enterprise features are locked. Check the network path to the license server; everything returns once contact resumes.',
    noticeExpiredTitle: 'License expired',
    noticeExpiredDesc:
      'This license is past its term, so this installation is back on the open source edition: its features keep working, Enterprise features are locked. Renew it with sales, then paste the new license key to activate again.',
    noticeRevokedTitle: 'License revoked',
    noticeRevokedDesc:
      'The issuer revoked this license, so this installation is back on the open source edition: its features keep working, Enterprise features are locked. To restore them, get a new license key from sales and activate again.',
    noticeInvalidTitle: 'License invalid',
    noticeInvalidDesc:
      'The license did not validate — its signature, product or host binding does not match — so this installation is back on the open source edition: its features keep working, Enterprise features are locked. Make sure the key you pasted is the one bound to this host, then activate again.',

    fieldLicenseId: 'License ID',
    fieldType: 'Type',
    fieldEmail: 'Email',
    fieldExpiry: 'Expires',
    fieldLastHeartbeat: 'Last heartbeat',
    fieldFeatures: 'Features',

    secOverview: 'License overview',
    secDetail: 'License details',
    detailTitle: 'License details',
    kpiNoType: 'No type recorded',
    kpiExpiry: 'Expires',
    kpiNoExpiry: 'No expiry date',
    expiredDays: 'Expired {n} days ago',
    daysLeft: '{n} days left',
    renewSoon: 'Time to renew',
    kpiFeatures: 'Features unlocked',
    featuresWildcardLabel: 'Wildcard * (enterprise)',
    featuresPerIdLabel: 'Licensed per feature id',
    featuresAll: 'All',
    featureAllBadge: 'All features',
    featureWildcardTitle: 'Wildcard: unlocks every feature (enterprise)',
    secUsage: 'Usage',
    factDaysLeft: 'Remaining',
    edition_community: 'Open source',
    edition_trial: 'Trial',
    edition_enterprise: 'Enterprise',
    secEditions: 'Editions',
    cmpTitle: 'Compare editions',
    cmpSiteLink: 'About Enterprise',
    trialTitle: 'Request a 14-day trial',
    trialBadge: 'Free',
    trialDesc: 'After applying, paste the license key from the console into the Online tab below.',
    trialApply: 'Apply for a trial on reallysec.com',
    cmpFeature: 'Feature',
    cmpCurrent: 'Current',
    cmpTrialing: 'On trial',
    cmpIncluded: 'Included',
    cmpNotIncluded: 'Not included',
    cmpBase: 'Ask AI, offenses, security posture, runbooks, baseline checks and every other core feature',
    cmpUsers: 'Users',
    cmpNodes: 'Licensed nodes',
    cmpNodesNoLicense: 'no license needed',
    cmpNodesEnterprise: '1, buy more',
    cmpModelCalls: 'Model calls',
    cmpUnlimited: 'unlimited',
    metricHeartbeatDesc: 'Last successful check with the license server',

    cardPasteTitle: 'Paste a license key',
    cardUploadTitle: 'Upload an offline license',
    badgeOnline: 'Online · activated over the network',
    badgeOffline: 'Offline · bound to this host',
    uploadFile: 'Upload a license file',
    keyPlaceholder: 'ey… (paste the license key sales gave you)',
    termsAgree: 'I have read and agree to the',
    termsLink: 'Commercial License Agreement v{version}',
    termsTitle: 'Commercial License Agreement',
    termsClose: 'Close',
    activate: 'Activate',
    activating: 'Activating…',

    fingerprintTitle: 'Host fingerprint',
    fingerprintBadge: 'Host identifier · for reference',
    copyFingerprint: 'Copy the host fingerprint',
    okCopiedFingerprint: 'Host fingerprint copied',
    errCopyFingerprint: 'Could not copy — select it and copy by hand',
    fingerprintOnlineNote:
      'Online activation binds this host automatically; you never have to send anyone an identifier. This fingerprint is only here for troubleshooting.',
  },
} satisfies Bundle<LicenseKey>
