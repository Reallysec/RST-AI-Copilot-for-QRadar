// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 验证三个 UI 行为(确定性 route mock,不依赖真实 LLM/QRadar):
 *   1. 排序列禁用 —— 长文本列(payload)表头不可排序,数字/时间戳列可排序
 *   2. 聚合结果 —— GROUP BY 结果(aggregate:true)渲染为平表,且没有行内「解释 / 调查」动作
 *   3. 调查降级提示 —— investigate 返回 degraded 时对话框显示降级横幅
 * 截图落在 e2e/shots/。
 */
import { test, expect, type Page } from '@playwright/test'

const SHOTS = 'e2e/shots'

function sse(frames: object[]): string {
  return frames.map((f) => `data: ${JSON.stringify(f)}\n\n`).join('')
}

// Make 生成 return an AQL. The query now executes automatically, so the execute
// response is mocked separately per scenario and the AQL text here is irrelevant.
async function mockGenerate(page: Page, aql: string) {
  await page.route('**/api/generate/stream', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      body: sse([
        { type: 'meta', conversation_id: null, prompt_version: 'test', source: 'events' },
        { type: 'done', aql, explanation: 'ok', confidence: 'high', duration_ms: 3, output_chars: 5 },
      ]),
    })
  })
}

/** /api/execute 的平表响应(见 lib/api.ts ExecuteResponse)。 */
function executeBody(rows: Array<Record<string, unknown>>, aggregate = false) {
  return {
    aql: 'SELECT * FROM events LAST 1 HOURS',
    source: 'events',
    columns: rows.length ? Object.keys(rows[0]) : [],
    rows,
    total: rows.length,
    truncated: false,
    took_ms: 3,
    search_id: 'e2e-search',
    aggregate,
  }
}

async function generateThenExecute(page: Page) {
  await page.goto('/v2/', { waitUntil: 'domcontentloaded' })
  await page.getByPlaceholder(/用一句话问/).fill('测试查询')
  await page.getByRole('button', { name: /发送/ }).click()
  // Generation now runs straight into execution — wait for the answer, not for
  // a second button to press.
  await expect(page.getByText('查看生成的 AQL').first()).toBeVisible({ timeout: 15_000 })
}

test.describe('修复回归验证', () => {
  test('1+排序列禁用: 长文本列不可排序,数字/时间戳列可排序', async ({ page }) => {
    await mockGenerate(page, 'SELECT starttime, magnitude, payload FROM events LAST 1 HOURS')
    await page.route('**/api/execute', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(
          executeBody([
            {
              starttime: 1789636316180,
              magnitude: 7,
              payload:
                '<13>Sep 18 10:00:00 dc01 Microsoft-Windows-Security-Auditing: An account failed to log on. Subject: NULL SID Logon Type: 3',
            },
            {
              starttime: 1789636376180,
              magnitude: 3,
              payload:
                '<13>Sep 18 10:01:00 file01 Microsoft-Windows-Security-Auditing: An account was successfully logged on. Logon Type: 3',
            },
          ]),
        ),
      })
    })

    await generateThenExecute(page)

    const payloadTh = page.locator('th', { hasText: 'payload' }).first()
    const magTh = page.locator('th', { hasText: 'magnitude' }).first()
    const tsTh = page.locator('th', { hasText: 'starttime' }).first()
    await expect(payloadTh).toBeVisible({ timeout: 15_000 })

    // 可排序性由 th 的 aria-sort 表达：不可排序的列没有这个属性，可排序但未排的列
    // 是 "none"。鼠标提示仍在表头文字上（title）。
    // 长文本列:不可排序
    await expect(payloadTh).not.toHaveAttribute('aria-sort')
    await expect(payloadTh.locator('[title]').first()).toHaveAttribute('title', '该字段不支持排序')
    // 数字列 + 时间戳列:可排序
    await expect(magTh).toHaveAttribute('aria-sort', 'none')
    await expect(tsTh).toHaveAttribute('aria-sort', 'none')
    await expect(magTh.locator('[title]').first()).toHaveAttribute('title', '点击排序')

    await page.screenshot({ path: `${SHOTS}/verify-1-sort-disable.png`, fullPage: true })
  })

  test('2+聚合结果: GROUP BY 平表渲染,没有行内动作', async ({ page }) => {
    await mockGenerate(page, "SELECT CATEGORYNAME(category) AS cat, COUNT(*) AS n FROM events GROUP BY cat LAST 1 HOURS")
    await page.route('**/api/execute', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(
          executeBody(
            [
              { cat: 'User Login Failure', n: 42 },
              { cat: 'User Login Success', n: 17 },
            ],
            true,
          ),
        ),
      })
    })

    await generateThenExecute(page)

    // 统计结果是平表：列就是 AQL 的别名，没有 ES 那种 key / doc_count 的桶。
    await expect(page.locator('th', { hasText: 'cat' }).first()).toBeVisible({ timeout: 15_000 })
    await expect(page.locator('td', { hasText: 'User Login Failure' }).first()).toBeVisible()
    await expect(page.locator('td', { hasText: '42' }).first()).toBeVisible()
    // 一行统计不是一条事件：行内「解释 / 作为 Offense 调查」不该出现。
    await expect(page.getByTitle('把这条作为 Offense 调查')).toHaveCount(0)

    await page.screenshot({ path: `${SHOTS}/verify-2-agg-table.png`, fullPage: true })
  })

  test('3+调查降级提示: investigate degraded 显示降级横幅', async ({ page }) => {
    // 单轮调查开源版就有；调查流本身被 mock。
    await mockGenerate(page, 'SELECT starttime, sourceip, username FROM events LAST 1 HOURS')
    await page.route('**/api/execute', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(
          executeBody([{ starttime: 1789636316180, sourceip: '10.0.0.1', username: 'alice' }]),
        ),
      })
    })
    // investigate 返回降级结果(结构合法 + degraded:true)。前端调的是
    // streamInvestigate() → POST /api/investigate-alert/stream(SSE 帧),
    // 不是普通 JSON 端点 —— 见 src/lib/streamingClient.ts:197,271。
    await page.route('**/api/investigate-alert/stream', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: sse([
          {
            type: 'result',
            result: {
              summary: '模型本次输出无法解析,未能生成调查结论。请稍候重试,或换一条告警再试。',
              alert_type: '调查',
              severity: 'info',
              is_likely_false_positive: false,
              false_positive_reason: '',
              timeline: [],
              attack_chain: [],
              mitre_techniques: [],
              affected_assets: [],
              recommended_actions: [],
              confidence: 'low',
              context_count: 0,
              degraded: true,
            },
          },
        ]),
      })
    })

    await generateThenExecute(page)

    // 点行内"调查"按钮(title="把这条作为 Offense 调查")
    await page.getByTitle('把这条作为 Offense 调查').first().click()

    // 降级横幅
    await expect(page.getByText('AI 结果降级')).toBeVisible({ timeout: 15_000 })
    await page.screenshot({ path: `${SHOTS}/verify-3-degraded.png`, fullPage: true })
  })
})
