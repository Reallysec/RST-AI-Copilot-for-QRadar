// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Link, useLocation } from '@tanstack/react-router'

import {
  SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarMenu,
  SidebarMenuButton, SidebarMenuItem, useSidebar,
} from '@/components/ui/sidebar'
import { useT } from '@/lib/i18n'
import { shellCopy, type ShellKey } from '@/locales/shell'

import { NAV_GROUPS, NAV_SECONDARY, NAV_TABS, type NavItem } from './data'

/*
 * 侧栏的全部导航：业务分组（NAV_GROUPS）在前，「管理」（NAV_SECONDARY，偶尔才去的
 * 几页）在最后。所有行同一种行高和图标大小 —— 一条侧栏只用一套字号。
 * 选中行的底色和字色不在这里，在 AppShell 的 SidebarProvider 上统一定义。
 */

function matchesHref(pathname: string, item: NavItem) {
  if (item.exact) return pathname === item.href
  return pathname === item.href || pathname.startsWith(item.href + '/')
}

/** Active when the pathname matches the href (exact for "/", prefix otherwise).
 * A tab-family head (first item of a NAV_TABS group) also lights up on its
 * siblings' routes — /alerts, /users … have no rail row of their own. */
function isNavActive(pathname: string, item: NavItem) {
  if (matchesHref(pathname, item)) return true
  const family = NAV_TABS.find((g) => g.items[0]?.href === item.href)
  return !!family?.items.some((i) => matchesHref(pathname, i))
}

function NavSection({ label, items }: { label?: ShellKey; items: NavItem[] }) {
  const t = useT(shellCopy)
  const { pathname } = useLocation()
  // 手机上侧栏是个 Sheet，点了链接要自己收起来。
  const { isMobile, setOpenMobile } = useSidebar()
  const closeOnMobile = () => {
    if (isMobile) setOpenMobile(false)
  }

  return (
    <SidebarGroup>
      {/* 收起的图标列上不画组标题：只剩两个被截断的字。 */}
      {label ? <SidebarGroupLabel className="in-data-[state=collapsed]:hidden">{t(label)}</SidebarGroupLabel> : null}
      <SidebarGroupContent>
        <SidebarMenu>
          {items.map((item) => {
            const text = t(item.label)
            return (
              <SidebarMenuItem key={item.id}>
                <SidebarMenuButton
                  render={<Link to={item.href as never} onClick={closeOnMobile} />}
                  isActive={isNavActive(pathname, item)}
                  tooltip={text}
                >
                  {item.icon}
                  <span>{text}</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            )
          })}
        </SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  )
}

export function NavMain() {
  return (
    <>
      {NAV_GROUPS.map((g) => <NavSection key={g.id} label={g.label} items={g.items} />)}
      <NavSection label="groupAdmin" items={NAV_SECONDARY} />
    </>
  )
}
