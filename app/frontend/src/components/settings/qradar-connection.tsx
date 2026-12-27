// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, Database02Icon, Loading03Icon, PlugSocketIcon,
} from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import { api } from '@/lib/api'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { IconTile } from '@/components/reui/icon-tile'
import { Input } from '@/components/ui/input'
import {
  Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle,
} from '@/components/ui/item'
import { Switch } from '@/components/ui/switch'
import { SecretInput } from '@/components/settings/secret-input'
import { useT, translate } from '@/lib/i18n'
import { apiErrorMessage } from '@/locales/errors'
import { settingsCopy } from '@/locales/settings'

/*
 * QRadar 连接的表单本体 —— 设置页的卡和首次安装的弹窗共用这一份。
 *
 * 两个入口的外壳不同（一个是页面上的一张卡，一个是登录后弹出来的框），但字段、
 * 校验、探活状态机完全一样。抄两遍的下场是有一天只改一边。
 *
 * 键名用后端 /api/settings 的扁平写法（`qradar.url`…），这样两个调用方都能把 draft
 * 直接 POST 出去，中间不需要一层映射。
 */

export const ES_KEYS = ['qradar.url', 'qradar.token', 'qradar.api_version', 'qradar.verify_certs', 'qradar.ca_cert'] as const

export type EsKey = (typeof ES_KEYS)[number]
export type EsSettings = Record<EsKey, string>

export const EMPTY_ES: EsSettings = {
  'qradar.url': '',
  'qradar.token': '',
  'qradar.api_version': '',
  'qradar.verify_certs': '',
  'qradar.ca_cert': '',
}

/** 跟后端读布尔环境变量的方式一致（`1` / `true` / `yes`，不分大小写）。
    只认 'true' 的话，.env 里写 `=1` 的部署界面显示关、运行时却在校验。 */
function isTruthy(v: string | undefined): boolean {
  return ['1', 'true', 'yes'].includes((v ?? '').trim().toLowerCase())
}

/* `idle` 不等于「连不上」——它是「这套参数还没验证过」。两者在界面上长得完全
   不同，混成一个 boolean 会让新装的机器一打开就红一片。 */
export type EsTestState =
  | { phase: 'idle' }
  | { phase: 'testing' }
  | { phase: 'ok'; version?: string; build?: string; latency_ms?: number; permissions?: Record<string, boolean> }
  | { phase: 'failed'; error: string }

export function useEsProbe() {
  const [test, setTestState] = useState<EsTestState>({ phase: 'idle' })
  /* 每次探活 / 每次外部改状态都换一个号，回来的结果号对不上就丢掉。否则先发的
     那次（旧参数）晚到，会把改过的新参数标成「已连接」，保存闸随之放行一个没
     测过的地址。 */
  const seq = useRef(0)

  const setTest = useCallback((s: EsTestState) => {
    seq.current += 1
    setTestState(s)
  }, [])

  const probe = useCallback(async (req: Parameters<typeof api.testQradarConnection>[0]) => {
    const id = ++seq.current
    setTestState({ phase: 'testing' })
    try {
      const r = await api.testQradarConnection(req)
      if (id !== seq.current) return
      setTestState(r.ok ? { phase: 'ok', ...r } : {
        phase: 'failed',
        // 后端带 code + params：英文界面按码翻译，中文用 detail（即 r.error）。
        error: r.error
          ? apiErrorMessage({ ...r, detail: r.error }, r.error)
          : translate(settingsCopy, 'errConnect'),
      })
    } catch (e) {
      if (id !== seq.current) return
      // 探活本身失败（网关不可达 / 无管理员权限）跟「集群连不上」是两回事，
      // 但对操作者是同一句话：这套参数现在不能用。
      setTestState({ phase: 'failed', error: e instanceof Error ? e.message : String(e) })
    }
  }, [])

  /** 用当前 draft 探一次。 */
  function probeDraft(draft: EsSettings) {
    return probe({
      url: draft['qradar.url'],
      token: draft['qradar.token'],
      api_version: draft['qradar.api_version'] || undefined,
      verify_certs: isTruthy(draft['qradar.verify_certs']),
      ca_cert: draft['qradar.ca_cert'],
    })
  }

  return { test, setTest, probe, probeDraft }
}

/*
 * 状态行是集成列表里的那种一行：左边一个图标砖 + 名称，
 * 中间一枚状态 Badge，右边一个动作按钮。这里只有一条连接，
 * 所以只留这一行、去掉列表外壳。
 */
export function EsStatusRow({
  url,
  test,
  onTest,
  disabled,
}: {
  url: string
  test: EsTestState
  onTest: () => void
  disabled?: boolean
}) {
  const t = useT(settingsCopy)
  // 后端按 method 默认拒写，viewer 点了只会拿 403 —— 在按钮上就挡住，
  // 两个入口（设置页的卡、首装弹窗）共用这一行，各挡各的会漏一边。
  const status =
    test.phase === 'ok'
      ? { variant: 'success-light' as const, label: t('connOk') }
      : test.phase === 'failed'
        ? { variant: 'destructive-light' as const, label: t('connFail') }
        : test.phase === 'testing'
          ? { variant: 'secondary' as const, label: t('connTesting') }
          : url.trim()
            ? { variant: 'warning-light' as const, label: t('connUnverified') }
            : { variant: 'secondary' as const, label: t('connNotConfigured') }

  return (
    <Item className="items-center px-4 py-3">
      <ItemMedia className="translate-y-0! self-center!">
        <IconTile variant="soft" size="sm">
          <HugeiconsIcon icon={Database02Icon} strokeWidth={2} className="size-4" />
        </IconTile>
      </ItemMedia>
      <ItemContent className="min-w-0 gap-0">
        <ItemTitle className="w-full min-w-0 gap-2">
          <span className="truncate">
            QRadar Console
          </span>
          <Badge size="sm" variant={status.variant}>{status.label}</Badge>
        </ItemTitle>
        <ItemDescription className="line-clamp-1 font-mono text-xs">
          {url.trim() || t('noUrlYet')}
          {test.phase === 'ok' && test.version ? ` · ${test.version}` : ''}
          {test.phase === 'ok' && test.latency_ms != null ? ` · ${test.latency_ms} ms` : ''}
        </ItemDescription>
      </ItemContent>
      <ItemActions className="ml-auto shrink-0 justify-end">
        <GatedButton
          gate="write"
          variant="outline"
          size="sm"
          onClick={onTest}
          disabled={disabled || test.phase === 'testing'}
        >
          <HugeiconsIcon
            icon={test.phase === 'testing' ? Loading03Icon : PlugSocketIcon}
            strokeWidth={2}
            className={test.phase === 'testing' ? 'size-3.5 animate-spin' : 'size-3.5'}
          />
          {test.phase === 'testing' ? t('testing') : t('testConnection')}
        </GatedButton>
      </ItemActions>
    </Item>
  )
}

/** Console 地址 / SEC Token / API 版本（+ https 才出现的 TLS 两行）。 */
export function EsFields({
  draft,
  original,
  patch,
  loading,
}: {
  draft: EsSettings
  /** 服务端那一份 —— 已存的 Token 以占位串回来，用它切到「替换」输入。 */
  original?: Partial<EsSettings>
  patch: (k: EsKey, v: string) => void
  loading?: boolean
}) {
  const t = useT(settingsCopy)
  const verify = isTruthy(draft['qradar.verify_certs'])
  const isHttps = draft['qradar.url'].trim().toLowerCase().startsWith('https://')

  return (
    <>
      <SettingField title={t('fieldClusterUrl')} labelFor="qradar-url">
        <Input
          id="qradar-url"
          value={draft['qradar.url']}
          onChange={(e) => patch('qradar.url', e.target.value)}
          placeholder="https://qradar.example.com"
          disabled={loading}
          className="font-mono text-xs"
        />
      </SettingField>

      <SettingField title={t('fieldToken')} hint={t('tokenDesc')} labelFor="qradar-token">
        <SecretInput
          id="qradar-token"
          type="password"
          original={original?.['qradar.token'] ?? ''}
          value={draft['qradar.token']}
          onChange={(v) => patch('qradar.token', v)}
          disabled={loading}
          allowClear={false}
          className="font-mono text-xs"
        />
      </SettingField>

      <SettingField title={t('fieldApiVersion')} hint={t('apiVersionDesc')} labelFor="qradar-api" last={!isHttps}>
        <Input
          id="qradar-api"
          value={draft['qradar.api_version']}
          onChange={(e) => patch('qradar.api_version', e.target.value)}
          placeholder="20.0"
          disabled={loading}
          className="font-mono text-xs"
        />
      </SettingField>

      {/* TLS 两行只在 https 地址下出现。QRadar Console 几乎都是自签证书，所以
          默认不校验；换了受信证书再打开。 */}
      {isHttps && (
        <>
          <SettingField
            title={t('fieldVerifyCerts')}
            hint={t('verifyCertsDesc')}
            labelFor="qradar-verify"
            contentClassName="@md/field-group:w-auto"
          >
            <div className="flex @md/field-group:justify-end">
              <Switch
                id="qradar-verify"
                checked={verify}
                onCheckedChange={(v) => patch('qradar.verify_certs', v ? 'true' : 'false')}
                disabled={loading}
              />
            </div>
          </SettingField>

          <SettingField
            title={t('fieldCaPath')}
            hint={t('caPathDesc')}
            labelFor="qradar-ca"
            last
          >
            <Input
              id="qradar-ca"
              value={draft['qradar.ca_cert']}
              onChange={(e) => patch('qradar.ca_cert', e.target.value)}
              placeholder="/certs/qradar-ca.pem"
              disabled={loading}
              className="font-mono text-xs"
            />
          </SettingField>
        </>
      )}
    </>
  )
}


/* 调用方要先问「有没有话要说」再决定给不给容器 —— `<EsTestNotice/>` 这个元素
   本身永远是真值，直接塞进条件里会画出一条空面板。 */
export function hasEsNotice(test: EsTestState): boolean {
  return test.phase === 'failed' || (test.phase === 'ok' && missingPerms(test).length > 0)
}

function missingPerms(test: EsTestState): string[] {
  if (test.phase !== 'ok' || !test.permissions) return []
  return Object.entries(test.permissions).filter(([, ok]) => !ok).map(([k]) => k)
}

/** 探活结果的解释 —— 失败原因，或「连上了但 Token 少了某类权限」这种半通状态。 */
export function EsTestNotice({ test }: { test: EsTestState }) {
  const t = useT(settingsCopy)
  if (test.phase === 'failed') {
    return (
      <Alert variant="destructive">
        <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
        <AlertDescription>{test.error}</AlertDescription>
      </Alert>
    )
  }
  /* 连得上但 Token 的安全配置缺了某个 API 家族（Ariel / Offenses / Rules / 日志源），
     是权限问题不是网络问题 —— 只显示一个绿勾，客户会在后面每一个空页面上重新排查。 */
  const missing = missingPerms(test)
  if (test.phase === 'ok' && missing.length > 0) {
    return (
      <Alert variant="warning">
        <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
        <AlertDescription>
          {t('noListPerm', { apis: missing.join(', ') })}
        </AlertDescription>
      </Alert>
    )
  }
  return null
}
