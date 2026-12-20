"use client";

import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import { inputClass, selectClass, subPanelClass } from "@/components/settings/shared";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { providerRegistry, type ProviderSource } from "@/lib/provider-registry";
import { priceUnits, serviceUnits, type PricedService, type ServiceRate } from "./service-pricing";

type Props = { source: ProviderSource; service: string; model: string };

export function ServicePricing({ source, service, model }: Props) {
  const { i18n } = useTranslation();
  const { mutateCatalog } = useSettings();
  if (!Object.hasOwn(serviceUnits, service) || (service !== "search" && !model.trim())) return null;
  const kind = service as PricedService;
  const zh = i18n.language.startsWith("zh");
  const units = serviceUnits[kind];
  const key = service === "search" ? "" : model.trim();
  const rate: ServiceRate = source.source.service_rates?.[kind]?.[key] ?? {
    currency: zh ? "CNY" : "USD", unit: units[0],
  };
  const valid = /^[A-Z]{3}$/.test(rate.currency);
  function change(fields: Partial<ServiceRate>) {
    mutateCatalog(next => {
      const row = providerRegistry(next).find(item => item.id === source.id)?.source;
      if (!row) return;
      const rates = row.service_rates ??= {};
      const current = rates[kind]?.[key] ?? rate;
      rates[kind] = { ...rates[kind], [key]: { ...current, ...fields } };
    });
  }
  return <details className={`group col-span-full min-w-0 text-[13px] ${subPanelClass}`}>
    <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 rounded-xl p-4 [&::-webkit-details-marker]:hidden">
      <ChevronDown size={15} aria-hidden className="-rotate-90 text-muted-foreground transition-transform group-open:rotate-0 motion-reduce:transition-none" />
      <span className="font-medium">{zh ? "服务计价" : "Service pricing"}</span>
      <span className="ms-auto text-xs text-muted-foreground">
        {rate.price == null || !valid ? (zh ? "未计价" : "Unpriced")
          : `${rate.currency} ${rate.price} / ${priceUnits[rate.unit][zh ? 0 : 1]}`}
      </span>
    </summary>
    <div className="grid grid-cols-2 items-end gap-3 border-t border-border/60 p-4 sm:grid-cols-[1fr_2fr_1fr]">
      <label className="min-w-0 space-y-1.5">
        <span className="block font-medium">{zh ? "币种" : "Currency"}</span>
        <input className={`${inputClass} uppercase`} aria-invalid={!valid} autoComplete="off"
          value={rate.currency} maxLength={3} pattern="[A-Z]{3}"
          onChange={event => change({ currency: event.target.value.toUpperCase() })} />
      </label>
      <label className="min-w-0 space-y-1.5">
        <span className="block font-medium">{zh ? "计价单位" : "Billing unit"}</span>
        <select className={selectClass} value={rate.unit}
          onChange={event => change({ unit: event.target.value as ServiceRate["unit"], price: undefined })}>
          {units.map(unit => <option key={unit} value={unit}>{priceUnits[unit][zh ? 0 : 1]}</option>)}
        </select>
      </label>
      <label className="col-span-2 min-w-0 space-y-1.5 sm:col-span-1">
        <span className="block font-medium">{zh ? "单价" : "Price"}</span>
        <input className={inputClass} type="number" inputMode="decimal" step="any" min="0"
          value={rate.price ?? ""} placeholder="—" onChange={event => {
            const input = event.target;
            if (input.validity.valid) change({ price: input.value ? input.valueAsNumber : undefined });
          }} />
      </label>
      <p className="col-span-full text-xs text-muted-foreground">
        {!valid ? (zh ? "请填写三位币种代码，如 CNY 或 USD。" : "Enter a three-letter currency code such as CNY or USD.")
          : zh ? "单价用于估算新调用的费用。留空或缺少对应用量时显示未计价。"
            : "New calls use this price. Calls with no price or missing usage stay unpriced."}
      </p>
    </div>
  </details>;
}
