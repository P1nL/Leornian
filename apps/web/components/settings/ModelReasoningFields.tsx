import { translate } from "@/i18n/label";
import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { CatalogModel } from "@/lib/model-catalog-types";
import { reasoningEffortOptions } from "@/lib/reasoning-effort";
import { inputClass, selectClass, subPanelClass } from "./shared";

type Props = {
  binding: string;
  model: CatalogModel;
  course: boolean;
  variant?: "base" | "course" | "all";
  supportedLevels?: string[];
  disabled?: boolean;
  update: (field: keyof CatalogModel, value: unknown) => void;
};

export function modelEfforts(binding: string, model: CatalogModel, supportedLevels?: string[]) {
  if (!model.model.trim()) return [];
  const declared = model.codex_supported_reasoning_levels ?? supportedLevels;
  if (declared) return declared;
  if (model.capabilities?.reasoning === false) return [];
  return reasoningEffortOptions(binding, model.model, "", model.capabilities?.reasoning)
    .map(option => option.value).filter(Boolean);
}

function CourseRates({ model, update, zh }: Pick<Props, "model" | "update"> & { zh: boolean }) {
  const rates = model.course_token_rates ?? { currency: zh ? "CNY" : "USD" };
  const fields = [
    ["input", zh ? "普通输入" : translate("Input")],
    ["output", zh ? "输出" : translate("Output")],
    ["read", zh ? "缓存读取" : translate("Cache read")],
    ["write", zh ? "缓存写入" : translate("Cache write")],
  ] as const;
  const incomplete = rates.input == null || rates.output == null;
  const validCurrency = /^[A-Z]{3}$/.test(rates.currency);
  return <details className={`group col-span-full min-w-0 text-[13px] ${subPanelClass}`}>
    <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 rounded-xl p-4 [&::-webkit-details-marker]:hidden">
      <ChevronDown size={15} aria-hidden className="-rotate-90 text-muted-foreground transition-transform group-open:rotate-0 motion-reduce:transition-none" />
      <span className="font-medium">{zh ? "模型计价" : translate("Model pricing")}</span>
      <span className="ms-auto text-xs text-muted-foreground">
        {validCurrency && `${rates.currency} / `}{zh ? "百万 Token" : translate("1M tokens")}
      </span>
    </summary>
    <div className="grid grid-cols-2 items-end gap-3 border-t border-border/60 p-4 lg:grid-cols-[minmax(5rem,0.8fr)_repeat(4,minmax(0,1fr))]">
      <label className="col-span-2 min-w-0 space-y-1.5 lg:col-span-1">
        <span className="block font-medium">{zh ? "币种" : translate("Currency")}</span>
        <input className={`${inputClass} uppercase`} aria-invalid={!validCurrency} autoComplete="off"
          value={rates.currency} maxLength={3} pattern="[A-Z]{3}" placeholder="CNY"
          onChange={event => update("course_token_rates", {
            ...rates, currency: event.target.value.toUpperCase(),
          })} />
      </label>
      {fields.map(([key, label]) => <label key={key} className="min-w-0 space-y-1.5">
        <span className="block font-medium">{label}</span>
        <input className={`${inputClass} tabular-nums`} type="number" inputMode="decimal" step="any" min="0" value={rates[key] ?? ""}
          placeholder={key === "read" || key === "write" ? (zh ? "同输入价" : translate("Input rate")) : "—"}
          onChange={event => {
            const next = { ...rates };
            if (!event.target.value) delete next[key];
            else if (event.target.validity.valid) next[key] = event.target.valueAsNumber;
            else return;
            update("course_token_rates", next);
          }} />
      </label>)}
      <p className="col-span-full text-xs leading-relaxed text-muted-foreground">
        {!validCurrency ? (zh ? "请填写三位币种代码，如 CNY 或 USD。" : translate("Enter a three-letter currency code such as CNY or USD."))
          : incomplete ? (zh ? "填写输入和输出单价后开始估算，缓存单价留空时沿用输入价。" : translate("Set input and output prices to estimate costs. Empty cache prices use the input price."))
          : (zh ? "保存后用于新调用。清空输入或输出单价即可关闭估算。" : translate("Applies to new calls. Clear the input or output price to stop estimates."))}
      </p>
    </div>
  </details>;
}

export function ModelReasoningFields({
  binding, model, course, update, variant = "all", supportedLevels, disabled,
}: Props) {
  const { t, i18n } = useTranslation();
  const zh = (i18n.resolvedLanguage || i18n.language).startsWith("zh");
  const roles = [
    ["planner.v1", zh ? "路线规划" : translate("Route planning")],
    ["tutor.v1", zh ? "节点教学" : translate("Node teaching")],
    ["delivery_review.v1", zh ? "独立审核" : translate("Independent review")],
    ["item_author.v1", zh ? "生题" : translate("Question generation")],
    ["item_blind.v1", zh ? "独立盲解" : translate("Blind solving")],
    ["item_review.v1", zh ? "审题（六项）" : translate("Question review (six checks)")],
  ];
  const labels: Record<string, string> = zh
    ? { none: "none（关闭）", minimal: "最低", low: "低", medium: "中", high: "高", xhigh: "很高", max: "最高" }
    : { none: "none (off)", minimal: "Minimal", low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };
  const overrides = model.course_reasoning_efforts ?? {};
  const levels = modelEfforts(binding, model, supportedLevels);
  const declared = model.codex_supported_reasoning_levels ?? supportedLevels;
  if (variant !== "base" && !levels.length && !model.reasoning_effort && !Object.keys(overrides).length) {
    return course ? <CourseRates model={model} update={update} zh={zh} /> : null;
  }

  function field(title: string, role?: string) {
    const value = (role ? overrides[role] : model.reasoning_effort) ?? "";
    const adaptive = role && levels.includes("low") &&
      !["anthropic", "claude", "dashscope", "qwen", "aliyun"].includes(binding);
    const defaultLabel = role ? (zh ? "跟随模型设置" : translate("Inherit model setting"))
      : (zh ? "模型默认" : translate("Provider default"));
    const fallback = variant === "base" && !declared && levels.length > 0;
    return <label key={role ?? "default"} className="block min-w-0 space-y-1.5 text-[13px] font-medium">
      <span className="flex min-h-5 items-center gap-1.5">{title}
        {fallback && <small className="font-normal text-muted-foreground"
          title={zh ? "渠道未声明档位，按提供方和模型名称推定" : translate("Based on the provider and model name")}>
          {zh ? "内置" : translate("Built-in")}
        </small>}
      </span>
      <select className={`${selectClass} min-w-0 w-full truncate`} aria-label={title} value={value}
        disabled={disabled || (!levels.length && !value)} onChange={event => {
        const next = event.target.value;
        if (!role) return update("reasoning_effort", next);
        const changed = { ...overrides };
        if (next) changed[role] = next;
        else delete changed[role];
        update("course_reasoning_efforts", changed);
      }}>
        <option value="">{!model.model.trim() ? "" : !levels.length && !role
          ? (zh ? "不可调" : translate("Unavailable")) : defaultLabel}</option>
        {adaptive && <option value="adaptive">{zh ? "按任务调整" : translate("Adaptive")}</option>}
        {role && <option value="default">{zh ? "模型默认" : translate("Provider default")}</option>}
        {value && !levels.includes(value) && !(adaptive && value === "adaptive") && !(role && value === "default") &&
          <option disabled value={value}>{labels[value] ?? value} · {zh ? "请重选" : translate("Reselect")}</option>}
        {levels.map(level => <option key={level} value={level}>{labels[level] ?? level}</option>)}
      </select>
    </label>;
  }

  if (variant === "base") return field(t("Reasoning effort"));
  return <>
    {variant !== "course" && field(t("Reasoning effort"))}
    {course && <fieldset className="col-span-full min-w-0 space-y-2">
      <legend className="text-[13px] font-medium">{zh ? "课程思考等级" : translate("Course reasoning effort")}</legend>
      <div className="grid gap-3 sm:grid-cols-3">{roles.map(([role, title]) => field(title, role))}</div>
      <p className="text-[13px] text-[var(--muted-foreground)]">
        {zh ? "各角色默认跟随模型设置。更改从下一个任务开始生效。" :
          translate("Roles inherit the model setting by default. Changes apply to new tasks.")}
      </p>
    </fieldset>}
    {course && <CourseRates model={model} update={update} zh={zh} />}
  </>;
}
