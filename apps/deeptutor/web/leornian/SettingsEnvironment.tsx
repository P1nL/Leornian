"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { SettingRow, SettingSection } from "@/components/settings/shared";
import { pageActionClass } from "@/components/layout/FeaturePage";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { Frame } from "./Programming";
import { Expand } from "./Expand";
import { ReadState, useCopy, useCourseRead } from "./CourseSettings";
import { setupWrite } from "./first-run-client";
import type { components } from "./shared/course-contracts";

type Environment = components["schemas"]["ExecutionEnvironments"];

export function engineLabel(status: Environment["engine"]["status"], c: ReturnType<typeof useCopy>) {
  return {
    ready: c("已就绪", "Ready"), missing: c("未安装", "Not installed"),
    stopped: c("已停止", "Stopped"), unsupported: c("当前平台不支持", "Unsupported platform"),
    not_connected: c("未连接", "Disconnected"),
  }[status];
}

export function EnvironmentSettings() {
  const c = useCopy();
  const env = useCourseRead<Environment>("/v1/execution-environments");
  const permission = useCourseRead<{ enabled: boolean }>("/chat-runner");
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const ready = env.data?.demands.filter(row => row.decision === "allow" && row.status === "ready" && row.release) ?? [];
  const prepared = [...new Set(ready.map(row => row.requirement.title))];
  async function change(enabled: boolean) {
    if (saving || !window.confirm(enabled
      ? c("允许聊天、阅读与笔记在本机隔离环境中运行 Python 代码？", "Allow chat, reading and notes to run Python in the local isolated environment?")
      : c("撤销聊天、阅读与笔记的本机代码执行许可？", "Revoke local code execution permission for chat, reading and notes?"))) return;
    setSaving(true);
    setError("");
    try {
      permission.update({ data: await setupWrite<{ enabled: boolean }>("chat-runner", "PUT", { enabled }) });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
      permission.reload();
    } finally {
      setSaving(false);
    }
  }
  return <SettingSection title={c("本机代码运行环境", "Local code execution")}>
    {env.data ? <>
      <SettingRow title={c("运行状态", "Engine status")} description={env.data.engine.detail}
        control={<span className="flex items-center gap-2 text-sm">
          {engineLabel(env.data.engine.status, c)}
          <Button variant="ghost" size="sm" onClick={() => { env.reload(); permission.reload(); }}>{c("刷新", "Refresh")}</Button>
        </span>} />
      <SettingRow title={c("已准备的语言与框架", "Prepared languages and frameworks")}
        description={prepared.length ? prepared.join(" · ") : c("可按课程需要准备。", "Prepared as courses require them.")}
        control={<span className="text-sm text-muted-foreground">{prepared.length}</span>} />
    </> : <ReadState {...env} />}
    {permission.data ? <SettingRow title={c("聊天中的代码执行", "Code execution in chat")}
      description={c("用于普通聊天、阅读和笔记中的本机 Python 运行。", "Local Python execution for chats, reading and notes.")}
      control={<Button variant="secondary" size="sm" loading={saving} onClick={() => void change(!permission.data?.enabled)}>
        {permission.data.enabled ? c("撤销许可", "Revoke permission") : c("允许执行", "Allow execution")}
      </Button>} /> : <ReadState {...permission} />}
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    <SettingRow title={c("环境安装与执行权限", "Installation and execution permissions")}
      description={c("查看工具链、课程依赖和本机准备进度。", "Review toolchains, course dependencies and setup progress.")}
      control={<Button size="sm" variant="secondary" aria-expanded={open} aria-controls="course-environment"
        icon={open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        onClick={() => { if (open) env.reload(); setOpen(value => !value); }}>
        {c("查看课程环境与安装许可", "Review course environments")}
      </Button>} />
    <Expand id="course-environment" className="dt-outline-drawer" open={open}><Frame view="environment" /></Expand>
    <SettingRow title={c("首次设置", "Initial setup")} description={c("模型、WSL 2 与本机代码执行", "Models, WSL 2 and local code execution")}
      control={<a className={pageActionClass("secondary")} href="/first-run">{c("打开设置引导", "Open setup")}</a>} />
  </SettingSection>;
}
