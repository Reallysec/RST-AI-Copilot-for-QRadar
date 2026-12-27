// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * 企业版功能的升级弹窗，和版本对比里的功能名。
 *
 * 不标价 —— 价格随地区、渠道变，界面上写死一个数迟早和官网对不上。这里只说清
 * 「这是企业版的哪个功能、能做什么、怎么解锁」，价格去版本对比页 / 官网看。
 *
 * 功能名按 feature id 取（fName_<id>，版本对比也用）；一句话说明（fDesc_<id>）
 * 只有企业版功能有，弹窗用。
 */

export type UpgradeKey =
  | 'needEnt'
  | 'noteImport'
  | 'noteImportDesc'
  | 'noteTrial'
  | 'noteTrialDesc'
  | 'cancel'
  | 'importLicense'
  | 'compare'
  | 'fName_alert_triage'
  | 'fName_alert_investigation'
  | 'fName_detection_rule_copilot'
  | 'fName_platform_ops_copilot'
  | 'fName_reports'
  | 'fName_agentic_investigation'
  | 'fDesc_agentic_investigation'
  | 'fName_incident_report'
  | 'fDesc_incident_report'
  | 'fName_scheduled_reports'
  | 'fDesc_scheduled_reports'
  | 'fName_sso_oidc'
  | 'fDesc_sso_oidc'
  | 'fName_audit_forwarding'
  | 'fDesc_audit_forwarding'
  | 'fName_llm_failover'
  | 'fDesc_llm_failover'
  | 'fName_offline_issuance'
  | 'fDesc_offline_issuance'

export const upgradeCopy: Bundle<UpgradeKey> = {
  zh: {
    needEnt: '{feature}需要企业版',
    noteImport: '导入许可即解锁',
    noteImportDesc: '在当前安装上原地生效，不用重装，数据保留。',
    noteTrial: '到官网申请试用',
    noteTrialDesc: '14 天企业版全功能，一台主机。',
    cancel: '取消',
    importLicense: '导入许可',
    compare: '查看版本对比',
    fName_alert_triage: 'Offense 批量研判',
    fName_alert_investigation: 'Offense 基础调查（单轮）',
    fName_detection_rule_copilot: '规则副驾',
    fName_platform_ops_copilot: '平台运维副驾',
    fName_reports: '手动生成报表',
    fName_agentic_investigation: '自主调查',
    fDesc_agentic_investigation: '模型自己决定查什么，多轮跑 AQL 取证，直到给出时间线、ATT&CK 映射和处置建议。',
    fName_incident_report: '事件报告',
    fDesc_incident_report: '把调查结论和证据整理成一份可交付的事件报告，可下载或推送。',
    fName_scheduled_reports: '定时报表',
    fDesc_scheduled_reports: '按日、周、月自动生成报表，归档并推送到外部通道。',
    fName_sso_oidc: '单点登录',
    fDesc_sso_oidc: '接入企业 OIDC 身份源，账号与角色跟随目录统一管理。',
    fName_audit_forwarding: '审计转发',
    fDesc_audit_forwarding: '把登录、查询、模型调用等审计事件实时转发到外部 SIEM（syslog / webhook）。',
    fName_llm_failover: '多模型故障切换',
    fDesc_llm_failover: '主模型服务出错或超时时自动切到备用模型，按顺序逐个尝试。',
    fName_offline_issuance: '离线激活',
    fDesc_offline_issuance: '完全不出网的环境里用离线许可文件激活。',
  },
  en: {
    needEnt: '{feature} requires Enterprise',
    noteImport: 'Unlock by importing a license',
    noteImportDesc: 'Takes effect on this install. No reinstall; your data stays.',
    noteTrial: 'Apply for a trial on reallysec.com',
    noteTrialDesc: '14 days of every Enterprise feature on one host.',
    cancel: 'Cancel',
    importLicense: 'Import license',
    compare: 'Compare editions',
    fName_alert_triage: 'Offense batch triage',
    fName_alert_investigation: 'Basic offense investigation (one round)',
    fName_detection_rule_copilot: 'Rule copilot',
    fName_platform_ops_copilot: 'Platform-ops copilot',
    fName_reports: 'Reports on demand',
    fName_agentic_investigation: 'Autonomous investigation',
    fDesc_agentic_investigation: 'The model decides what to look up and runs AQL over several rounds until it has a timeline, ATT&CK mapping and next steps.',
    fName_incident_report: 'Incident report',
    fDesc_incident_report: 'Turn the findings and their evidence into an incident report you can download or send on.',
    fName_scheduled_reports: 'Scheduled reports',
    fDesc_scheduled_reports: 'Generate daily, weekly and monthly reports automatically, archive them and deliver them to an outbound channel.',
    fName_sso_oidc: 'Single sign-on',
    fDesc_sso_oidc: 'Sign in through your OIDC identity provider, with accounts and roles managed in the directory.',
    fName_audit_forwarding: 'Audit forwarding',
    fDesc_audit_forwarding: 'Stream login, query and model-call audit events to an external SIEM (syslog / webhook).',
    fName_llm_failover: 'Model failover',
    fDesc_llm_failover: 'When the primary model service errors or times out, fall back to the next one in order.',
    fName_offline_issuance: 'Offline activation',
    fDesc_offline_issuance: 'Activate with an offline license file on hosts with no internet access.',
  },
}
