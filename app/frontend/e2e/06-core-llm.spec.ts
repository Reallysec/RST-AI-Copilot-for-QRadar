// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { test, expect } from '@playwright/test'
import { trackErrors, isMobile } from './_shared'

/*
 * ⑥ 核心链路 —— 首页自然语言提问 → 调用 LLM → 返回 AQL → 在 Ariel 上执行。
 * 这是唯一一个真实消耗 LLM token 的测试，只在 desktop project 跑一次。
 * 若被 license / quota 拦截，会在 25s 内观察不到 /api/generate 请求 —— 测试失败
 * 即说明核心链路当前不可用（属于有效诊断结论）。
 */
test.describe('⑥ 核心链路 NL→AQL', () => {
  test.beforeEach(({}, info) => {
    test.skip(isMobile(info), '核心链路只跑一次')
  })

  test('提问 → LLM 生成 → 自动执行出结果', async ({ page }) => {
    test.setTimeout(140_000)
    const errs = trackErrors(page)
    await page.goto('/v2/', { waitUntil: 'domcontentloaded' })

    // 没有「选索引」这一步：Ariel 只有 events / flows 两张表，默认 events。
    const input = page.locator('textarea[placeholder*="用一句话问"]')
    await expect(input).toBeVisible()
    await input.fill('最近 24 小时认证失败次数最多的 10 个源 IP')

    // 监听 generate 请求 —— 25s 内必须发出
    const respPromise = page.waitForResponse(
      (r) => /\/api\/generate(\/stream)?/.test(r.url()),
      { timeout: 25_000 },
    )
    await page.getByRole('button', { name: /发送/ }).click()

    const resp = await respPromise
    expect(
      resp.status(),
      `generate 接口返回 ${resp.status()}`,
    ).toBeLessThan(500)

    // 生成结束（流式 + 只读校验通过）后，查询会自动执行 —— 折叠的
    // 「查看生成的 AQL」入口只在拿到可执行 AQL 后才渲染，所以它的出现
    // 就是核心链路跑通的证据（LLM 实际耗时 ~10-60s）。
    await expect(page.getByText('查看生成的 AQL').first()).toBeVisible({
      timeout: 100_000,
    })
    // 自动执行 —— 命中数 / 统计行数（或 0 命中提示）随后出现，无需再点一次。
    // 这条问题是 GROUP BY，头部计数用的是「N 行统计结果」而不是「命中 N 条」。
    await expect(
      page.getByText(/命中 [\d,]+ 条|[\d,]+ 行|没有匹配的记录/).first(),
    ).toBeVisible({ timeout: 60_000 })
    expect(
      errs.pageErrors,
      `未捕获异常：${errs.pageErrors.join(' | ')}`,
    ).toHaveLength(0)
  })
})
