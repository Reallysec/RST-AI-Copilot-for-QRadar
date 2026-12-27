// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test } from '@playwright/test'

/**
 * <html lang> follows the UI language. index.html ships zh-CN, so a first visit
 * from an English browser must not stay marked Chinese (a screen reader would
 * read the English UI with a Chinese voice). No saved session or language
 * preference: the language comes from the browser, as on a first visit.
 */

test.use({ storageState: { cookies: [], origins: [] } })

test.describe('English browser', () => {
  test.use({ locale: 'en-US' })
  test('the page is marked English on first load', async ({ page }) => {
    await page.goto('/v2/')
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  })
})

test.describe('Chinese browser', () => {
  test.use({ locale: 'zh-CN' })
  test('the page stays marked Chinese', async ({ page }) => {
    await page.goto('/v2/')
    await expect(page.getByRole('button', { name: '登录' })).toBeVisible()
    await expect(page.locator('html')).toHaveAttribute('lang', 'zh-CN')
  })
})
