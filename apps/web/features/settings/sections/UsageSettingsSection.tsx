'use client'
import { translate } from "@/i18n/label";
import { LoadProgress } from "@/leornian/LoadProgress";

import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react'
import { useSettingsSectionAddress } from "@/leornian/settings-location";
import { useRouter, useSearchParams } from 'next/navigation'
import { useTranslation } from 'react-i18next'
import { SettingsPageHeader } from '@/components/settings/shared'
import { Button } from '@/shared/ui/Button'
import { useActiveWorkspaceId } from '@/hooks/useActiveWorkspaceId'
import { connectLearner, courseHost } from '@/leornian/course-host'
import { serviceNames, serviceQuantities } from '@/leornian/service-pricing'
import { fetchUsageStatistics, usageYear, type UsageScope, type UsageStatistics } from '@/lib/usage-statistics'
import UsageActivity from '../components/UsageActivity'
import { isApiError } from '@/shared/api/errors'

const usageScopes = [
  ['all', 'All'], ['chat', 'Chat'], ['learning', 'Learning'],
] as const

export default function UsageSettingsSection() {
  const { t, i18n } = useTranslation()
  const router = useRouter()
  const sectionAddress = useSettingsSectionAddress()
  const routeSearch = useSearchParams()
  const search = sectionAddress ? new URLSearchParams(sectionAddress.search) : routeSearch
  const currentYear = new Date().getFullYear()
  const year = usageYear(search.get('year'), currentYear)
  const workspace = useActiveWorkspaceId()
  const filter = search.get('scope')
  const scope: UsageScope = filter === 'chat' || filter === 'learning' ? filter : 'all'
  const target = JSON.stringify([workspace, year, scope])
  const [snapshot, setSnapshot] = useState<{
    key: string
    target: string
    data: UsageStatistics | null
    error: string | null
  } | null>(null)
  const [revision, setRevision] = useState(0)
  const requestKey = `${target}:${revision}`
  const data = snapshot?.target === target ? snapshot.data : null
  const loading = snapshot?.key !== requestKey
  const error = !loading && Boolean(snapshot?.error)
  useEffect(() => {
    const controller = new AbortController()
    connectLearner(courseHost(workspace))
      .then(() => {
        controller.signal.throwIfAborted()
        return fetchUsageStatistics(year, controller.signal, scope)
      })
      .then(value => {
        if (!controller.signal.aborted) setSnapshot({ key: requestKey, target, data: value, error: null })
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted)
          setSnapshot(previous => ({
            key: requestKey,
            target,
            data: previous?.target === target ? previous.data : null,
            error: failure instanceof Error
              ? `${failure.message}${isApiError(failure) && failure.status ? ` (HTTP ${failure.status})` : ''}`
              : 'Unable to load usage statistics.',
          }))
      })
    return () => controller.abort()
  }, [year, scope, workspace, requestKey, target])
  const changeYear = (next: number) => {
    const query = new URLSearchParams(search.toString())
    query.set('year', String(next))
    if (sectionAddress) sectionAddress.replaceSearch(query.toString())
    else router.push(`/settings/usage?${query}`, { scroll: false })
  }
  const changeScope = (next: UsageScope) => {
    if (next === scope) return
    const query = new URLSearchParams(search.toString())
    if (next === 'all') query.delete('scope')
    else query.set('scope', next)
    if (sectionAddress) sectionAddress.replaceSearch(query.toString())
    else router.push(query.size ? `/settings/usage?${query}` : '/settings/usage', { scroll: false })
  }
  const n = (value?: number | null) => (value == null ? '—' : value.toLocaleString(i18n.language))
  const percent = (value?: number | null) => (value == null ? '—' : `${(value * 100).toFixed(1)}%`)
  const visible = data?.year === year ? data : null
  const stats = visible?.totals
  const rows: UsageStatistics['channels'] = visible?.channels ?? visible?.models
  const models = rows?.filter(model => model.model) ?? []
  const zh = i18n.language.startsWith('zh')
  const costLabel = zh ? '估算费用' : translate('Estimated cost')
  const costs = (amounts?: Record<string, number>) => Object.entries(amounts ?? {})
    .map(([currency, amount]) => currency + ' ' + amount.toLocaleString(i18n.language, { maximumSignificantDigits: 7 }))
    .join(' · ') || '—'
  const unpriced = (calls: number) => zh ? n(calls) + ' 次未计价' : n(calls) + ' unpriced'
  const historical = visible?.models.filter(model => !model.model) ?? []
  const historicalTokens = historical.reduce<number | null>((sum, model) =>
    model.total_tokens == null ? sum : (sum ?? 0) + model.total_tokens, null)
  const media = visible?.course_media
  return (
    <div>
      <SettingsPageHeader
        title={t('Usage statistics')}
        description={t('Model usage across conversations, personalized learning, and background tasks.')}
      />
      <div className="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="inline-flex items-center gap-3 rounded-lg border border-[var(--border)] px-1 py-1">
          <button
            type="button"
            aria-label={t('Previous year')}
            disabled={year <= 1970}
            onClick={() => changeYear(year - 1)}
            className="rounded-md p-1.5 hover:bg-[var(--muted)] disabled:opacity-30"
          >
            <ChevronLeft size={15} />
          </button>
          <span className="min-w-12 text-center text-sm font-medium tabular-nums">{year}</span>
          <button
            type="button"
            aria-label={t('Next year')}
            disabled={year >= currentYear}
            onClick={() => changeYear(year + 1)}
            className="rounded-md p-1.5 hover:bg-[var(--muted)] disabled:opacity-30"
          >
            <ChevronRight size={15} />
          </button>
        </div>
        <div className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] p-1" role="group" aria-label={t('usage.scope')}>
          {usageScopes.map(([value, label]) => (
            <Button
              key={value}
              size="sm"
              variant="ghost"
              aria-pressed={scope === value}
              title={value === 'learning' ? t('usage.learningIncludes') : undefined}
              className={scope === value ? 'min-h-7 bg-muted text-foreground' : 'min-h-7'}
              onClick={() => changeScope(value)}
            >
              {t(label)}
            </Button>
          ))}
        </div>
        <button
          type="button"
          aria-label={t('Refresh usage')}
          disabled={loading}
          onClick={() => setRevision(value => value + 1)}
          className="ml-auto shrink-0 rounded-lg p-2 text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-40"
        >
          <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
        </button>
      </div>
      {error && (
        <div
          role="alert"
          className="mb-5 flex items-center justify-between rounded-lg bg-[var(--destructive)]/5 px-3 py-2 text-xs text-[var(--destructive)]"
        >
          <span>
            {t('Unable to load usage statistics.')}
            {snapshot?.error && <span className="mt-1 block break-words">{t(snapshot.error)}</span>}
          </span>
          <button
            type="button"
            onClick={() => setRevision(value => value + 1)}
            className="px-2 py-1 font-medium"
          >
            {t('Retry')}
          </button>
        </div>
      )}
      {loading && !visible && (
        <LoadProgress label={t('Loading usage…')} />
      )}
      {visible && (
        <div className="space-y-6" aria-busy={loading}>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4">
            {[
              [t('Total tokens'), visible.tracked_turns ? n(stats?.total_tokens) : '—'],
              [t('Input tokens'), visible.tracked_turns ? n(stats?.prompt_tokens) : '—'],
              [t('Output tokens'), visible.tracked_turns ? n(stats?.completion_tokens) : '—'],
              [t('Cache hit rate'), percent(stats?.cache_hit_rate)],
            ].map(([label, value]) => (
              <div key={label}>
                <dt className="mb-1.5 text-xs text-[var(--muted-foreground)]">{label}</dt>
                <dd className="text-xl font-semibold tracking-tight tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          {visible.channels && (
            <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>{costLabel} <strong className="ml-1 text-sm text-foreground tabular-nums">{costs(visible.estimated_costs)}</strong></span>
              {!!visible.unpriced_calls && <span>{unpriced(visible.unpriced_calls)}</span>}
            </div>
          )}
          {visible.missing_token_calls > 0 && (
            <p className="text-xs text-muted-foreground">
              {t('usage.incompleteTokens', { count: visible.missing_token_calls })}
            </p>
          )}
          <UsageActivity
            key={target}
            days={visible.days}
            year={year}
            activeDays={visible.active_days}
            turns={visible.turns}
          />
          <section aria-label={t('Usage by model')}>
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-sm font-medium">{zh ? '渠道、服务与模型用量' : translate('Usage by channel, service and model')}</h2>
              <span className="text-xs text-[var(--muted-foreground)]">
                {t('{{calls}} LLM calls · {{sessions}} sessions', {
                  calls: n(stats?.total_calls),
                  sessions: n(visible.sessions),
                })}
              </span>
            </div>
            {models.length ? (
              <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
                <table className="w-full min-w-[900px] text-xs tabular-nums">
                  <thead>
                    <tr className="border-b border-[var(--border)] bg-[var(--muted)]/40 text-[11px] text-[var(--muted-foreground)]">
                      {[
                        t('Model'),
                        t('Total tokens'),
                        t('Input tokens'),
                        t('Output tokens'),
                        zh ? '缓存读取 / 写入' : translate('Cache read / write'),
                        t('Cache hit rate'),
                        costLabel,
                        t('LLM calls'),
                        t('TTFT'),
                        t('TPS'),
                      ].map((label, index) => (
                        <th
                          key={label}
                          scope="col"
                          className={`px-3 py-3 font-medium ${index ? 'text-right' : 'text-left'}`}
                        >
                          {label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {models.map(model => (
                      <tr
                        key={JSON.stringify([model.workspace_provider_id, model.service, model.protocol, model.provider, model.model])}
                        className="border-b border-[var(--border)]/60 last:border-0 hover:bg-[var(--muted)]/30"
                      >
                        <th
                          scope="row"
                          className="max-w-[220px] break-words px-3 py-3 text-left font-medium"
                        >
                          <span className="block">{model.model}</span>
                          <span className="mt-1 block text-[11px] font-normal text-muted-foreground" title={model.workspace_provider_id ?? undefined}>
                            {model.workspace_provider_name || model.workspace_provider_id || (zh ? '渠道未记录' : translate('Unattributed'))}
                            {(model.protocol || model.provider) && ' · ' + (model.protocol || model.provider)}
                          </span>
                          <span className="mt-1 block text-[11px] font-normal text-muted-foreground">
                            {[serviceNames[model.service ?? 'llm']?.[zh ? 0 : 1], serviceQuantities(model.quantities, zh)].filter(Boolean).join(' · ')}
                          </span>
                        </th>
                        <td className="px-3 py-3 text-right font-medium">
                          {n(model.total_tokens)}
                        </td>
                        <td className="px-3 py-3 text-right">{n(model.prompt_tokens)}</td>
                        <td className="px-3 py-3 text-right">{n(model.completion_tokens)}</td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {n(model.cache_read_input_tokens)} / {n(model.cache_creation_input_tokens)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {percent(model.cache_hit_rate)}
                          {(model.cache_reported_calls ?? 0) < (model.total_calls ?? 0) && (
                            <span className="mt-1 block text-[11px] text-muted-foreground">
                              {zh ? '已报告 ' : translate('Reported ')}{n(model.cache_reported_calls)}/{n(model.total_calls)}
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {costs(model.estimated_costs)}
                          {!!model.unpriced_calls && <span className="mt-1 block text-[11px] text-muted-foreground">{unpriced(model.unpriced_calls)}</span>}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {n(model.total_calls)}
                          {!!model.unknown_result_calls && <span className="mt-1 block text-muted-foreground">{zh ? '结果未知 ' : translate('Unknown ')}{n(model.unknown_result_calls)}</span>}
                          {!!model.pending_calls && <span className="mt-1 block text-muted-foreground">{zh ? '进行中 ' : translate('Pending ')}{n(model.pending_calls)}</span>}
                          {!!model.missing_token_calls && <span className="mt-1 block text-muted-foreground">{zh ? '用量不全 ' : translate('Incomplete ')}{n(model.missing_token_calls)}</span>}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {model.ttft_seconds == null
                            ? '—'
                            : t('{{value}} s', { value: model.ttft_seconds.toFixed(2) })}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {model.tokens_per_second == null
                            ? '—'
                            : t('{{value}} tok/s', { value: model.tokens_per_second.toFixed(1) })}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-[var(--border)] px-5 py-10 text-center text-sm text-[var(--muted-foreground)]">
                {t('No recorded model usage for this year.')}
              </div>
            )}
            {historical.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
                <span>{t('Historical usage without recoverable model details')}</span>
                <span className="tabular-nums">{n(historicalTokens)} tokens</span>
              </div>
            )}
          </section>
          {media && media.imagegen + media.videogen > 0 && (
            <section className="flex flex-wrap items-baseline justify-between gap-2 rounded-xl border border-[var(--border)] px-3 py-3">
              <h2 className="text-sm font-medium">{t('usage.courseMedia')}</h2>
              <p className="text-xs text-muted-foreground">
                {t('usage.mediaCounts', { images: n(media.imagegen), videos: n(media.videogen), unknown: n(media.unknown), running: n(media.running) })}
              </p>
            </section>
          )}
        </div>
      )}
    </div>
  )
}
