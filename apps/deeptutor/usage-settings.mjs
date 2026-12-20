export const usageSettingsPath = "features/settings/sections/UsageSettingsSection.tsx";
export const previousUsageSettings = [
  ["import UsageActivity", "import { CourseUsagePanel } from '@/leornian/CourseSettings'\nimport UsageActivity"],
  ["      {error && (", '      <CourseUsagePanel year={year} revision={revision} />\n      <h2 className="mt-8 mb-4 text-base font-semibold">DeepTutor</h2>\n      {error && ('],
];

export const usageSettingsPatches = {
  "lib/usage-statistics.ts": [
    ["export type UsageStatistics = components['schemas']['UsageStatistics']", `type NativeUsage = components['schemas']['UsageStatistics']
type TokenFields = 'total_tokens' | 'prompt_tokens' | 'completion_tokens'
type AvailableTokens<T> = Omit<T, TokenFields> & { [Field in TokenFields]: number | null }
export type UsageStatistics = Omit<NativeUsage, 'totals' | 'models'> & {
  totals: AvailableTokens<NativeUsage['totals']>
  models: AvailableTokens<NativeUsage['models'][number]>[]
  missing_token_calls: number
  course_media: { imagegen: number; videogen: number; unknown: number; running: number } | null
}
export type UsageScope = 'all' | 'chat' | 'learning'`],
    ["  signal?: AbortSignal", "  signal?: AbortSignal,\n  scope: UsageScope = 'all'"],
    ["{ year: String(year), timezone }", "{ year: String(year), timezone, scope }"],
    ["`/api/settings/usage?${query}`", "`/leornian/workspace-usage?${query}`"],
  ],
  [usageSettingsPath]: [
    ["import { fetchUsageStatistics, usageYear, type UsageStatistics }", `import { Button } from '@/shared/ui/Button'
import { useActiveWorkspaceId } from '@/hooks/useActiveWorkspaceId'
import { connectLearner, courseHost } from '@/leornian/course-host'
import { fetchUsageStatistics, usageYear, type UsageScope, type UsageStatistics }`],
    ["export default function UsageSettingsSection()", `const usageScopes = [
  ['all', 'All'], ['chat', 'Chat'], ['learning', 'Learning'],
] as const

export default function UsageSettingsSection()`],
    ["  const [snapshot, setSnapshot]", `  const workspace = useActiveWorkspaceId()
  const filter = search.get('scope')
  const scope: UsageScope = filter === 'chat' || filter === 'learning' ? filter : 'all'
  const target = JSON.stringify([workspace, year, scope])
  const [snapshot, setSnapshot]`],
    ["    key: string", "    key: string\n    target: string"],
    ["  const requestKey = `${year}:${revision}`\n  const data = snapshot?.data",
      "  const requestKey = `${target}:${revision}`\n  const data = snapshot?.target === target ? snapshot.data : null"],
    ["    fetchUsageStatistics(year, controller.signal)", `    connectLearner(courseHost(workspace))
      .then(() => {
        controller.signal.throwIfAborted()
        return fetchUsageStatistics(year, controller.signal, scope)
      })`],
    ["{ key: requestKey, data: value, error: null }", "{ key: requestKey, target, data: value, error: null }"],
    ["            data: previous?.data ?? null,", "            target,\n            data: previous?.target === target ? previous.data : null,"],
    ["  }, [year, requestKey])", "  }, [year, scope, workspace, requestKey, target])"],
    ["  const n = (value?", `  const changeScope = (next: UsageScope) => {
    if (next === scope) return
    const query = new URLSearchParams(search.toString())
    if (next === 'all') query.delete('scope')
    else query.set('scope', next)
    router.push(query.size ? \`/settings/usage?\${query}\` : '/settings/usage', { scroll: false })
  }
  const n = (value?`],
    ["  return (\n    <div>\n      <SettingsPageHeader", `  const historicalTokens = historical.reduce<number | null>((sum, model) =>
    model.total_tokens == null ? sum : (sum ?? 0) + model.total_tokens, null)
  const media = visible?.course_media
  return (
    <div>
      <SettingsPageHeader`],
    ['<div className="mb-6 flex items-center justify-between gap-3">', '<div className="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2">'],
    ['        <button\n          type="button"\n          aria-label={t(\'Refresh usage\')}', `        <div className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] p-1" role="group" aria-label={t('usage.scope')}>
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
          aria-label={t('Refresh usage')}`],
    ['className="rounded-lg p-2 text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-40"',
      'className="ml-auto shrink-0 rounded-lg p-2 text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-40"'],
    ["          <UsageActivity\n            key={year}", `          {visible.missing_token_calls > 0 && (
            <p className="text-xs text-muted-foreground">
              {t('usage.incompleteTokens', { count: visible.missing_token_calls })}
            </p>
          )}
          <UsageActivity
            key={target}`],
    ["{n(historical.reduce((sum, model) => sum + model.total_tokens, 0))} tokens",
      "{n(historicalTokens)} tokens"],
    ["          </section>\n        </div>", `          </section>
          {media && media.imagegen + media.videogen > 0 && (
            <section className="flex flex-wrap items-baseline justify-between gap-2 rounded-xl border border-[var(--border)] px-3 py-3">
              <h2 className="text-sm font-medium">{t('usage.courseMedia')}</h2>
              <p className="text-xs text-muted-foreground">
                {t('usage.mediaCounts', { images: n(media.imagegen), videos: n(media.videogen), unknown: n(media.unknown), running: n(media.running) })}
              </p>
            </section>
          )}
        </div>`],
  ],
  "tests/usage-statistics.spec.tsx": [
    ["vi.mock('next/navigation'", `vi.mock('@/leornian/course-host', () => ({
  connectLearner: async () => 'local-learner',
  courseHost: (workspace: string) => ({ workspace }),
}))
vi.mock('next/navigation'`],
    ["updated_at: 1709164800}", "updated_at: 1709164800, missing_token_calls: 0, course_media: null}"],
    ["  mocks.search = 'year=2023'", "  await waitFor(() => expect(mocks.fetch).toHaveBeenCalledWith(2024, expect.any(AbortSignal), 'all'))\n  mocks.search = 'year=2023'"],
    ["it('shows recovered model rows", `it('shares one view for all scopes and preserves the year when switching', async () => {
  mocks.fetch.mockResolvedValueOnce(data).mockResolvedValue({
    ...data, models: [{ ...totals, provider: 'test', model: 'note-model' }],
  })
  const view = render(<UsageSettingsSection />)
  expect(await screen.findByText('glm-test')).toBeVisible()
  expect(screen.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'true')
  fireEvent.click(screen.getByRole('button', { name: 'Learning' }))
  expect(mocks.push).toHaveBeenCalledWith('/settings/usage?year=2024&scope=learning', { scroll: false })
  mocks.search = 'year=2024&scope=learning'
  view.rerender(<UsageSettingsSection />)
  expect(screen.queryByText('glm-test')).not.toBeInTheDocument()
  await waitFor(() => expect(mocks.fetch).toHaveBeenCalledWith(2024, expect.any(AbortSignal), 'learning'))
  expect(await screen.findByText('note-model')).toBeVisible()
})

it('shows recovered model rows`],
  ],
};

export const usageChannelPatches = {
  "lib/usage-statistics.ts": [
    ["export type UsageStatistics =", `type UsageModel = AvailableTokens<NativeUsage['models'][number]>
type ChannelUsage = Partial<Omit<UsageModel, 'cache_read_input_tokens' | 'cache_creation_input_tokens'>> & {
  workspace_provider_id?: string | null
  workspace_provider_name?: string | null
  protocol?: string | null
  cache_read_input_tokens?: number | null
  cache_creation_input_tokens?: number | null
  estimated_costs?: Record<string, number>
  unpriced_calls?: number
  missing_token_calls?: number | null
  unknown_result_calls?: number | null
  pending_calls?: number | null
}
export type UsageStatistics =`],
    ["  models: AvailableTokens<NativeUsage['models'][number]>[]", `  models: UsageModel[]
  channels?: ChannelUsage[]
  estimated_costs?: Record<string, number>
  unpriced_calls?: number`],
  ],
  [usageSettingsPath]: [
    ["  const models = visible?.models.filter(model => model.model) ?? []", `  const rows: UsageStatistics['channels'] = visible?.channels ?? visible?.models
  const models = rows?.filter(model => model.model) ?? []
  const zh = i18n.language.startsWith('zh')
  const costLabel = zh ? '估算费用' : 'Estimated cost'
  const costs = (amounts?: Record<string, number>) => Object.entries(amounts ?? {})
    .map(([currency, amount]) => currency + ' ' + amount.toLocaleString(i18n.language, { maximumSignificantDigits: 7 }))
    .join(' · ') || '—'
  const unpriced = (calls: number) => zh ? n(calls) + ' 次未计价' : n(calls) + ' unpriced'`],
    ["          {visible.missing_token_calls > 0", `          {visible.channels && (
            <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>{costLabel} <strong className="ml-1 text-sm text-foreground tabular-nums">{costs(visible.estimated_costs)}</strong></span>
              {!!visible.unpriced_calls && <span>{unpriced(visible.unpriced_calls)}</span>}
            </div>
          )}
          {visible.missing_token_calls > 0`],
    ["<h2 className=\"text-sm font-medium\">{t('Usage by model')}</h2>", `<h2 className="text-sm font-medium">{zh ? '渠道与模型用量' : 'Usage by channel and model'}</h2>`],
    ["min-w-[720px]", "min-w-[900px]"],
    ["                        t('Cache hit rate'),", `                        zh ? '缓存读取 / 写入' : 'Cache read / write',
                        t('Cache hit rate'),
                        costLabel,`],
    ["key={JSON.stringify([model.provider, model.model])}", "key={JSON.stringify([model.workspace_provider_id, model.protocol, model.provider, model.model])}"],
    [`                          {model.provider && (
                            <span className="mt-1 block text-[10px] font-normal text-[var(--muted-foreground)]">
                              {model.provider}
                            </span>
                          )}`, `                          <span className="mt-1 block text-[11px] font-normal text-muted-foreground" title={model.workspace_provider_id ?? undefined}>
                            {model.workspace_provider_name || model.workspace_provider_id || (zh ? '渠道未记录' : 'Unattributed')}
                            {(model.protocol || model.provider) && ' · ' + (model.protocol || model.provider)}
                          </span>`],
    [`                        <td className="px-3 py-3 text-right">{percent(model.cache_hit_rate)}</td>
                        <td className="px-3 py-3 text-right">{n(model.total_calls)}</td>`, `                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {n(model.cache_read_input_tokens)} / {n(model.cache_creation_input_tokens)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {percent(model.cache_hit_rate)}
                          {(model.cache_reported_calls ?? 0) < (model.total_calls ?? 0) && (
                            <span className="mt-1 block text-[11px] text-muted-foreground">
                              {zh ? '已报告 ' : 'Reported '}{n(model.cache_reported_calls)}/{n(model.total_calls)}
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {costs(model.estimated_costs)}
                          {!!model.unpriced_calls && <span className="mt-1 block text-[11px] text-muted-foreground">{unpriced(model.unpriced_calls)}</span>}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          {n(model.total_calls)}
                          {!!model.unknown_result_calls && <span className="mt-1 block text-muted-foreground">{zh ? '结果未知 ' : 'Unknown '}{n(model.unknown_result_calls)}</span>}
                          {!!model.pending_calls && <span className="mt-1 block text-muted-foreground">{zh ? '进行中 ' : 'Pending '}{n(model.pending_calls)}</span>}
                          {!!model.missing_token_calls && <span className="mt-1 block text-muted-foreground">{zh ? '用量不全 ' : 'Incomplete '}{n(model.missing_token_calls)}</span>}
                        </td>`],
  ],
  "tests/usage-statistics.spec.tsx": [
    ["it('shows recovered model rows", `it('shows distinct receipt channels, missing prices and zero cache reads', async () => {
  mocks.fetch.mockResolvedValue({
    ...data, estimated_costs: { CNY: .00012, USD: .05 }, unpriced_calls: 1,
    channels: [
      { ...data.models[0], workspace_provider_id: 'a', workspace_provider_name: 'School', protocol: 'openai_responses',
        estimated_costs: { CNY: .00012 }, cache_read_input_tokens: 0, cache_creation_input_tokens: null },
      { ...data.models[0], workspace_provider_id: 'b', workspace_provider_name: 'Personal', protocol: 'openai_responses',
        unpriced_calls: 1, unknown_result_calls: 1, cache_read_input_tokens: null, cache_creation_input_tokens: null },
    ],
  })
  render(<UsageSettingsSection />)
  expect(await screen.findByText('School · openai_responses')).toBeVisible()
  expect(screen.getByText('Personal · openai_responses')).toBeVisible()
  expect(screen.getAllByText('glm-test')).toHaveLength(2)
  expect(screen.getByText('CNY 0.00012 · USD 0.05')).toBeVisible()
  expect(screen.getByText('Unknown 1')).toBeVisible()
  expect(screen.getAllByText('1 unpriced')).toHaveLength(2)
  expect(screen.getByText('0 / —')).toBeVisible()
  expect(screen.getByText('— / —')).toBeVisible()
})

it('shows recovered model rows`],
  ],
};

export const serviceUsagePatches = {
  "lib/usage-statistics.ts": [
    ["  workspace_provider_id?: string | null", `$&
  service?: keyof typeof import('@/leornian/service-pricing').serviceNames
  quantities?: Record<string, number>`],
  ],
  [usageSettingsPath]: [
    ["import { fetchUsageStatistics,", `import { serviceNames, serviceQuantities } from '@/leornian/service-pricing'
import { fetchUsageStatistics,`],
    ["'渠道与模型用量' : 'Usage by channel and model'", "'渠道、服务与模型用量' : 'Usage by channel, service and model'"],
    ["[model.workspace_provider_id, model.protocol,", "[model.workspace_provider_id, model.service, model.protocol,"],
    [`{(model.protocol || model.provider) && ' · ' + (model.protocol || model.provider)}
                          </span>`, `$&
                          <span className="mt-1 block text-[11px] font-normal text-muted-foreground">
                            {[serviceNames[model.service ?? 'llm']?.[zh ? 0 : 1], serviceQuantities(model.quantities, zh)].filter(Boolean).join(' · ')}
                          </span>`],
  ],
};
