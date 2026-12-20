'use client'

import { useTranslation } from 'react-i18next'
import type { ApiFormat } from '@/lib/model-catalog-types'
import { selectClass } from './shared'
export { AddProviderPanel } from './ProviderPresets'
const PROTOCOLS = {
  openai_chat: 'OpenAI Chat Completions',
  openai_responses: 'OpenAI Responses',
  anthropic: 'Anthropic Messages',
} as const
export function ProviderProtocol({
  value,
  onChange,
  formats,
}: {
  value: ApiFormat
  onChange: (value: ApiFormat) => void
  formats?: readonly string[]
}) {
  const { t } = useTranslation()
  return (
    <label className="block space-y-1.5 text-[13px] font-medium">
      <span>{t('settings.providerServices.protocol')}</span>
      <select
        className={selectClass}
        value={value}
        onChange={e => onChange(e.target.value as ApiFormat)}
      >
        {(!formats || formats.includes('auto')) && <option value="auto">{t('Auto')}</option>}
        {Object.entries(PROTOCOLS).filter(([key]) => !formats || formats.includes(key)).map(([key, label]) => (
          <option key={key} value={key}>
            {t(label)}
          </option>
        ))}
      </select>
    </label>
  )
}
