// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { canSignOut, signOutUrl, type MeResponse } from './auth'

function me(over: Partial<MeResponse>): MeResponse {
  return {
    authenticated: true,
    login_enabled: false,
    sso_enabled: false,
    is_admin: false,
    role: null,
    multi_user: false,
    user: { username: 'ada', roles: [], source: 'sso' },
    ...over,
  }
}

const IDP_LOGOUT = '/oauth2/sign_out?rd=http://localhost:18081/realms/rst-copilot/protocol/openid-connect/logout?client_id=rst-copilot-proxy'

describe('sign-out', () => {
  it('is offered under SSO, where the product login is off', () => {
    expect(canSignOut(me({ sso_enabled: true }))).toBe(true)
    expect(canSignOut(me({ login_enabled: true }))).toBe(true)
    // No login, no SSO (Basic Auth / demo): nothing to sign out of.
    expect(canSignOut(me({}))).toBe(false)
    expect(canSignOut(me({ sso_enabled: true, authenticated: false }))).toBe(false)
    expect(canSignOut(null)).toBe(false)
  })

  it('goes to the proxy sign-out under SSO, so the IdP session ends too', () => {
    expect(signOutUrl(me({ sso_enabled: true, logout_url: IDP_LOGOUT }))).toBe(IDP_LOGOUT)
    expect(signOutUrl(me({ login_enabled: true, logout_url: '/oauth2/sign_out' }))).toBe('/v2/login')
    expect(signOutUrl(me({ sso_enabled: true }))).toBe('/v2/login')
    expect(signOutUrl(undefined)).toBe('/v2/login')
  })
})
