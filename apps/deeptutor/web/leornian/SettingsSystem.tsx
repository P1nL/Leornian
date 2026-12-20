"use client";

import { useState } from "react";
import { ChevronRight, RefreshCw } from "lucide-react";
import { useRuntimeStatus } from "@/features/runtime-status";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { SettingRow, SettingSection, SettingsPageHeader } from "@/components/settings/shared";
import { normalizeVersionTag } from "@/lib/version";
import { Button } from "@/shared/ui/Button";
import { LeornianLogo } from "./LeornianLogo";
import { useCourseRead, useCopy } from "./CourseSettings";
import { NetworkSettings, type ServiceStatus } from "./LeornianNetwork";
import { SettingsLinkRow } from "./SettingsRows";
import { useSettingsLocation } from "./settings-location";
import { engineLabel } from "./SettingsEnvironment";
import type { components } from "./shared/course-contracts";

type Schema = components["schemas"];
const version = normalizeVersionTag(process.env.NEXT_PUBLIC_APP_VERSION);
const colors = {
  good: "bg-emerald-500", warning: "bg-amber-500", error: "bg-destructive", unknown: "bg-muted-foreground/60",
};
type Check = { label: string; value: string; tone: keyof typeof colors; page?: string; description?: string };

function ServiceChecks({ detailed = false }: { detailed?: boolean }) {
  const c = useCopy();
  const navigation = useSettingsLocation();
  const api = useCourseRead<ServiceStatus>("/service-status");
  const engine = useCourseRead<Schema["ExecutionEnvironments"]>("/v1/execution-environments");
  const material = useCourseRead<Schema["CourseEngineSettings"]>("/v1/course-material-engines");
  const model = useCourseRead<{ provider: boolean; model: boolean }>("/first-run-model");
  const runtime = useRuntimeStatus();
  const [copyResult, setCopyResult] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const unknown = c("未检查", "Unchecked");
  const checking = c("检查中", "Checking");
  const ready = c("正常", "Healthy");
  const status = engine.data?.engine.status;
  const selected = material.data;
  const available = selected && selected.parsers.some(item => item.id === selected.parser && item.available) &&
    selected.retrievers.some(item => item.id === selected.retriever && item.available);
  const checks: Check[] = [
    {
      label: c("应用服务", "Application service"),
      value: api.error ? unknown : !api.data ? checking : api.data.ready ? ready : c("未就绪", "Unavailable"),
      tone: api.error || !api.data ? "unknown" : api.data.ready ? "good" : "error",
      description: detailed ? c("Leornian API 与数据库就绪检查", "Leornian API and database readiness") : undefined,
    },
    {
      label: c("后台任务", "Background tasks"),
      value: runtime.error ? unknown : runtime.loading ? checking : runtime.health === "healthy" ? ready :
        runtime.health === "recovering" ? c("恢复中", "Recovering") : c("需要检查", "Needs attention"),
      tone: runtime.error || runtime.loading ? "unknown" : runtime.health === "healthy" ? "good" : "warning",
      description: detailed ? c("工作区任务协调状态。课程 Worker 尚无独立状态回执。", "Workspace task coordination. A separate course worker status is pending.") :
        c("工作区任务协调", "Workspace task coordination"),
    },
    {
      label: c("资料处理", "Material processing"),
      value: material.error ? unknown : !selected ? checking : available ? c("引擎可用", "Engines available") : c("部分不可用", "Partly unavailable"),
      tone: !selected ? "unknown" : available ? "good" : "warning", page: "materials",
      description: detailed ? c("检查所选课程解析器和检索引擎。", "Checks the selected course parser and retriever.") : undefined,
    },
    {
      label: c("模型服务", "Model services"),
      value: model.error ? unknown : !model.data ? checking :
        model.data.provider && model.data.model ? c("已配置", "Configured") : c("需配置", "Setup required"),
      tone: !model.data ? "unknown" : model.data.provider && model.data.model ? "good" : "warning", page: "services",
      description: detailed ? c("仅检查提供方和默认模型的配置。", "Checks provider and default model configuration only.") : undefined,
    },
    {
      label: c("本机代码运行环境", "Local code execution"),
      value: engine.error ? unknown : status ? engineLabel(status, c) : checking,
      tone: status === "ready" ? "good" : status ? "warning" : "unknown", page: "workspace?focus=Local%20code%20execution",
      description: detailed ? engine.data?.engine.detail : undefined,
    },
  ];
  const refresh = async () => {
    setCopyResult("");
    setRefreshing(true);
    api.reload();
    engine.reload();
    material.reload();
    model.reload();
    await runtime.refresh();
    setRefreshing(false);
  };
  const copy = async () => {
    const lines = [`Leornian ${version ?? ""}`, ...checks.map(check => `${check.label} · ${check.value}`)];
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      setCopyResult(c("已复制", "Copied"));
    } catch {
      setCopyResult(c("无法访问剪贴板，请选择状态文字复制。", "Select and copy the status text manually."));
    }
  };
  return <>
    <section className="mb-6">
      <header className="mb-2 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold">{c("系统状态", "System status")}</h2>
        <Button variant="ghost" size="sm" loading={refreshing} disabled={refreshing} icon={<RefreshCw size={14} />}
          onClick={() => void refresh()}>{c("刷新", "Refresh")}</Button>
      </header>
      <div className="border-t border-border/60">
        {checks.map(check => {
          const state = <span className="inline-flex items-center gap-2 text-[13px]">
            <span aria-hidden className={`h-2 w-2 rounded-full ${colors[check.tone]}`} />{check.value}
          </span>;
          return <SettingRow key={check.label} title={check.label} description={check.description} control={
            check.page && check.tone !== "good"
              ? <button type="button" className="inline-flex items-center gap-1" onClick={() => navigation?.navigate(`/settings/${check.page}`)}>
                {state}<ChevronRight size={15} aria-hidden />
              </button> : state} />;
        })}
        {!detailed && <SettingsLinkRow page="status" />}
      </div>
      {detailed && <div className="mt-3 flex flex-wrap items-center justify-end gap-3">
        <span className="text-xs text-muted-foreground" role="status">{copyResult}</span>
        <Button size="sm" variant="secondary" onClick={() => void copy()}>{c("复制诊断信息", "Copy diagnostics")}</Button>
      </div>}
    </section>
    {!detailed && <NetworkSettings status={api.data} />}
  </>;
}

export function Diagnostics() {
  const c = useCopy();
  return <>
    <SettingsPageHeader title={c("运行诊断", "Diagnostics")} />
    <ServiceChecks detailed />
  </>;
}

export function SettingsHelp() {
  const c = useCopy();
  return <>
    <SettingsPageHeader title={c("使用帮助", "Help")} />
    <SettingSection title={c("开始使用", "Getting started")}>
      <SettingsLinkRow page="task-models" title={c("选择默认模型", "Choose a default model")}
        description={c("先在提供方中添加渠道和模型，再为学习、阅读等功能分配模型。", "Add providers and models, then assign them to learning and reading.")} />
      <SettingsLinkRow page="memory" description={c("查看已记住的信息，调整教学偏好并核对课程证据。", "Review memories, preferences and course evidence.")} />
      <SettingsLinkRow page="knowledge" description={c("选择教材解析和检索方式，在高级设置中管理知识库索引。", "Choose parsing and retrieval methods and manage indexes in advanced settings.")} />
      <SettingsLinkRow page="workspace" description={c("查看存储位置，管理资源、本机环境与安装许可。", "Manage storage, resources and local environments.")} />
      <SettingsLinkRow page="data-migration" description={c("选择工作区和数据范围，预览后再迁移。", "Choose the workspaces and data, then preview the transfer.")} />
    </SettingSection>
  </>;
}

export default function SettingsSystem({ pages }: { pages: string[] }) {
  const c = useCopy();
  const { startTour } = useSettings();
  return <>
    <div className="mb-6 flex items-center gap-4 px-3">
      <LeornianLogo alt="" width={48} height={48} />
      <div><p className="text-lg font-semibold">Leornian</p>
        <p className="text-[13px] text-muted-foreground">{version ?? c("开发版本", "Development build")}</p>
      </div>
    </div>
    <ServiceChecks />
    <SettingSection title={c("帮助与关于", "Help & about")}>
      <button type="button" data-setting-title={c("设置导览", "Settings tour")} className="dt-settings-destination" onClick={startTour}>
        {c("设置导览", "Settings tour")}<ChevronRight size={16} aria-hidden />
      </button>
      {pages.includes("help") && <SettingsLinkRow page="help" />}
      {pages.includes("about") && <>
        <SettingsLinkRow page="about" title={c("开源项目与致谢", "Open source credits")} focus="Open source credits" />
        <SettingsLinkRow page="about" title={c("版本信息", "Version information")} focus="Version information" />
      </>}
    </SettingSection>
  </>;
}
