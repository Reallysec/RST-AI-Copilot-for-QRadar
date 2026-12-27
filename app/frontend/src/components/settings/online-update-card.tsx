// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, CheckmarkCircle02Icon, Download01Icon, Loading03Icon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { GatedButton } from '@/components/gated-button'
import { api } from '@/lib/api'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { SettingsCard } from '@/components/settings/settings-card'
import { ReleaseNotes } from '@/components/settings/release-notes'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Markdown } from '@/components/markdown'
import { useLang, useT } from '@/lib/i18n'
import { settingsCopy } from '@/locales/settings'
import { updatesCopy } from '@/locales/updates'

/* ---------------- 在线更新 ---------------- */

/*
 * Online image update. Read-only mirror of the release pipeline: the container
 * only downloads + verifies + stages a newer image; the actual install
 * (docker load / retag / health-gate / rollback) is the host-side
 * deploy/rst-update.sh — a container can't run docker. So this card gets the
 * operator to "staged & ready" and then tells them to run ./rst-update.sh.
 * Backend endpoints (both X-RST-Admin-Token gated):
 *   GET  /api/admin/release/status    → running/staged version + available offer
 *   POST /api/admin/release/download  → download + verify + stage, returns status
 */
export function OnlineUpdateCard() {
  const t = useT(settingsCopy)
  const u = useT(updatesCopy)
  const lang = useLang()
  const [confirming, setConfirming] = useState(false)
  const [status, setStatus] = useState<Awaited<ReturnType<typeof api.releaseStatus>> | null>(null)
  const [loading, setLoading] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setErr(null)
    try {
      setStatus(await api.releaseStatus())
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial load on mount
    load()
  }, [])

  async function download() {
    setDownloading(true)
    setErr(null)
    try {
      await api.releaseDownload()
      await load() // refresh running/staged/available from the source of truth
      toast.success(t('updateStaged'))
    } catch (e) {
      // Backend returns a Chinese detail (「当前没有可下载的新版本」/「下载/暂存失败：…」);
      // pass it straight through.
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setDownloading(false)
    }
  }

  const available = status?.available ?? null
  const staged = status?.staged_version ?? null
  // Backend only ever offers a version strictly newer than running, so "有 offer
  // 且尚未暂存该版本" = 可下载。已暂存该版本 = 就绪、按钮禁用。
  const canDownload = !!available && available.version !== staged
  // 「已暂存但还没装」不能写成「已是最新」—— 那会让人以为没事可做，而实际上
  // 还差宿主机上的一条命令。
  const stagedReady = !!available && available.version === staged
  // 一次都没和更新源（许可服务器心跳）通过话：不知道有没有新版，不能说「已是最新」。
  const unchecked = !loading && status != null && status.checked === false && !available && !staged
  const checkOff = status?.check_disabled === true
  // 更新前：当前版本到待装版本之间每一版的说明（已暂存的优先，那是 rst-update.sh
  // 要装的）。取不到也照样能更新，只是写明没取到。
  const notes = status?.upgrade_notes ?? null
  const before = (notes?.entries ?? [])
    .map((e) => (lang === 'en' ? e.before_en || e.before_zh : e.before_zh || e.before_en))
    .filter(Boolean)

  return (
    <SettingsCard
      title={t('updateCardTitle')}
      footer={
        err || staged || notes ? (
          /* `FrameFooter` 自己就是 flex-col，这里不用再套一层间距容器。 */
          <>
            {notes && (
              <section aria-label={u('notesTitle')} className="flex flex-col gap-3" data-testid="upgrade-notes">
                <h3 className="text-13 font-medium">
                  {u('notesTitle')}
                  <span className="ml-2 font-mono text-xs font-normal text-muted-foreground">
                    {u('fromTo', { from: notes.from, to: notes.to })}
                  </span>
                </h3>
                <ReleaseNotes entries={notes.entries} />
              </section>
            )}
            {err && (
              <Alert variant="destructive">
                <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
                <AlertDescription>{err}</AlertDescription>
              </Alert>
            )}
            {staged && (
              <Alert variant="success">
                <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} className="size-4" />
                <AlertDescription>
                  {/* `AlertDescription` 是 grid，直接子节点各占一行 —— 整句要包在
                      一个 p 里，否则版本号和命令会各占一行。 */}
                  <p>
                    {t('updateReady', { version: staged })}
                  </p>
                </AlertDescription>
              </Alert>
            )}
          </>
        ) : null
      }
    >
      <SettingField
        title={t('updateCurrentVersion')}
      >
        <div className="flex flex-wrap items-center gap-2 @md/field-group:justify-end">
          <code className="font-mono text-sm">{loading ? '…' : status?.running_version ?? '—'}</code>
          {!loading && (
            <Badge
              size="sm"
              variant={canDownload ? 'primary-light' : stagedReady ? 'success-light' : 'secondary'}
            >
              {canDownload
                ? t('updateFound', { version: available.version })
                : stagedReady
                  ? t('updateStagedPending', { version: staged })
                  : checkOff
                    ? t('updateCheckOff')
                    : unchecked
                      ? t('updateUnchecked')
                      : t('updateLatest')}
            </Badge>
          )}
        </div>
      </SettingField>

      <SettingField title={t('updateDownloadTitle')} last>
        <div className="flex @md/field-group:justify-end">
          <GatedButton
            gate="admin"
            className="rounded-full"
            size="sm"
            onClick={() => setConfirming(true)}
            disabled={loading || downloading || checkOff || !canDownload}
          >
            <HugeiconsIcon
              icon={downloading ? Loading03Icon : Download01Icon}
              strokeWidth={2}
              className={downloading ? 'size-3.5 animate-spin' : 'size-3.5'}
            />
            {downloading
              ? t('updateDownloading')
              : canDownload
                ? t('updateDownload')
                : stagedReady
                  ? t('updateStagedShort')
                  : checkOff
                    ? t('updateCheckOffShort')
                    : unchecked
                      ? t('updateUncheckedShort')
                      : t('updateLatest')}
          </GatedButton>
        </div>
      </SettingField>

      {/* 确认窗口写明「从 X 更新到 Y」，并把「升级前请注意」再摆一遍。 */}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {u('confirmTitle', { from: status?.running_version ?? '', to: available?.version ?? '' })}
            </AlertDialogTitle>
            <AlertDialogDescription>{u('confirmBody')}</AlertDialogDescription>
          </AlertDialogHeader>
          {before.length > 0 && (
            <Alert variant="warning">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>
                <p className="font-medium">{u('beforeUpgrade')}</p>
                {before.map((b, i) => <Markdown key={i}>{b}</Markdown>)}
              </AlertDescription>
            </Alert>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel>{u('cancel')}</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                setConfirming(false)
                void download()
              }}
            >
              {u('confirmGo')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </SettingsCard>
  )
}
