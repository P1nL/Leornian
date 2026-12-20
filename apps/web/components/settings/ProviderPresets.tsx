"use client";

import { translate } from "@/i18n/label";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Blocks, Building2, ChevronRight, Cloud, KeyRound, Layers3, Monitor, Network, AudioLines, Images, BookOpen,
  PencilLine, Search, Server, X,
} from "lucide-react";
import ProviderIcon from "@/components/common/ProviderIcon";
import type { ProviderOption, ServiceName } from "@/lib/model-catalog-types";
import { formatProviderLabel, providerIconSpec } from "@/lib/provider-branding";
import { SERVICE_TITLES } from "@/lib/provider-registry";
import { registryButton } from "./RegistryControls";
import { selectClass } from "./shared";
import styles from "./ProviderManager.module.css";

export type Preset = ProviderOption & { service: ServiceName; services: ServiceName[] };
type Choice = ProviderOption & { services: ServiceName[] };

const bailian = "https://bailian.console.aliyun.com/?tab=model#/api-key";
const bigModel = "https://bigmodel.cn/usercenter/proj-mgmt/apikeys";
const minimax = "https://platform.minimax.cn/user-center/basic-information/interface-key";
export const providerConsole: Record<string, string> = {
  deepseek: "https://platform.deepseek.com/api_keys",
  openai: "https://platform.openai.com/api-keys",
  anthropic: "https://platform.claude.com/settings/keys",
  gemini: "https://aistudio.google.com/apikey",
  aliyun: bailian, dashscope: bailian, qwen: bailian,
  moonshot: "https://platform.kimi.com/console/api-keys",
  zhipu: bigModel, zhipuai: bigModel,
  minimax, minimax_anthropic: minimax,
  volcengine: "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey",
  siliconflow: "https://cloud.siliconflow.cn/me/account/ak",
  openrouter: "https://openrouter.ai/settings/keys",
  groq: "https://console.groq.com/keys",
  mistral: "https://console.mistral.ai/api-keys/",
  xai: "https://console.x.ai/",
  azure_openai: "https://ai.azure.com/",
};

const categories = [
  ["all", Layers3, "全部", "All"],
  ["account", KeyRound, "账号登录", "Sign in"],
  ["vendor", Building2, "模型厂商", "Model vendors"],
  ["gateway", Network, "第三方平台", "Gateways"],
  ["cloud", Cloud, "云服务商", "Cloud platforms"],
  ["local", Monitor, "本地服务", "Local"],
  ["materials", BookOpen, "资料处理与检索", "Materials"],
  ["search", Search, "搜索服务", "Search"],
  ["voice", AudioLines, "语音服务", "Speech"],
  ["media", Images, "多模态生成", "Image & video"],
  ["services", Blocks, "其他服务", "Other services"],
] as const;
type Category = (typeof categories)[number][0];

const aliases: Record<string, string> = {
  custom: "自定义配置 中转站 代理 私有部署 relay gateway proxy custom",
  anthropic: "claude 克劳德", deepseek: "深度求索", moonshot: "kimi 月之暗面",
  zhipu: "智谱 glm", zhipuai: "智谱 glm", dashscope: "阿里 百炼 通义 千问 qwen",
  aliyun: "阿里云 千问 qwen", openai: "gpt chatgpt", gemini: "google 谷歌",
  doubao: "字节 火山 豆包", openai_codex: "chatgpt codex", minimax: "稀宇科技",
};

function category(option: Choice): Category {
  const id = option.value;
  if (id === "custom") return "gateway";
  if (option.auth_mode === "oauth" || ["openai_codex", "github_copilot", "claude_code", "codebuddy"].includes(id)) return "account";
  if (/ollama|lmstudio|lm_studio|llama_cpp|vllm|localai|xinference|local_/.test(id) ||
      /^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/.test(option.base_url ?? "")) return "local";
  if (/openrouter|siliconflow|together|aihubmix|modelscope|groq|novita|fireworks|litellm|oneapi|gateway|302ai|openai_compatible/.test(id)) return "gateway";
  if (/azure|bedrock|vertex|volcengine|dashscope|aliyun|qianfan|tencent|baidu_cloud|google_cloud|cloudflare/.test(id)) return "cloud";
  return option.services.includes("llm") ? "vendor" : "services";
}

function inCategory(option: Choice & { category: Category }, key: Category) {
  switch (key) {
    case "all": return true;
    case "materials": return option.services.includes("embedding") || ["aliyun", "qwen", "dashscope", "custom"].includes(option.value);
    case "search": return option.services.includes("search");
    case "voice": return option.services.some(service => service === "tts" || service === "stt");
    case "media": return option.services.some(service => service === "imagegen" || service === "videogen");
    default: return option.category === key;
  }
}

export function displayHost(address?: string) {
  if (!address) return "";
  try { return new URL(address).host; } catch { return ""; }
}

export function ProviderMark({ vendor }: { vendor: string }) {
  return <span className={styles.mark} data-custom={vendor === "custom" || undefined}>
    {vendor === "custom" ? <PencilLine size={20} aria-hidden /> :
      providerIconSpec(vendor) ? <ProviderIcon provider={vendor} size={24} /> : <Server size={20} aria-hidden />}
  </span>;
}

export function ProviderSearch({ label, placeholder, query, onChange }: {
  label: string; placeholder: string; query: string; onChange: (value: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const { i18n } = useTranslation();
  useEffect(() => {
    function find(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "f" ||
          !input.current?.getClientRects().length || input.current.closest("[inert],[aria-hidden=true]")) return;
      event.preventDefault();
      input.current.select();
    }
    document.addEventListener("keydown", find);
    return () => document.removeEventListener("keydown", find);
  }, []);
  return <div className={`dt-preferences-search ${styles.search}`}>
    <Search size={17} aria-hidden />
    <input ref={input} type="search" aria-label={label} placeholder={placeholder} value={query}
      onChange={event => onChange(event.target.value)} />
    {query ? <button type="button" aria-label={i18n?.language?.startsWith("zh") ? "清空搜索" : translate("Clear search")}
      onClick={() => { onChange(""); input.current?.focus(); }}><X size={15} /></button>
      : <kbd>Ctrl F</kbd>}
  </div>;
}

export function AddProviderPanel({ options, onVendor, initialService = "" }: {
  options: Choice[]; onVendor: (vendor: string) => void; initialService?: string;
}) {
  const { t, i18n } = useTranslation();
  const language = i18n?.resolvedLanguage || i18n?.language || "en";
  const zh = language.startsWith("zh");
  const [selected, setSelected] = useState<Category>(["ocr", "rerank"].includes(initialService) ? "materials" : "all");
  const [query, setQuery] = useState("");
  const [service, setService] = useState(() => options.some(option => option.services.includes(initialService as ServiceName)) ? initialService : "");
  const filter = query.trim().toLowerCase();
  const matches = options.map(option => {
    const custom = option.value === "custom";
    const name = custom ? (zh ? "自定义配置" : translate("Custom")) : formatProviderLabel(option.value, option.label, language);
    const host = displayHost(option.base_url || Object.values(option.base_urls ?? {})[0]);
    const description = custom ? (zh ? "中转站或私有部署" : translate("Relay or private deployment"))
      : host || option.services.map(item => t(SERVICE_TITLES[item])).join(" · ");
    return { ...option, name, category: category(option), description };
  }).filter(option => {
    const text = [option.name, option.value, option.label, option.description, aliases[option.value],
      ...Object.values(option.base_urls ?? {})].join(" ").toLowerCase();
    return text.includes(filter) && (!service ||
      (service === "multi" ? option.services.length > 1 && option.value !== "custom"
        : option.services.includes(service as ServiceName)));
  }).sort((a, b) => Number(b.value === "custom") - Number(a.value === "custom") ||
    a.name.localeCompare(b.name, language));
  const visible = matches.filter(option => inCategory(option, selected));
  const services = Array.from(new Set(options.flatMap(option => option.services)));

  return <section aria-label={t("Add provider")} className={styles.picker}>
    <div className={styles.filters}>
      <ProviderSearch label={t("settings.providerServices.search")} query={query} onChange={setQuery}
        placeholder={zh ? "搜索提供方名称、网址或别名" : translate("Search by name, domain or alias")} />
      <select className={`${selectClass} ${styles.service}`} aria-label={zh ? "服务类型" : translate("Service type")} value={service}
        onChange={event => { setService(event.target.value); setSelected("all"); }}>
        <option value="">{zh ? "全部服务" : translate("All services")}</option>
        <option value="multi">{t("settings.providerServices.filter.multi")}</option>
        {services.map(item => <option value={item} key={item}>{t(SERVICE_TITLES[item])}</option>)}
      </select>
    </div>
    <div className={styles.browser}>
      <nav aria-label={zh ? "预设分类" : translate("Preset categories")} className={styles.categories}>
        {categories.map(([key, Icon, chinese, english]) => {
          const count = matches.filter(item => inCategory(item, key)).length;
          return <button key={key} type="button" className="dt-preferences-link" aria-current={key === selected || undefined} onClick={() => setSelected(key)}>
            <Icon size={16} aria-hidden /><span>{zh ? chinese : english}</span><small aria-hidden>{count}</small>
          </button>;
        })}
      </nav>
      <div className={styles.options} aria-label={t("Provider type")} role="group">
        {visible.map(item => <button key={item.value} type="button" data-custom={item.value === "custom" || undefined}
          className={styles.preset} aria-label={item.name} onClick={() => onVendor(item.value)}>
          <ProviderMark vendor={item.value} />
          <span className={styles.identity}><strong>{item.name}</strong><small>{item.description}</small></span>
          <ChevronRight size={16} aria-hidden />
        </button>)}
        {!visible.length && <div className={styles.empty}>
          <span>{t("settings.providerServices.noMatch")}</span>
          {options.some(item => item.value === "custom") && <button className={registryButton} type="button"
            onClick={() => onVendor("custom")}>{zh ? "用自定义配置添加" : translate("Add a custom provider")}</button>}
        </div>}
      </div>
    </div>
  </section>;
}
