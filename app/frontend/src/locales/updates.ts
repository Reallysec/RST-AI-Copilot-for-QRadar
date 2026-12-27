// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * 更新说明、更新记录、更新后提示（更新说明统一标准）。小节名和措辞各产品一致，
 * 改之前对照标准第 1–4 节。
 */
export type UpdatesKey =
  | 'notesTitle'
  | 'notesMissing'
  | 'beforeUpgrade'
  | 'fromTo'
  | 'confirmTitle'
  | 'confirmBody'
  | 'confirmGo'
  | 'cancel'
  | 'historyTitle'
  | 'historyEmpty'
  | 'viewAll'
  | 'resultSuccess'
  | 'resultFailed'
  | 'resultRolledBack'
  | 'resultInProgress'
  | 'resultIncomplete'
  | 'operator'
  | 'method'
  | 'methodOnline'
  | 'methodOffline'
  | 'methodInstaller'
  | 'methodCli'
  | 'reason'
  | 'stillOn'
  | 'noAutoRollback'
  | 'unknownVersion'
  | 'noticeTitle'
  | 'noticeAck'

export const updatesCopy = {
  zh: {
    notesTitle: '更新内容',
    notesMissing: '没有取到更新说明',
    beforeUpgrade: '升级前请注意',
    fromTo: '{from} → {to}',
    confirmTitle: '从 {from} 更新到 {to}',
    confirmBody: '下载并暂存后，还要由运维在宿主机执行 ./rst-update.sh 才会安装。',
    confirmGo: '下载并暂存',
    cancel: '取消',
    historyTitle: '更新记录',
    historyEmpty: '还没有更新记录，下面是当前及之前版本的说明。',
    viewAll: '查看全部版本',
    resultSuccess: '成功',
    resultFailed: '失败',
    resultRolledBack: '已回滚',
    resultInProgress: '进行中',
    resultIncomplete: '失败（未完成）',
    operator: '操作人',
    method: '方式',
    methodOnline: '在线',
    methodOffline: '离线包',
    methodInstaller: '安装包',
    methodCli: '命令行',
    reason: '原因',
    stillOn: '这次更新后仍是 {version}',
    noAutoRollback: '安装包升级不会自动回滚',
    unknownVersion: '旧版本',
    noticeTitle: '已从 {from} 更新到 {to}',
    noticeAck: '知道了',
  },
  en: {
    notesTitle: "What's new",
    notesMissing: 'Release notes could not be loaded',
    beforeUpgrade: 'Before you upgrade',
    fromTo: '{from} → {to}',
    confirmTitle: 'Update from {from} to {to}',
    confirmBody: 'After the download, ops runs ./rst-update.sh on the host to install it.',
    confirmGo: 'Download and stage',
    cancel: 'Cancel',
    historyTitle: 'Update history',
    historyEmpty: 'No updates recorded yet. These are the notes of this version and the ones before it.',
    viewAll: 'View all versions',
    resultSuccess: 'Succeeded',
    resultFailed: 'Failed',
    resultRolledBack: 'Rolled back',
    resultInProgress: 'In progress',
    resultIncomplete: 'Failed (did not finish)',
    operator: 'Operator',
    method: 'Method',
    methodOnline: 'Online',
    methodOffline: 'Offline bundle',
    methodInstaller: 'Installer',
    methodCli: 'Command line',
    reason: 'Reason',
    stillOn: 'Stayed on {version} after this update',
    noAutoRollback: 'An installer upgrade does not roll back on its own',
    unknownVersion: 'an earlier version',
    noticeTitle: 'Updated from {from} to {to}',
    noticeAck: 'Got it',
  },
} satisfies Bundle<UpdatesKey>
