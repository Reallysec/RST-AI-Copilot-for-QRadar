// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from '@tanstack/react-router'

import { useIsAdmin } from '@/components/gated-button'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { useT } from '@/lib/i18n'
import { componentsCopy } from '@/locales/components'

/*
 * 首页给管理员的「初始配置」。一键安装（deploy.sh 不提问）之后，QRadar 连接、大模型、
 * license 都要在网页里配；这一条把三件事和去处列出来。
 * 和 Elastic 产品线同一个组件；完成规则跟 Splunk：license 标「可选」、不挡完成
 * （不导入就是开源版），QRadar 连接和大模型都配好就整块消失，开源版不会被一直提醒。
 *
 * 取不到的那一项按「已完成」算：宁可少提醒一次，也不要对着一台配好的机器一直喊。
 * 「稍后」只在这个浏览器标签页里收起，下次打开还会出现 —— 和 QRadar 首次配置弹窗的
 * 「稍后配置」同一个口径。
 */
const DISMISS_KEY = 'rst.setupChecklist.dismissed'
const ACTIVATED = new Set(['valid', 'expiring', 'grace'])

/** license 为 null：这份构建不含 ee/，没有激活这一步。 */
type Done = { qradar: boolean; llm: boolean; license: boolean | null }

function readDismissed(): boolean {
  try {
    return sessionStorage.getItem(DISMISS_KEY) === '1'
  } catch {
    return false
  }
}

export function SetupChecklist() {
  const t = useT(componentsCopy)
  const isAdmin = useIsAdmin()
  const [done, setDone] = useState<Done | null>(null)
  const [dismissed, setDismissed] = useState(readDismissed)

  useEffect(() => {
    if (!isAdmin || dismissed) return
    let alive = true
    Promise.all([
      api.ready().then((r) => r.configured, () => true),
      api.llmProviders().then((r) => r.providers.some((p) => p.enabled), () => true),
      api.licenseStatus().then((r) => (r.can_activate === false ? null : ACTIVATED.has(r.status)), () => true),
    ]).then(([qradar, llm, license]) => {
      if (alive) setDone({ qradar, llm, license })
    })
    return () => {
      alive = false
    }
  }, [isAdmin, dismissed])

  if (!isAdmin || dismissed || !done || (done.qradar && done.llm)) return null
  const count = Number(done.qradar) + Number(done.llm) + Number(done.license)

  const status = (ok: boolean, optional = false) => (
    <Badge size="sm" variant={ok ? 'success-light' : optional ? 'secondary' : 'warning-light'}>
      {ok ? t('setupDone') : optional ? t('setupOptional') : t('setupTodo')}
    </Badge>
  )
  const steps: Step[] = [
    { id: 'qradar', title: t('setupQradarTitle'), description: t('setupQradarDesc'), href: '/settings', status: status(done.qradar) },
    { id: 'llm', title: t('setupLlmTitle'), description: t('setupLlmDesc'), href: '/ai-settings', status: status(done.llm) },
    ...(done.license === null ? [] : [
      { id: 'license', title: t('setupLicTitle'), description: t('setupLicDesc'), href: '/license', status: status(done.license, true) },
    ]),
  ]

  function dismiss() {
    try {
      sessionStorage.setItem(DISMISS_KEY, '1')
    } catch {
      /* private mode: dismissed for this render only */
    }
    setDismissed(true)
  }

  return (
    <Frame className="@container w-full">
      <FrameHeader className="flex-row items-center justify-between gap-2 py-2">
        <FrameTitle>
          {t('setupTitle')}
          <span className="text-muted-foreground ms-2 text-xs font-normal">
            {t('setupProgress', { done: count, total: steps.length })}
          </span>
        </FrameTitle>
        <Button variant="ghost" size="sm" onClick={dismiss}>
          {t('setupLater')}
        </Button>
      </FrameHeader>
      <div className="grid gap-1 @lg:grid-cols-3">
        {steps.map((step, i) => (
          <StepPanel key={step.id} step={step} order={i + 1} />
        ))}
      </div>
    </Frame>
  )
}

type Step = { id: string; title: string; description: string; href: string; status: ReactNode }

/** 一步一格：左上序号、右上状态，下面是去处链接和一句说明。 */
function StepPanel({ step, order }: { step: Step; order: number }) {
  return (
    <FramePanel className="space-y-6">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm text-muted-foreground/50">{String(order).padStart(2, '0')}</h3>
        {step.status}
      </div>
      <div className="flex flex-col gap-2.5">
        <Link to={step.href} className="text-sm leading-tight font-medium transition-colors hover:text-primary">
          {step.title}
        </Link>
        <p className="text-xs leading-relaxed text-muted-foreground">{step.description}</p>
      </div>
    </FramePanel>
  )
}
