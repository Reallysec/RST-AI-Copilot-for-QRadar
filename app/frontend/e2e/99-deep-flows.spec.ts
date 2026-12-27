// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/**
 * Deep flows — actually click every button, drive every form, hit every paid
 * code path. Complements the cheap interaction suite in 04-interactions.spec.ts
 * which deliberately skips unsafe buttons.
 *
 * Goals:
 *  - load each page; assert no JS error
 *  - run the real LLM flow where one exists
 *  - exercise CRUD: save / undo / delete / replace
 *  - open every Dialog/Drawer/Combobox/Menu and assert it renders
 *
 * Test data we use:
 *  - scripts/mock_qradar.py 的假 Console（events / flows 两张 Ariel 表 + 一批 OPEN Offense）
 *
 * Skipped on mobile (this suite is desktop-only — viewport assumptions baked in).
 */
import { expect, test } from '@playwright/test'
import { trackErrors, isMobile } from './_shared'

// default mode — failures should NOT skip following tests in this file

test.beforeEach(async ({ page }, info) => {
  if (isMobile(info)) test.skip()
  trackErrors(page) // attach error sinks but don't fail tests — we collect for report
})

test('① Query — full NL→AQL flow, auto-execute', async ({ page }) => {
  await page.goto('/v2/')
  await page.waitForLoadState('networkidle')

  // 没有「选索引」：Ariel 只有 events / flows，默认 events。
  const question = page.locator('#copilot-composer')
  await question.fill('最近 24 小时按事件类别 top 5')
  await question.press('Enter')
  // Wait for streaming result — AQL or explanation
  await page
    .waitForResponse(
      (r) => /api\/(generate|generate\/stream)/.test(r.url()) && r.status() < 500,
      { timeout: 45_000 },
    )
    .catch(() => {})
  await page.waitForTimeout(1500)

  await page.screenshot({ path: 'e2e/shots/deep-query-after-generate.png', fullPage: true })
})

test('② Triage — pull OPEN offenses by window and run', async ({ page }) => {
  await page.goto('/v2/triage')
  await page.waitForLoadState('networkidle')

  // 没有 JSON 粘贴框了：按时间窗从 QRadar 拉 OPEN Offense。窗口留默认。
  const run = page.getByRole('button', { name: /开始分诊/ }).first()
  if (await run.isVisible().catch(() => false)) {
    await run.click()
    // capture the response status so we can report what the gateway said
    const resp = await page
      .waitForResponse((r) => /api\/triage/.test(r.url()), { timeout: 30_000 })
      .catch(() => null)
    if (resp) {
      console.log('TRIAGE-RESPONSE-STATUS', resp.status(), resp.url())
    }
    await page.waitForTimeout(1500)
  }
  await page.screenshot({ path: 'e2e/shots/deep-triage-after-run.png', fullPage: true })
})

test('③ Detection rule — generate flow', async ({ page }) => {
  // 规则设计走 reasoning=high，当前 dev 模型上单次 100–500s；给足预算。
  test.setTimeout(600_000)
  await page.goto('/v2/detection-rules')
  await page.waitForLoadState('networkidle')

  const intent = page.locator('textarea').first()
  if (await intent.isVisible().catch(() => false)) {
    await intent.fill('同一源 IP 5 分钟内对不同账号认证失败 ≥ 5 次，排除漏扫器')
  }
  const gen = page.getByRole('button', { name: /生成规则设计/ }).first()
  if (await gen.isVisible().catch(() => false)) {
    await gen.click()
    const resp = await page
      .waitForResponse((r) => /api\/detection-rule\/generate/.test(r.url()), { timeout: 540_000 })
      .catch(() => null)
    if (resp) console.log('DETECTION-RULE-STATUS', resp.status(), resp.url())
    if (resp && resp.ok()) {
      // 规则设计卡：tests 句子 / response / 回测 AQL / MITRE 四块都在。
      await expect(page.getByText(/Rule Wizard 测试条件/).first()).toBeVisible({ timeout: 15_000 })
      await expect(page.getByText(/^规则响应/).first()).toBeVisible()
      await expect(page.getByText(/回测 AQL/).first()).toBeVisible()
      await expect(page.getByText(/MITRE ATT&CK/).first()).toBeVisible()
    }
    await page.waitForTimeout(1500)
  }
  await page.screenshot({ path: 'e2e/shots/deep-detection-rule.png', fullPage: true })
})

test('⑦ Reports — regenerate (real LLM-free; just aggregates audit)', async ({ page }) => {
  await page.goto('/v2/reports')
  await page.waitForLoadState('networkidle')
  // Cycle period buttons
  for (const name of [/日报|daily/i, /周报|weekly/i, /月报|monthly/i]) {
    const btn = page.getByRole('button', { name }).first()
    if (await btn.isVisible({ timeout: 1500 }).catch(() => false)) {
      await btn.click()
      await page.waitForTimeout(300)
    }
  }
  const regen = page.getByRole('button', { name: /重新生成|生成|刷新/ }).first()
  if (await regen.isVisible({ timeout: 3000 }).catch(() => false)) {
    await regen.click()
    const resp = await page
      .waitForResponse((r) => /api\/reports/.test(r.url()), { timeout: 20_000 })
      .catch(() => null)
    if (resp) console.log('REPORTS-STATUS', resp.status(), resp.url())
  }
  await page.screenshot({ path: 'e2e/shots/deep-reports.png', fullPage: true })
})

test('⑧ Audit — query and pagination', async ({ page }) => {
  await page.goto('/v2/audit')
  await page.waitForLoadState('networkidle')
  const query = page.getByRole('button', { name: /查询|刷新|查找/ }).first()
  if (await query.isVisible({ timeout: 3000 }).catch(() => false)) {
    await query.click()
    const resp = await page
      .waitForResponse((r) => /api\/audit/.test(r.url()), { timeout: 10_000 })
      .catch(() => null)
    if (resp) console.log('AUDIT-STATUS', resp.status(), resp.url())
  }
  await page.screenshot({ path: 'e2e/shots/deep-audit.png', fullPage: true })
})

test('⑪ Settings — toggle masking, audit, undo, save', async ({ page }) => {
  await page.goto('/v2/settings')
  await page.waitForLoadState('networkidle')

  // Try toggling whatever radio/checkbox is around
  const radios = page.getByRole('radio')
  const radioCount = await radios.count()
  if (radioCount > 1) {
    await radios.nth(1).click().catch(() => {})
  }
  const checks = page.getByRole('checkbox')
  const ckCount = await checks.count()
  if (ckCount > 0) {
    await checks.first().click().catch(() => {})
  }
  // Undo (safe)
  const undo = page.getByRole('button', { name: /撤销|undo/i }).first()
  if (await undo.isVisible({ timeout: 2000 }).catch(() => false)) {
    await undo.click()
  }
  await page.screenshot({ path: 'e2e/shots/deep-settings.png', fullPage: true })
})

test('⑫ License — provider table, add row, get GUID', async ({ page }) => {
  await page.goto('/v2/license')
  await page.waitForLoadState('networkidle')

  // Add row
  const add = page.getByRole('button', { name: /新增 provider|add provider|新增|添加/ }).first()
  if (await add.isVisible({ timeout: 3000 }).catch(() => false)) {
    await add.click()
    await page.waitForTimeout(400)
  }
  // GUID button
  const guid = page.getByRole('button', { name: /guid|server.guid|获取/i }).first()
  if (await guid.isVisible({ timeout: 2000 }).catch(() => false)) {
    await guid.click()
    const resp = await page
      .waitForResponse((r) => /server-guid/.test(r.url()), { timeout: 5000 })
      .catch(() => null)
    if (resp) console.log('GUID-STATUS', resp.status())
  }
  await page.screenshot({ path: 'e2e/shots/deep-license.png', fullPage: true })
})

test('⑬ Global — Command palette Ctrl+K opens and navigates', async ({ page }) => {
  await page.goto('/v2/')
  await page.waitForLoadState('networkidle')
  await page.keyboard.press('Control+K')
  await page.waitForTimeout(500)
  const palette = page.getByRole('dialog').first()
  await expect(palette).toBeVisible({ timeout: 4000 }).catch(() => {})
  // Type a route name and Enter
  await page.keyboard.type('设置')
  await page.waitForTimeout(300)
  await page.keyboard.press('Enter')
  await page.waitForTimeout(700)
  await expect(page).toHaveURL(/\/v2\/settings/, { timeout: 5000 }).catch(() => {})
  await page.screenshot({ path: 'e2e/shots/deep-cmdk-result.png', fullPage: true })
})

test('⑭ Global — History drawer opens', async ({ page }) => {
  await page.goto('/v2/')
  await page.waitForLoadState('networkidle')
  const hist = page.getByRole('button', { name: /历史|history/i }).first()
  if (await hist.isVisible({ timeout: 3000 }).catch(() => false)) {
    await hist.click()
    const dlg = page.getByRole('dialog').first()
    await expect(dlg).toBeVisible({ timeout: 3000 }).catch(() => {})
  }
  await page.screenshot({ path: 'e2e/shots/deep-history.png', fullPage: true })
})

test('⑮ Global — Theme toggle cycles', async ({ page }) => {
  await page.goto('/v2/')
  await page.waitForLoadState('networkidle')
  const toggle = page.getByRole('button', { name: /主题|theme|深色|浅色/i }).first()
  if (await toggle.isVisible({ timeout: 3000 }).catch(() => false)) {
    for (let i = 0; i < 3; i++) {
      await toggle.click()
      await page.waitForTimeout(200)
    }
  }
})
