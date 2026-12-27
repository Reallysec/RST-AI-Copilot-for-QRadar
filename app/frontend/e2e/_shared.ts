// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Page, TestInfo } from '@playwright/test'

/* 常跑的 10 个路由 —— 与 src/routes 一致；其余（态势 / Offenses / 平台健康…）见 08/09 的 EXTRA */
export interface RouteDef {
  path: string
  name: string
  label: string
}

export const ROUTES: RouteDef[] = [
  { path: '/v2/', name: 'query', label: '查询 / NL→AQL' },
  { path: '/v2/triage', name: 'triage', label: '批量分诊' },
  { path: '/v2/detection-rules', name: 'detection-rule', label: '规则副驾' },
  { path: '/v2/reports', name: 'reports', label: '报告' },
  { path: '/v2/audit', name: 'audit', label: '审计' },
  { path: '/v2/settings', name: 'settings', label: '网关设置' },
  { path: '/v2/users', name: 'users', label: '用户' },
  { path: '/v2/license', name: 'activate', label: 'License 激活' },
  { path: '/v2/profile', name: 'profile', label: '个人资料' },
  { path: '/v2/preferences', name: 'preferences', label: '偏好设置' },
]

/*
 * 不自动点击的按钮 —— 触发 LLM 计费、网络写入或破坏性操作。
 * 交互测试只点安全按钮（标签/筛选/展开/刷新等）。
 */
export const UNSAFE_BTN =
  /生成|分诊|分析|investigate|执行|运行|删除|清空|重载|reload|激活|保存|导出|下载|提交|发送|应用|确认|新建|添加|同步|关闭|分配/i

export interface ErrorSink {
  pageErrors: string[]
  consoleErrors: string[]
}

/** 挂载未捕获异常 + console.error 收集器 —— 必须在 goto 之前调用。 */
export function trackErrors(page: Page): ErrorSink {
  const sink: ErrorSink = { pageErrors: [], consoleErrors: [] }
  page.on('pageerror', (e) => sink.pageErrors.push(e.message))
  page.on('console', (m) => {
    if (m.type() === 'error') sink.consoleErrors.push(m.text())
  })
  return sink
}

/** 企业版功能 —— 与后端 license_state.ENTERPRISE_FEATURES 一致。其余功能开源版都有。 */
const ENTERPRISE = [
  'agentic_investigation', 'incident_report', 'scheduled_reports',
  'sso_oidc', 'audit_forwarding', 'llm_failover', 'offline_issuance',
]

/**
 * 让前端以为这台网关的许可放行 `features`（企业版功能 id）：只替换 /api/license/status，
 * 企业版的锁和升级弹窗因此放行。后端仍按真实许可办事 —— 只放行用例自己 mock 了后端的那几项。
 * 其余企业版功能必须显式给 false：前端对缺失的键按「放行」处理。
 */
export async function mockLicensed(page: Page, features: string[]): Promise<void> {
  await page.route('**/api/license/status', (route) =>
    route.fulfill({
      json: { status: 'valid', edition: features.length ? 'enterprise' : 'community',
              entitled: Object.fromEntries(ENTERPRISE.map((f) => [f, features.includes(f)])) },
    }),
  )
}

/** 这台网关的真实许可是否放行某个企业版功能（读 /api/license/status 的 entitled）。 */
export async function isEntitled(page: Page, feature: string): Promise<boolean> {
  const res = await page.request.get('/api/license/status')
  const body = res.ok() ? await res.json() : {}
  return body?.entitled?.[feature] === true
}

export function isMobile(info: TestInfo): boolean {
  return info.project.name === 'mobile'
}

/** 一个按钮的可访问名称（aria-label → title → 文本）。带短超时，元素失效即返回空。 */
export async function accName(
  el: import('@playwright/test').Locator,
): Promise<string> {
  try {
    return (
      (await el.getAttribute('aria-label', { timeout: 2000 })) ??
      (await el.getAttribute('title', { timeout: 2000 })) ??
      (await el.textContent({ timeout: 2000 })) ??
      ''
    ).trim()
  } catch {
    return ''
  }
}
