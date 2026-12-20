'use client'

import { translate } from "@/i18n/label";
import { RotateCcw } from "lucide-react";
import { useSettingsSectionAddress } from "@/leornian/settings-location";
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Tooltip from '@/shared/ui/Tooltip'
import { useSettings, type ServiceName } from '@/features/settings/store/SettingsStore'
import type { ProviderServiceOverrides } from '@/lib/model-catalog-types'
import { formatProviderLabel } from '@/lib/provider-branding'
import {
  PROVIDER_SERVICES,
  SERVICE_TITLES,
  providerAdapter,
  providerServiceSupport,
  type ProviderSource,
} from '@/lib/provider-registry'
import { CourseMaterialServices, isCourseService, type CourseService } from '@/leornian/ProviderCourseService'
import { selectClass } from './shared'
import { RegistryField } from './RegistryControls'

export function ProviderServices({
  source,
  onSelectModels,
  onChange,
}: {
  source: ProviderSource
  onSelectModels: (ids?: string[]) => void
  onChange: (value: ProviderServiceOverrides) => void
}) {
  const { t, i18n } = useTranslation()
  const uiLanguage = i18n?.resolvedLanguage ?? i18n?.language ?? 'en'
  const { providers, connectionTargets } = useSettings()
  const sectionAddress = useSettingsSectionAddress();
  const [course, setCourse] = useState<CourseService | null>(null)
  useEffect(() => {
    const params = new URLSearchParams(sectionAddress?.search ?? window.location.search), service = params.get('courseService')
    if (params.get('provider') === source.id && isCourseService(service)) setCourse(service)
  }, [source.id])
  const overrides = source.source.service_overrides ?? {}
  function patch(service: ServiceName, value: object) {
    onChange({ ...overrides, [service]: { ...overrides[service], ...value } })
  }
  return (
    <section
      aria-label={t('settings.providerServices.title')}
      className="space-y-3 border-t border-[var(--border)] pt-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-medium">{uiLanguage.startsWith("zh") ? "服务能力" : translate("Service capabilities")}</h4>
        <Tooltip label={t('settings.providerServices.reset')}>
        <button type="button" aria-label={t('settings.providerServices.reset')}
          className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-40"
          disabled={!Object.keys(overrides).length && !source.source.discovery?.service_model_ids}
          onClick={() => {
            if (source.source.discovery?.service_model_ids) onSelectModels(undefined)
            onChange({})
          }}>
          <RotateCcw size={16} aria-hidden />
        </button></Tooltip>
      </div>
      <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
        {uiLanguage.startsWith("zh")
          ? "勾选模型后自动识别服务。可在此停用服务或调整接入方式。"
          : translate("Detect services from the selected models and built-in adapters. Manual choices below take priority.")}
      </p>
      <div className="grid gap-2.5 sm:grid-cols-2">
        {PROVIDER_SERVICES.map(service => {
          const support = providerServiceSupport(source, service, connectionTargets, providers)
          const adapter = providerAdapter(source, service, connectionTargets, providers)
          const options = (providers[service] ?? []).filter(
            p => p.value !== 'none' && p.status !== 'deprecated'
          )
          const defaultBinding = options.some(p => p.value === adapter.binding)
            ? adapter.binding
            : service === 'search'
              ? options[0]?.value
              : 'custom'
          const binding = overrides[service]?.binding || defaultBinding || ''
          return (
            <div
              key={service}
              className={`min-w-0 rounded-xl border p-3.5 transition-colors ${support.enabled ? "border-[color-mix(in_srgb,var(--primary)_22%,var(--border))] bg-[color-mix(in_srgb,var(--primary)_3%,var(--background))]" : "border-[color-mix(in_srgb,var(--border)_70%,transparent)]"}`}
            >
              <label className="flex cursor-pointer items-start gap-3 text-[13px] leading-5">
                <input
                  type="checkbox"
                  className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  checked={support.enabled}
                  onChange={e =>
                    patch(service, {
                      enabled: e.target.checked,
                      ...(e.target.checked ? { binding } : {}),
                    })
                  }
                />
                <span>
                  <span className="block font-medium">{t(SERVICE_TITLES[service])}</span>
                  <span className="mt-1 block text-[12px] text-[var(--muted-foreground)]">
                    {t(`settings.providerServices.evidence.${support.evidence}`)}
                  </span>
                </span>
              </label>
              {support.enabled && service !== 'llm' && (
                <details className="mt-3 border-t border-[color-mix(in_srgb,var(--border)_65%,transparent)] pt-3 text-[13px]">
                  <summary className="cursor-pointer text-[var(--muted-foreground)]">
                    {t('settings.providerServices.connection')}
                  </summary>
                  <div className="mt-3 space-y-3">
                    <label className="block space-y-1.5">
                      <span>{t('settings.providerServices.adapter')}</span>
                      <select
                        className={selectClass}
                        value={binding}
                        onChange={e => patch(service, { enabled: true, binding: e.target.value })}
                      >
                        {!options.some(p => p.value === binding) && (
                          <option value={binding}>{binding || t('Choose a provider')}</option>
                        )}
                        {options.map(option => (
                          <option key={option.value} value={option.value}>
                            {formatProviderLabel(option.value, option.label, uiLanguage)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <RegistryField
                      label={t('settings.providerServices.url')}
                      commitOnBlur
                      value={overrides[service]?.base_url ?? ''}
                      placeholder={t('settings.providerServices.inheritUrl')}
                      onChange={base_url => patch(service, { enabled: true, binding, base_url })}
                    />
                    {service === 'search' && (
                      <p className="leading-relaxed text-[var(--muted-foreground)]">
                        {t('settings.providerServices.searchProtocol')}
                      </p>
                    )}
                    {service === 'videogen' && (
                      <p className="leading-relaxed text-[var(--muted-foreground)]">
                        {t('settings.serviceConfig.video')}
                      </p>
                    )}
                  </div>
                </details>
              )}
            </div>
          )
        })}
        <CourseMaterialServices source={source} open={course} onChange={onChange}
          toggle={service => setCourse(current => current === service ? null : service)} />
      </div>
    </section>
  )
}
