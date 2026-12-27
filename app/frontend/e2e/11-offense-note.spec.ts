// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { test, expect } from '@playwright/test'
import { isMobile } from './_shared'

/*
 * 给 Offense 写备注之后，主体必须仍是 QRadar 的类型名（Source IP），刷新后备注还在。
 *
 * 这条会真的往 Console 写一条备注。默认基址 18765 多半是联调容器，所以只在
 * 显式 RST_E2E_WRITE=1，或基址是本机 :5173 / :8000 时跑。
 * 失败的那一次由浏览器拦截，不打到后端；成功的那一次走真实网关和 mock Console。
 *
 *   RST_E2E_BASE_URL=http://127.0.0.1:5173 RST_E2E_PASSWORD='…' \
 *     npx playwright test e2e/11-offense-note.spec.ts --project=desktop
 *
 * 5173 是 Vite（改过的界面）；8000 是网关托管的构建产物。两条都代理到同一套 API。
 */
const OFFENSE_IP = '10.1.23.162'
const FAILURE = 'QRadar 暂时不可达，请重试。'

test.describe('Offense 备注后主体仍是类型名', () => {
  test.beforeEach(({ }, info) => {
    test.skip(isMobile(info), '与桌面同一条写路径，手机项目不重复写 Console')
    const base = process.env.RST_E2E_BASE_URL || 'http://127.0.0.1:18765'
    const devGateway = /127\.0\.0\.1:(8000|5173)|localhost:(8000|5173)/.test(base)
    test.skip(!devGateway && process.env.RST_E2E_WRITE !== '1', '会向 Console 写一条备注')
  })

  test('打开 Offense，失败重试后只留下一条备注，主体仍是 Source IP', async ({ page }) => {
    const token = `audit-note-${Date.now()}`
    await page.goto('/v2/alerts', { waitUntil: 'domcontentloaded' })

    const row = page.getByRole('button', { name: new RegExp(OFFENSE_IP) })
    await expect(row).toBeVisible()
    await row.focus()
    await page.keyboard.press('Enter')

    const dialog = page.getByRole('dialog')
    await expect(dialog.getByText('主体 · Source IP')).toBeVisible()
    await expect(dialog.getByText('type 0')).toHaveCount(0)

    const note = dialog.getByRole('textbox', { name: 'QRadar 备注' })
    await note.fill(token)

    let failed = false
    await page.route('**/api/alerts/23/actions', async (route) => {
      if (!failed && route.request().method() === 'POST') {
        failed = true
        await route.fulfill({
          status: 503,
          contentType: 'application/json',
          body: JSON.stringify({ detail: FAILURE }),
        })
        return
      }
      await route.continue()
    })

    await dialog.getByRole('button', { name: '添加备注' }).click()
    await expect(dialog.getByText(FAILURE)).toBeVisible()
    await expect(note).toHaveValue(token)

    await dialog.getByRole('button', { name: '添加备注' }).click()
    await expect(dialog.getByText(FAILURE)).toHaveCount(0)
    await expect(dialog.getByText(token)).toHaveCount(1)
    await expect(dialog.getByText('主体 · Source IP')).toBeVisible()
    await expect(note).toHaveValue('')

    const detail = await (await page.request.get('/api/alerts/23')).json()
    expect(detail.subject_field).toBe('Source IP')
    expect(detail.subject_value).toBe(OFFENSE_IP)

    await page.reload({ waitUntil: 'domcontentloaded' })
    const reopened = page.getByRole('button', { name: new RegExp(OFFENSE_IP) })
    await expect(reopened).toBeVisible()
    await reopened.focus()
    await page.keyboard.press('Enter')
    const again = page.getByRole('dialog')
    await expect(again.getByText('主体 · Source IP')).toBeVisible()
    await expect(again.getByText('type 0')).toHaveCount(0)
    await expect(again.getByText(token)).toHaveCount(1)
  })
})
