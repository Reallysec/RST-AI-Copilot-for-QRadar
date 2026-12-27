// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 智能查询 —— the product's single query surface.
 *
 * Same shape as the Elastic sibling: one composer, an append-only stream of
 * answers, every action scoped to the answer it belongs to. What differs is
 * the payload: the model writes an AQL statement (a string, not a DSL body),
 * Ariel answers with a flat table, and there is no index routing — the only
 * choice is events vs flows.
 *
 *   • The generated AQL executes automatically. Trust is preserved by showing
 *     it under 查看生成的 AQL — editable, re-runnable, visible on demand.
 *   • Submitting CONTINUES the conversation; 新话题 is the explicit escape.
 *   • Per-answer actions (rows, save, feedback, Console link, interpret, send
 *     to triage) live on the answer card and appear only when they apply.
 */

import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, Bookmark01Icon, CalendarClockIcon, ChevronDownIcon, ChevronRightIcon, ExternalLinkIcon, ListChecksIcon, Loading03Icon, PencilIcon, PlayIcon, RefreshCwIcon, SendIcon, SparklesIcon, ThumbsDownIcon, ThumbsUpIcon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'
import { useGate } from '@/components/gated-button'
import { api, type ApiError, type ArielSource, type ExecuteResponse } from '@/lib/api'
import { ChatPanel } from '@/components/chat/panel/chat-panel'
import type { StarterGroup, ThreadSummary } from '@/components/chat/panel/types'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { HintTip } from '@/components/hint-tip'
import { Textarea } from '@/components/ui/textarea'
import { Pill } from '@/components/ui/Pill'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { AqlPreview } from '@/components/AqlPreview'
import { ResultTable } from '@/components/ResultTable'
import { OperatingOverview } from '@/components/home/OperatingOverview'
import { SetupChecklist } from '@/components/home/SetupChecklist'
import { ExplainLogDialog, type ExplainResultPayload } from '@/components/ExplainLogDialog'
import { InvestigationDialog } from '@/components/InvestigationDialog'
import { genCostText } from '@/lib/genCost'
import { classifyError } from '@/lib/errorHelp'
import { setHandoff } from '@/lib/handoff'
import {
  NEW_QUERY_EVENT,
  pushHistory,
  relativeTime,
  setPending,
  takePending,
} from '@/lib/history'
import { savePref, getPrefs } from '@/lib/prefs'
import { ThinkingToggle, useThinking } from '@/components/ThinkingToggle'
import {
  addSaved,
  listSavedLocal,
  SAVED_QUERIES_EVENT,
  type SavedQuery,
} from '@/lib/savedQueries'
import type { AppliedTimeWindow } from '@/lib/api'
import {
  ALL_TIME,
  rangeLabel,
  resolveRange,
  TimeRangePicker,
  type TimeRange as PickedRange,
} from '@/components/shared/time-range-picker'
import {
  streamGenerate, streamSuggestAngles, type StreamDoneEvent,
} from '@/lib/streamingClient'
import { getLang, useT, translate, type Translate, uiLocale } from '@/lib/i18n'
import { chatCopy, type ChatKey } from '@/locales/chat'
import { commonCopy } from '@/locales/common'
import { cn } from '@/lib/utils'
import { apiErrorMessage } from '@/locales/errors'
import { GenerationProgress } from '@/components/chat/generation-progress'

type Phase = 'generating' | 'executing' | 'done' | 'error'

interface Turn {
  id: string
  question: string
  source: ArielSource
  phase: Phase
  /** Raw model output while the AQL is still streaming. */
  streamText: string | null
  startedAt: number
  writingAt: number | null
  runningAt: number | null
  thinking: string
  gen: StreamDoneEvent | null
  promptVersion: string | null
  result: ExecuteResponse | null
  error: string | null
  /** Only a genuine execution failure is worth feeding back to the model. */
  errorSource: 'generate' | 'execute' | null
  /** Replayed from history with a cached AQL, so no LLM call was made. */
  cached: boolean
  rows: number
  aqlEdited: boolean
  feedbackSent: 'up' | 'down' | null
  showNegFeedback: boolean
  feedbackError: string | null
  consoleLoading: boolean
  consoleError: string | null
}

const DEFAULT_ROWS = 50
const SOURCES: ArielSource[] = ['events', 'flows']

function asSource(v: unknown): ArielSource {
  return v === 'flows' ? 'flows' : 'events'
}

function newTurn(id: string, question: string, source: ArielSource, phase: Phase): Turn {
  return {
    id, question, source, phase,
    streamText: phase === 'generating' ? '' : null,
    startedAt: Date.now(), writingAt: null, runningAt: null, thinking: '',
    gen: null, promptVersion: null, result: null, error: null, errorSource: null,
    cached: false, rows: DEFAULT_ROWS, aqlEdited: false,
    feedbackSent: null, showNegFeedback: false, feedbackError: null,
    consoleLoading: false, consoleError: null,
  }
}

/* Openers for the empty state. Every option is one AQL away. */
const OPENER_KEYS: Array<{ q: ChatKey; options: ChatKey[] }> = [
  { q: 'opener1', options: ['opener1Opt1', 'opener1Opt2', 'opener1Opt3', 'opener1Opt4'] },
  { q: 'opener2', options: ['opener2Opt1', 'opener2Opt2', 'opener2Opt3', 'opener2Opt4'] },
  { q: 'opener3', options: ['opener3Opt1', 'opener3Opt2', 'opener3Opt3', 'opener3Opt4'] },
  { q: 'opener4', options: ['opener4Opt1', 'opener4Opt2', 'opener4Opt3', 'opener4Opt4'] },
  { q: 'opener5', options: ['opener5Opt1', 'opener5Opt2', 'opener5Opt3', 'opener5Opt4'] },
  { q: 'opener6', options: ['opener6Opt1', 'opener6Opt2', 'opener6Opt3', 'opener6Opt4'] },
]

export function ChatPage() {
  const t = useT(chatCopy)
  const tr = t
  const navigate = useNavigate()
  const [source, setSource] = useState<ArielSource>(() => asSource(getPrefs().defaultSource))
  const thinking = useThinking()
  const [timeRange, setTimeRange] = useState<PickedRange>(ALL_TIME)
  const rangeRef = useRef(timeRange)
  useEffect(() => {
    rangeRef.current = timeRange
  }, [timeRange])
  const [turns, setTurns] = useState<Turn[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [explainDoc, setExplainDoc] = useState<Record<string, unknown> | null>(null)
  // The row's own turn source (events / flows), not whatever the toggle says now.
  const [explainDocSource, setExplainDocSource] = useState<ArielSource>(source)
  const [investigateDoc, setInvestigateDoc] = useState<Record<string, unknown> | null>(null)
  const [explainTurnId, setExplainTurnId] = useState<string | null>(null)

  const ctrlRef = useRef<AbortController | null>(null)
  const requestedThreadRef = useRef<string | null>(null)
  const execCtrls = useRef(new Map<string, AbortController>())
  const bottomRef = useRef<HTMLDivElement>(null)

  const busy = turns.some((t) => t.phase === 'generating' || t.phase === 'executing')

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns.length])

  useEffect(() => {
    const ctrls = execCtrls.current
    return () => {
      ctrlRef.current?.abort()
      for (const c of ctrls.values()) c.abort()
    }
  }, [])

  const patch = useCallback((id: string, p: Partial<Turn>) => {
    setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, ...p } : t)))
  }, [])

  const runExecute = useCallback(
    async (
      id: string,
      aql: string,
      opts: { rows?: number; question?: string; noWindow?: boolean } = {},
    ) => {
      execCtrls.current.get(id)?.abort()
      const ctrl = new AbortController()
      execCtrls.current.set(id, ctrl)
      // Drop the previous result too: on failure the old table would otherwise
      // stay under the new error and read as this run's output.
      patch(id, { phase: 'executing', runningAt: Date.now(), result: null, error: null, errorSource: null })
      try {
        const r = await api.execute(
          {
            aql,
            rows: opts.rows ?? DEFAULT_ROWS,
            question: opts.question,
            question_has_time: !!opts.noWindow,
            ...(opts.noWindow ? {} : resolveRange(rangeRef.current)),
          },
          ctrl.signal,
        )
        if (execCtrls.current.get(id) !== ctrl) return
        patch(id, { result: r, phase: 'done' })
      } catch (e) {
        if (ctrl.signal.aborted) return
        const err = e as ApiError
        patch(id, { phase: 'error', error: err.message, errorSource: 'execute' })
      } finally {
        if (execCtrls.current.get(id) === ctrl) execCtrls.current.delete(id)
      }
    },
    [patch],
  )

  /** Execute an answer's AQL with its current row count applied. */
  const executeTurn = useCallback(
    (t: Turn, over: { aql?: string; rows?: number } = {}) => {
      const aql = over.aql ?? t.gen?.aql
      if (!aql) return
      void runExecute(t.id, aql, { rows: over.rows ?? t.rows })
    },
    [runExecute],
  )

  const failRunningTurns = useCallback((phases: Phase[], message: string) => {
    setTurns((ts) =>
      ts.map((t) =>
        phases.includes(t.phase)
          ? { ...t, phase: 'error' as const, errorSource: null, streamText: null, error: message }
          : t,
      ),
    )
  }, [])

  const send = useCallback(
    (raw: string, opts: { overrideSource?: ArielSource; fixContext?: string } = {}) => {
      const question = raw.trim()
      const src = opts.overrideSource ?? source
      if (!question) return
      // A history thread still loading must not land on top of this new turn.
      requestedThreadRef.current = null
      failRunningTurns(['generating'], t('interrupted'))
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      setTurns((ts) => [...ts, newTurn(id, question, src, 'generating')])

      ctrlRef.current?.abort()
      ctrlRef.current = streamGenerate(
        {
          source: src,
          question: opts.fixContext
            ? `${question}\n\n${t('fixContextPrompt')}\n${opts.fixContext}`
            : question,
          conversation_id: conversationId,
          reasoning: thinking,
          ...resolveRange(rangeRef.current),
        },
        {
          onMeta: (e) => {
            if (e.conversation_id) {
              setConversationId(e.conversation_id)
              setThreadsKey((k) => k + 1)
            }
            patch(id, { promptVersion: e.prompt_version ?? null })
          },
          onChunk: (e) =>
            setTurns((ts) =>
              ts.map((t) =>
                t.id === id
                  ? { ...t, streamText: (t.streamText ?? '') + e.text, writingAt: t.writingAt ?? Date.now() }
                  : t,
              ),
            ),
          onThinking: (e) =>
            setTurns((ts) =>
              ts.map((t) => (t.id === id ? { ...t, thinking: t.thinking + e.text } : t)),
            ),
          onDone: (e) => {
            patch(id, { gen: e, streamText: null })
            if (!e.aql) {
              patch(id, {
                phase: 'error',
                errorSource: 'generate',
                error: e.validation_error ?? t('errNoAql'),
              })
              return
            }
            /* 问题里明确说了时间 → 它赢，筛选器同步显示成同一段。 */
            const qWins = e.time_window?.mode === 'question_wins'
            if (qWins && e.time_window?.since) {
              setTimeRange({
                kind: 'custom',
                since: e.time_window.since,
                until: e.time_window.until ?? undefined,
              })
            }
            pushHistory({ question, source: src, aql: e.aql, confidence: e.confidence })
            setThreadsKey((k) => k + 1)
            void runExecute(id, e.aql, { question, noWindow: qWins })
          },
          onError: (m) =>
            patch(id, {
              phase: 'error',
              streamText: null,
              errorSource: 'generate',
              error: m || t('errGenerate'),
            }),
        },
      )
    },
    [conversationId, failRunningTurns, source, patch, runExecute, t],
  )

  const sendRef = useRef(send)
  useEffect(() => {
    sendRef.current = send
  }, [send])

  /* Replay from 历史 / 我的常用. A cached AQL skips the LLM entirely. */
  useEffect(() => {
    function hydrate() {
      const p = takePending()
      if (!p?.question) return
      const src = asSource(p.source)
      if (p.source) setSource(src)
      if (!p.aql) {
        sendRef.current(p.question, { overrideSource: src })
        return
      }
      const cachedAql = p.aql
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      const base = newTurn(id, p.question, src, 'executing')
      setTurns((ts) => [
        ...ts,
        {
          ...base,
          cached: true,
          promptVersion: p.prompt_version ?? null,
          gen: { type: 'done', aql: cachedAql, explanation: '', confidence: p.confidence ?? 'medium' },
        },
      ])
      void runExecute(id, cachedAql)
    }
    hydrate()
    window.addEventListener('rst-pending-changed', hydrate)
    return () => window.removeEventListener('rst-pending-changed', hydrate)
  }, [runExecute])

  const onNewTopic = useCallback(() => {
    // Invalidate a thread that is still loading, or its late response would
    // replace the fresh topic.
    requestedThreadRef.current = null
    ctrlRef.current?.abort()
    for (const c of execCtrls.current.values()) c.abort()
    execCtrls.current.clear()
    setConversationId(null)
    setTurns([])
  }, [])

  useEffect(() => {
    window.addEventListener(NEW_QUERY_EVENT, onNewTopic)
    return () => window.removeEventListener(NEW_QUERY_EVENT, onNewTopic)
  }, [onNewTopic])

  const saveQuery = useCallback(async (t: Turn) => {
    const aql = t.gen?.aql
    if (!aql) return
    const name = window.prompt(tr('promptSaveName'), t.question.slice(0, 24))
    if (name === null) return
    const finalName = name.trim() || t.question.slice(0, 24)
    await addSaved({ name: finalName, question: t.question, source: t.source, aql })
    toast.success(tr('okSavedQuery', { name: finalName }))
  }, [tr])

  const consoleLink = useCallback(
    async (t: Turn) => {
      const aql = t.result?.aql ?? t.gen?.aql
      if (!aql) return
      patch(t.id, { consoleLoading: true, consoleError: null })
      try {
        const r = await api.consoleLink({ aql })
        window.open(r.url, '_blank', 'noopener,noreferrer')
      } catch (e) {
        patch(t.id, { consoleError: e instanceof Error ? e.message : String(e) })
      } finally {
        patch(t.id, { consoleLoading: false })
      }
    },
    [patch],
  )

  const sendFeedback = useCallback(
    async (t: Turn, correct: boolean, comment?: string, suggestedAql?: string) => {
      try {
        await api.feedback({
          question: t.question,
          source: t.source,
          aql: t.gen?.aql ?? null,
          correct,
          comment: comment ?? null,
          suggested_aql: suggestedAql ?? null,
          prompt_version: t.promptVersion,
          aql_was_edited: t.aqlEdited,
        })
        patch(t.id, { feedbackSent: correct ? 'up' : 'down', showNegFeedback: false, feedbackError: null })
      } catch (e) {
        patch(t.id, {
          feedbackError:
            e instanceof Error ? `${tr('errFeedback')}: ${e.message}` : tr('errFeedback'),
        })
      }
    },
    [patch, tr],
  )

  const sendToTriage = useCallback(
    (t: Turn) => {
      const all = t.result?.rows ?? []
      if (all.length === 0) return
      const MAX = 100
      const truncated =
        all.length > MAX ? tr('triageTruncated', { max: MAX, total: all.length }) : ''
      setHandoff('triage', {
        alerts: all.slice(0, MAX).map((r, i) => ({ _id: `${t.result?.search_id ?? t.id}#${i}`, _source: r })),
        sourceNote: tr('triageSourceNote', { question: t.question, source: t.source, truncated }),
      })
      navigate({ to: '/triage' })
    },
    [navigate, tr],
  )

  const explainTurn = turns.find((t) => t.id === explainTurnId) ?? null
  const explainPayload: ExplainResultPayload | null = useMemo(() => {
    if (!explainTurn?.result) return null
    return {
      question: explainTurn.question,
      aql: explainTurn.result.aql,
      rows: explainTurn.result.rows.slice(0, 50),
      total: explainTurn.result.total,
    }
  }, [explainTurn])

  const [threadsKey, setThreadsKey] = useState(0)
  const threads = useThreads(threadsKey)
  const { starters, saved } = useStarters()
  const title =
    turns[0]?.question.slice(0, 60) ??
    (conversationId
      ? (threads.find((t) => t.id === conversationId)?.title ?? t('currentThread'))
      : t('newThread'))

  const stopRun = useCallback(() => {
    ctrlRef.current?.abort()
    for (const c of execCtrls.current.values()) c.abort()
    execCtrls.current.clear()
    failRunningTurns(['generating', 'executing'], t('stopped'))
  }, [failRunningTurns, t])

  /* Open a past conversation: turns are replayed from the AQL the server kept,
     NOT re-executed. Each answer carries a 运行 button. */
  const openThread = useCallback(
    async (id: string) => {
      if (id === conversationId) return
      stopRun()
      requestedThreadRef.current = id
      try {
        const c = await api.conversation(id)
        if (requestedThreadRef.current !== id) return
        setConversationId(id)
        setTurns(
          c.turns.map((tn, i) => {
            const status = tn.status ?? 'done'
            const ok = status === 'done' && !!tn.aql
            const replayError = ok
              ? null
              : status === 'failed'
                ? tr('turnFailedReplay', {
                    msg: apiErrorMessage(
                      { detail: tn.error?.message ?? '', code: tn.error?.code },
                      tn.error?.message ?? '',
                    ),
                  })
                : status === 'aborted'
                  ? tr('turnAbortedReplay')
                  : status === 'pending'
                    ? tr('turnPendingReplay')
                    : tr('errNoReplayableQuery')
            return {
              ...newTurn(`${id}_${i}`, tn.question, asSource(tn.source), ok ? 'done' : 'error'),
              cached: true,
              gen: ok
                ? { type: 'done' as const, aql: tn.aql!, explanation: tn.explanation ?? '', confidence: 'medium' as const }
                : null,
              error: replayError,
              errorSource: ok ? null : ('generate' as const),
            }
          }),
        )
      } catch (e) {
        if (requestedThreadRef.current !== id) return
        toast.error(e instanceof Error ? `${tr('errOpenThread')}: ${e.message}` : tr('errOpenThread'))
      }
    },
    [conversationId, stopRun, tr],
  )

  const onComposerSend = useCallback(
    (text: string) => {
      const hit = saved.find((s) => s.question === text)
      if (hit?.aql) {
        setPending({ question: hit.question, source: hit.source, aql: hit.aql })
        return
      }
      send(text)
    },
    [saved, send],
  )

  const live = turns[turns.length - 1]
  const activityLabel =
    live && (live.phase === 'generating' || live.phase === 'executing')
      ? live.phase === 'generating'
        ? t('activityGenerating')
        : t('activityExecuting', { scope: live.source })
      : t('activityIdle')

  const renderAnswer = useCallback(
    (turnId: string) => {
      const t = turns.find((x) => x.id === turnId)
      if (!t) return null
      return (
        <TurnView
          turn={t}
          onRetry={() => send(t.question, { overrideSource: t.source })}
          onRepair={() => send(t.question, { overrideSource: t.source, fixContext: t.error ?? undefined })}
          onRun={() => executeTurn(t)}
          onWidenWindow={() => {
            const wider: PickedRange = { kind: 'preset', preset: '7d' }
            // send reads rangeRef; the effect that syncs it from state runs
            // only after this render, so write it now.
            rangeRef.current = wider
            setTimeRange(wider)
            send(t.question, { overrideSource: t.source })
          }}
          onAqlChange={(next) => {
            patch(t.id, { gen: t.gen ? { ...t.gen, aql: next } : t.gen, aqlEdited: true, cached: false })
            executeTurn(t, { aql: next })
          }}
          onRowsChange={(n) => {
            patch(t.id, { rows: n })
            executeTurn(t, { rows: n })
          }}
          onExplainResult={() => setExplainTurnId(t.id)}
          onExplainDoc={(d) => {
            setExplainDocSource(t.source)
            setExplainDoc(withQuery(d, t))
          }}
          onInvestigateDoc={(d) => setInvestigateDoc(withQuery(d, t))}
          onSendToTriage={() => sendToTriage(t)}
          onSaveQuery={() => void saveQuery(t)}
          onConsoleLink={() => void consoleLink(t)}
          onFeedbackUp={() => void sendFeedback(t, true)}
          onFeedbackDownToggle={() => patch(t.id, { showNegFeedback: !t.showNegFeedback })}
          onFeedbackDown={(comment, aql) => void sendFeedback(t, false, comment, aql)}
          onDismissFeedbackError={() => patch(t.id, { feedbackError: null })}
        />
      )
    },
    [consoleLink, executeTurn, patch, saveQuery, send, sendFeedback, sendToTriage, turns],
  )

  return (
    <div className="flex min-h-[calc(100svh-var(--header-height)-2rem)] flex-col">
      <h1 className="sr-only">{t('srTitle')}</h1>
      <ChatPanel
        turns={turns}
        renderAnswer={renderAnswer}
        busy={busy}
        activity={activityLabel}
        title={title}
        viewer={t('viewerName')}
        threads={threads}
        activeThreadId={conversationId}
        starters={starters}
        overview={<div className="flex flex-col gap-3"><SetupChecklist /><OperatingOverview /></div>}
        heading={t('heading')}
        subheading={t('subheading')}
        placeholder={t('composerPlaceholder')}
        scope={
          <>
            {/* events / flows：Ariel 只有这两张表。默认 events，选了写进偏好。 */}
            <ToggleGroup
              multiple={false}
              value={[source]}
              onValueChange={(v) => {
                const next = asSource(v[0])
                setSource(next)
                savePref({ defaultSource: next })
              }}
              variant="outline"
              size="sm"
              aria-label={t('sourceTitle')}
              title={t('sourceTitle')}
              className="border-0 bg-transparent shadow-none"
            >
              {SOURCES.map((s) => (
                <ToggleGroupItem key={s} value={s} className="font-mono text-12">
                  {s === 'events' ? t('sourceEvents') : t('sourceFlows')}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
            <TimeRangePicker
              value={timeRange}
              onChange={setTimeRange}
              className="h-8 border-0 bg-transparent shadow-none"
            />
            <ThinkingToggle />
          </>
        }
        onOpenThread={(id) => void openThread(id)}
        onDeleteThread={(id) => {
          void api
            .conversationDelete(id)
            .then(() => setThreadsKey((k) => k + 1))
            .catch((e: ApiError) => toast.error(e.message))
        }}
        onNew={onNewTopic}
        onAsk={onComposerSend}
        onStop={stopRun}
      />

      <ExplainLogDialog
        open={!!explainDoc}
        onOpenChange={(v) => !v && setExplainDoc(null)}
        doc={explainDoc}
        source={explainDocSource}
        onUpgradeToInvestigate={() => {
          setInvestigateDoc(explainDoc)
          setExplainDoc(null)
        }}
      />
      <ExplainLogDialog
        open={!!explainTurnId}
        onOpenChange={(v) => !v && setExplainTurnId(null)}
        doc={null}
        source={explainTurn?.source ?? source}
        resultPayload={explainPayload}
        onUseSuggestion={(s) => {
          setExplainTurnId(null)
          send(s)
        }}
      />
      <InvestigationDialog
        open={!!investigateDoc}
        onOpenChange={(v) => !v && setInvestigateDoc(null)}
        alert={investigateDoc}
      />
    </div>
  )
}

/* 网关脱敏要知道哪一列是用户名，改过名的列（username AS who）只有查询语句说得清。 */
const withQuery = (doc: Record<string, unknown>, turn: Turn) => ({
  ...doc,
  _aql: turn.result?.aql ?? turn.gen?.aql ?? undefined,
})

function useStarters(): { starters: StarterGroup[]; saved: SavedQuery[] } {
  const t = useT(chatCopy)
  const [saved, setSaved] = useState<SavedQuery[]>(listSavedLocal)
  // One suggest-angles stream at a time; leaving the page cancels it.
  const anglesCtrl = useRef<AbortController | null>(null)
  useEffect(() => () => anglesCtrl.current?.abort(), [])

  useEffect(() => {
    const refreshSaved = () => setSaved(listSavedLocal())
    window.addEventListener(SAVED_QUERIES_EVENT, refreshSaved)
    return () => window.removeEventListener(SAVED_QUERIES_EVENT, refreshSaved)
  }, [])

  const starters = useMemo<StarterGroup[]>(() => {
    const groups: StarterGroup[] = []
    if (saved.length > 0)
      groups.push({
        id: 'saved',
        label: t('starterSaved'),
        icon: <HugeiconsIcon icon={Bookmark01Icon} strokeWidth={2} aria-hidden="true" />,
        questions: saved.map((s) => ({ label: s.question, text: s.question })),
      })
    groups.push({
      id: 'samples',
      label: t('starterSamples'),
      icon: <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} aria-hidden="true" />,
      questions: OPENER_KEYS.map(({ q, options }) => ({
        label: t(q),
        hint: t(options[0]),
        text: t(q),
        angles: options.map((k) => ({ label: t(k), text: `${t(q)}${t('openerJoin')}${t(k)}` })),
        suggest: (existing, onAngle) => {
          anglesCtrl.current?.abort()
          const ctrl = new AbortController()
          anglesCtrl.current = ctrl
          return streamSuggestAngles({ question: t(q), indices: [], existing, lang: getLang() }, onAngle, ctrl.signal)
        },
      })),
    })
    return groups
  }, [saved, t])

  return { starters, saved }
}

function useThreads(reloadKey: number): ThreadSummary[] {
  const [threads, setThreads] = useState<ThreadSummary[]>([])
  useEffect(() => {
    let live = true
    void api
      .conversationsList({ limit: 30 })
      .then(({ conversations }) => {
        if (!live) return
        const dayAgo = Date.now() - 24 * 3600 * 1000
        setThreads(
          conversations.map((c) => ({
            id: c.id,
            title: c.first_question?.slice(0, 60) || translate(chatCopy, 'emptyThreadTitle'),
            updatedLabel: relativeTime(c.last_at * 1000),
            recency: c.last_at * 1000 >= dayAgo ? ('today' as const) : ('earlier' as const),
            pinned: false,
            tag:
              c.last_status === 'failed'
                ? translate(chatCopy, 'threadLastFailed')
                : c.last_status === 'aborted'
                  ? translate(chatCopy, 'threadLastAborted')
                  : c.last_status === 'pending'
                    ? translate(chatCopy, 'threadLastPending')
                    : c.turn_count > 1
                      ? translate(chatCopy, 'turnCount', { n: c.turn_count })
                      : undefined,
          })),
        )
      })
      .catch(() => {})
    return () => {
      live = false
    }
  }, [reloadKey])
  return threads
}

interface TurnViewProps {
  turn: Turn
  onRetry: () => void
  onRun: () => void
  onRepair: () => void
  onWidenWindow: () => void
  onAqlChange: (next: string) => void
  onRowsChange: (n: number) => void
  onExplainResult: () => void
  onExplainDoc: (d: Record<string, unknown>) => void
  onInvestigateDoc: (d: Record<string, unknown>) => void
  onSendToTriage: () => void
  onSaveQuery: () => void
  onConsoleLink: () => void
  onFeedbackUp: () => void
  onFeedbackDownToggle: () => void
  onFeedbackDown: (comment: string, aql?: string) => void
  onDismissFeedbackError: () => void
}

function TurnView({
  turn, onRetry, onRun, onRepair, onWidenWindow, onAqlChange, onRowsChange,
  onExplainResult, onExplainDoc, onInvestigateDoc, onSendToTriage, onSaveQuery,
  onConsoleLink, onFeedbackUp, onFeedbackDownToggle, onFeedbackDown, onDismissFeedbackError,
}: TurnViewProps) {
  const [aqlOpen, setAqlOpen] = useState(false)
  const t = useT(chatCopy)
  const rows = turn.result?.rows ?? []
  const total = turn.result?.total ?? 0
  const aggregate = !!turn.result?.aggregate
  const empty = !!turn.result && rows.length === 0
  const aql = turn.gen?.aql ?? null

  return (
    <Frame
      dense
      spacing="sm"
      stacked
      className="flex w-full min-w-0 flex-col dark:border-white/15 [&_[data-slot=frame-panel-header]+[data-slot=frame-panel]]:rounded-t-none"
      aria-busy={turn.phase === 'generating' || turn.phase === 'executing' || undefined}
    >
      <FrameHeader className="flex-row flex-wrap items-center gap-2 py-2">
        <FrameTitle className="shrink-0 text-sm">
          {turn.cached ? t('replay') : phaseLabel(t, turn.phase)}
        </FrameTitle>
        <ChromeDot />
        <span className="min-w-0 truncate font-mono text-xs text-muted-foreground">{turn.source}</span>

        <div className="ms-auto flex items-center gap-2">
          {(turn.result || (turn.gen && !turn.cached && genCostText(turn.gen))) && (
            <span className="hidden items-center gap-1.5 text-xs text-muted-foreground tabular-nums sm:flex">
              {turn.result && (
                <span>
                  {aggregate
                    ? t('aggRows', { n: rows.length.toLocaleString(uiLocale()) })
                    : t('hitCount', { n: total.toLocaleString(uiLocale()) })}
                  {!aggregate && turn.result.truncated && t('truncatedNote', { shown: rows.length })}
                </span>
              )}
              {turn.result && typeof turn.result.took_ms === 'number' && (
                <>
                  <ChromeDot />
                  <span>{turn.result.took_ms} ms</span>
                </>
              )}
              {turn.gen && !turn.cached && genCostText(turn.gen) && (
                <>
                  {turn.result && <ChromeDot />}
                  <span className="font-mono" title={`${t('genCostTitle')}: ${genCostText(turn.gen)}`}>
                    {genCostText(turn.gen).replace(/ \(.*\)$/, '')}
                  </span>
                </>
              )}
            </span>
          )}
          {turn.gen && !turn.cached && (
            <Pill tone={confidenceTone(turn.gen.confidence)}>
              <span title={t('confidenceTitle')}>
                {t('confidence', { level: confidenceLabel(t, turn.gen.confidence) })}
              </span>
            </Pill>
          )}
          {aql && (
            <FeedbackButtons sent={turn.feedbackSent} onUp={onFeedbackUp} onDownClick={onFeedbackDownToggle} />
          )}
        </div>
      </FrameHeader>
      <FramePanel className="space-y-4 py-4 bg-card shadow-none!">
        {(turn.phase === 'generating' || turn.phase === 'executing') && (
          <GenerationProgress
            startedAt={turn.startedAt}
            writingAt={turn.writingAt}
            runningAt={turn.runningAt}
            thinking={turn.thinking}
            scope={turn.source}
          />
        )}

        {turn.gen?.explanation && (
          <p className="text-15 leading-relaxed text-foreground">{turn.gen.explanation}</p>
        )}

        {turn.cached && !turn.result && turn.gen?.aql && !turn.error && (
          <Button variant="outline" size="sm" onClick={onRun}>
            <HugeiconsIcon icon={PlayIcon} strokeWidth={2} className="size-3.5" />
            {t('runQuery')}
          </Button>
        )}

        {turn.error && (
          <TurnError
            message={turn.error}
            onRetry={onRetry}
            onRepair={turn.errorSource === 'execute' ? onRepair : undefined}
          />
        )}

        {turn.feedbackError && (
          <p className="inline-flex items-center gap-1.5 text-12 text-destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-3.5 shrink-0" />
            {turn.feedbackError}
            <button type="button" onClick={onDismissFeedbackError} className="ml-1 underline underline-offset-2 hover:opacity-80">
              {t('gotIt')}
            </button>
          </p>
        )}

        {turn.showNegFeedback && (
          <NegFeedbackForm onCancel={onFeedbackDownToggle} onSubmit={onFeedbackDown} />
        )}

        {turn.result && (
          <>
            <TimeWindowChip window={turn.gen?.time_window ?? turn.result.time_window ?? undefined} />

            {empty ? (
              <div className="space-y-2 rounded-xl bg-warning-subtle px-4 py-3">
                {/* 空结果给的是下一步（放宽时间窗），不是一段原因清单；其余几种原因
                    要人去 Console 核对，按钮做不了，放进问号。 */}
                <p className="flex items-center gap-1.5 text-13 leading-[1.6] text-warning">
                  <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-3.5 shrink-0" />
                  {t('emptyLead')}
                  <HintTip text={t('emptyHint')} />
                </p>
                <Button variant="outline" className="rounded-full" size="sm" onClick={onWidenWindow}>
                  <HugeiconsIcon icon={CalendarClockIcon} strokeWidth={2} className="size-3.5" />
                  {t('widenWindow')}
                </Button>
              </div>
            ) : (
              <>
                <ResultTable
                  response={turn.result}
                  prefKey={`aql:${turn.source}:${aggregate ? 'agg' : 'rows'}`}
                  onExplain={aggregate ? undefined : onExplainDoc}
                  onInvestigate={aggregate ? undefined : onInvestigateDoc}
                />
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button variant="outline" className="rounded-full" size="sm" onClick={onExplainResult}>
                    <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                    {t('explainResults')}
                  </Button>
                  {!aggregate && (
                    <Button variant="outline" className="rounded-full" size="sm" onClick={onSendToTriage}>
                      <HugeiconsIcon icon={ListChecksIcon} strokeWidth={2} className="size-3.5" />
                      {t('sendToTriage')}
                    </Button>
                  )}
                </div>
              </>
            )}
          </>
        )}
      </FramePanel>

      {(aql || turn.streamText) && (
        <FramePanel className="bg-muted/40 py-3 shadow-none!">
          <div className="space-y-3">
            <button
              type="button"
              onClick={() => setAqlOpen((v) => !v)}
              className="inline-flex items-center gap-1 text-12 text-muted-foreground transition-colors hover:text-foreground"
            >
              {aqlOpen ? (
                <HugeiconsIcon icon={ChevronDownIcon} strokeWidth={2} className="size-3.5" />
              ) : (
                <HugeiconsIcon icon={ChevronRightIcon} strokeWidth={2} className="size-3.5" />
              )}
              {t('showGeneratedQuery')}
              {turn.aqlEdited && (
                <span className="ml-1 inline-flex items-center gap-1 text-info">
                  <HugeiconsIcon icon={PencilIcon} strokeWidth={2} className="size-3" /> {t('handEdited')}
                </span>
              )}
            </button>

            {aqlOpen && (
              <div className="space-y-3">
                <AqlPreview
                  value={turn.result?.aql ?? aql}
                  streamingText={turn.streamText}
                  onChange={aql ? onAqlChange : undefined}
                />
                {aql && (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="outline" className="rounded-full" size="sm" onClick={onConsoleLink} disabled={turn.consoleLoading}>
                      {turn.consoleLoading ? (
                        <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />
                      ) : (
                        <HugeiconsIcon icon={ExternalLinkIcon} strokeWidth={2} className="size-3.5" />
                      )}
                      {t('openInConsole')}
                    </Button>
                    <Button variant="outline" className="rounded-full" size="sm" onClick={onSaveQuery}>
                      <HugeiconsIcon icon={Bookmark01Icon} strokeWidth={2} className="size-3.5" />
                      {t('saveAsQuery')}
                    </Button>
                    {!aggregate && (
                      <label className="inline-flex items-center gap-1.5 text-12 text-muted-foreground">
                        <span className="font-mono text-11 uppercase tracking-wide">{t('takeFirst')}</span>
                        <select
                          value={turn.rows}
                          onChange={(e) => onRowsChange(Number(e.target.value))}
                          className="cursor-pointer rounded-md bg-card px-1.5 py-1 text-12 text-foreground outline-none transition-shadow [box-shadow:var(--shadow-ring-light)] hover:[box-shadow:var(--shadow-ring)]"
                          title={t('sizeTitle')}
                        >
                          {[10, 50, 200, 1000].map((n) => (
                            <option key={n} value={n}>{n}</option>
                          ))}
                        </select>
                        <span>{t('unitRows')}</span>
                      </label>
                    )}
                  </div>
                )}
                {turn.consoleError && (
                  <p className="text-12 text-destructive">{t('errConsoleLink', { err: turn.consoleError })}</p>
                )}
              </div>
            )}
          </div>
        </FramePanel>
      )}
    </Frame>
  )
}

function ChromeDot() {
  return <span aria-hidden="true" className="size-1 shrink-0 rounded-full bg-muted-foreground/40" />
}

/* 实际生效的时间窗。只在用户选了范围时出现 —— 默认「全部时间」什么都不显示。 */
function TimeWindowChip({ window: w }: { window?: AppliedTimeWindow }) {
  const t = useT(chatCopy)
  if (!w || !w.mode) return null
  const label = rangeLabel(
    w.since ? { kind: 'custom', since: w.since, until: w.until ?? undefined } : ALL_TIME,
  )
  const suffix =
    w.mode === 'question_wins'
      ? `${w.question_text ? t('windowQuestionText', { text: w.question_text }) : ''}${t('windowSynced')}`
      : w.mode === 'replaced'
        ? t('windowReplaced')
        : w.mode === 'intersected'
          ? t('windowIntersected')
          : ''
  return (
    <span className="pill pill-gray">
      {label}
      {suffix}
    </span>
  )
}

function TurnError({ message, onRetry, onRepair }: { message: string; onRetry: () => void; onRepair?: () => void }) {
  const t = useT(chatCopy)
  const { hint } = classifyError(message)
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>
        <div className="flex flex-col items-start gap-2">
          <span>{message}</span>
          {hint && <span className="text-xs leading-relaxed text-muted-foreground">{hint}</span>}
          <div className="flex flex-wrap gap-2">
            <Button onClick={onRetry} variant="outline" size="sm">
              <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className="size-3.5" />
              {t('retry')}
            </Button>
            {onRepair && (
              <Button variant="outline" size="sm" onClick={onRepair}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {t('repairWithError')}
              </Button>
            )}
          </div>
        </div>
      </AlertDescription>
    </Alert>
  )
}

function FeedbackButtons({ sent, onUp, onDownClick }: { sent: 'up' | 'down' | null; onUp: () => void; onDownClick: () => void }) {
  const t = useT(chatCopy)
  const fbGate = useGate('write')
  const hintId = useId()
  if (sent === 'up') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-success-subtle px-2.5 py-1 text-11 font-medium text-success-foreground">
        <HugeiconsIcon icon={ThumbsUpIcon} strokeWidth={2} className="size-3" />
        {t('feedbackUpDone')}
      </span>
    )
  }
  if (sent === 'down') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-destructive-subtle px-2.5 py-1 text-11 font-medium text-destructive-foreground">
        <HugeiconsIcon icon={ThumbsDownIcon} strokeWidth={2} className="size-3" />
        {t('feedbackDownDone')}
      </span>
    )
  }
  return (
    <div className="flex items-center gap-1">
      <button
        type="button"
        aria-disabled={!fbGate.allowed || undefined}
        aria-describedby={fbGate.allowed ? undefined : hintId}
        onClick={fbGate.allowed ? onUp : undefined}
        className={cn('inline-flex size-7 items-center justify-center rounded-md', 'text-muted-foreground transition-colors', 'hover:bg-success-subtle hover:text-success-foreground')}
        title={fbGate.allowed ? t('feedbackUpTitle') : fbGate.reason}
      >
        <HugeiconsIcon icon={ThumbsUpIcon} strokeWidth={2} className="size-3.5" />
      </button>
      <button
        type="button"
        aria-disabled={!fbGate.allowed || undefined}
        aria-describedby={fbGate.allowed ? undefined : hintId}
        onClick={fbGate.allowed ? onDownClick : undefined}
        className={cn('inline-flex size-7 items-center justify-center rounded-md', 'text-muted-foreground transition-colors', 'hover:bg-destructive-subtle hover:text-destructive-foreground')}
        title={fbGate.allowed ? t('feedbackDownTitle') : fbGate.reason}
      >
        <HugeiconsIcon icon={ThumbsDownIcon} strokeWidth={2} className="size-3.5" />
      </button>
      {!fbGate.allowed && (
        <span id={hintId} className="sr-only">{fbGate.reason}</span>
      )}
    </div>
  )
}

function NegFeedbackForm({ onCancel, onSubmit }: { onCancel: () => void; onSubmit: (comment: string, suggestedAql?: string) => void }) {
  const t = useT(chatCopy)
  const c = useT(commonCopy)
  const [comment, setComment] = useState('')
  const [suggested, setSuggested] = useState('')
  const [aqlError, setAqlError] = useState<string | null>(null)

  function handleSubmit() {
    const s = suggested.trim()
    if (s && !/^select\b/i.test(s)) {
      setAqlError(t('errBadAql'))
      return
    }
    setAqlError(null)
    onSubmit(comment.trim(), s || undefined)
  }

  return (
    <div className={cn('space-y-3 rounded-xl bg-destructive-subtle px-4 py-3', '[box-shadow:0_0_0_1px_rgba(255,91,79,0.2)]')}>
      <div className="flex items-center gap-2">
        <HugeiconsIcon icon={ThumbsDownIcon} strokeWidth={2} className="size-3.5 text-destructive" />
        <span className="text-13 font-medium text-destructive-foreground">{t('negHeading')}</span>
      </div>
      <Textarea value={comment} onChange={(e) => setComment(e.target.value)} placeholder={t('negCommentPlaceholder')} className="min-h-[60px] text-13" />
      <Textarea
        value={suggested}
        onChange={(e) => {
          setSuggested(e.target.value)
          setAqlError(null)
        }}
        placeholder={t('negAqlPlaceholder')}
        className="min-h-[80px] font-mono text-12"
      />
      {aqlError ? <p className="text-12 text-destructive-foreground">{aqlError}</p> : null}
      <div className="flex items-center gap-2">
        <Button variant="default" size="sm" onClick={handleSubmit}>
          <HugeiconsIcon icon={SendIcon} strokeWidth={2} className="size-3" />
          {t('submitFeedback')}
        </Button>
        <Button variant="ghost" size="sm" onClick={onCancel}>{c('cancel')}</Button>
      </div>
    </div>
  )
}

function phaseLabel(t: Translate<ChatKey>, p: Phase): string {
  return { generating: t('phaseGenerating'), executing: t('phaseExecuting'), done: t('phaseDone'), error: t('phaseError') }[p]
}

function confidenceLabel(t: Translate<ChatKey>, c: 'low' | 'medium' | 'high'): string {
  return { low: t('confLow'), medium: t('confMedium'), high: t('confHigh') }[c]
}

function confidenceTone(c: 'low' | 'medium' | 'high') {
  if (c === 'high') return 'sev-info' as const
  if (c === 'medium') return 'gray' as const
  return 'sev-medium' as const
}

export default ChatPage
