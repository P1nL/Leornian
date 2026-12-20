import type { components } from '@/contracts/generated/api'
import { requestJson } from '@/shared/api/client'

type NativeUsage = components['schemas']['UsageStatistics']
type TokenFields = 'total_tokens' | 'prompt_tokens' | 'completion_tokens'
type AvailableTokens<T> = Omit<T, TokenFields> & { [Field in TokenFields]: number | null }
type UsageModel = AvailableTokens<NativeUsage['models'][number]>
type ChannelUsage = Partial<Omit<UsageModel, 'cache_read_input_tokens' | 'cache_creation_input_tokens'>> & {
  workspace_provider_id?: string | null
  service?: keyof typeof import('@/leornian/service-pricing').serviceNames
  quantities?: Record<string, number>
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
export type UsageStatistics = Omit<NativeUsage, 'totals' | 'models'> & {
  totals: AvailableTokens<NativeUsage['totals']>
  models: UsageModel[]
  channels?: ChannelUsage[]
  estimated_costs?: Record<string, number>
  unpriced_calls?: number
  missing_token_calls: number
  course_media: { imagegen: number; videogen: number; unknown: number; running: number } | null
}
export type UsageScope = 'all' | 'chat' | 'learning'
export type DailyUsage = components['schemas']['DailyUsage']

export async function fetchUsageStatistics(
  year: number,
  signal?: AbortSignal,
  scope: UsageScope = 'all'
): Promise<UsageStatistics> {
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  const query = new URLSearchParams({ year: String(year), timezone, scope })
  return requestJson<UsageStatistics>(`/leornian/workspace-usage?${query}`, { signal, scope: 'settings' })
}

export function usageYear(value: string | null, current: number): number {
  const year = Number(value)
  return Number.isInteger(year) && year >= 1970 && year <= current ? year : current
}

/** UTC calendar arithmetic avoids DST gaps; the API already bins in local time. */
export function activityCalendar(days: readonly DailyUsage[], year: number) {
  const byDate = new Map(days.map(day => [day.date, day]))
  const start = new Date(Date.UTC(year, 0, 1))
  const offset = (start.getUTCDay() + 6) % 7
  const dates: DailyUsage[] = []
  for (
    let day = new Date(start);
    day.getUTCFullYear() === year;
    day.setUTCDate(day.getUTCDate() + 1)
  ) {
    const date = day.toISOString().slice(0, 10)
    dates.push(
      byDate.get(date) ?? { date, total_tokens: 0, total_calls: 0, turns: 0, tracked_turns: 0 }
    )
  }
  const weeks: (DailyUsage | null)[][] = []
  for (let week = 0; week < Math.ceil((offset + dates.length) / 7); week++) {
    weeks.push(
      Array.from({ length: 7 }, (_, weekday) => dates[week * 7 + weekday - offset] ?? null)
    )
  }
  return { weeks, dates, offset }
}
