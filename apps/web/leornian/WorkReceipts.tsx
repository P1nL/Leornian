"use client";

import { useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { FolderOpen } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { toolResultMetadata } from "@/lib/tool-event";
import { setupRead } from "./first-run-client";
import { openWork } from "./WorkSurface";

type Result = Record<string, unknown>;
type Receipt = {
  operation: string; workId: string; action: string;
  output: string; error: string; result?: Result;
};
const text = (value: unknown) => typeof value === "string" ? value : "";
const id = (value: unknown) => /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(text(value)) ? text(value) : "";
const pre = "max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-muted p-3 text-left text-xs";

function receipts(events: StreamEvent[]) {
  const items = new Map<string, Receipt>();
  for (const event of events) {
    const meta = event.metadata;
    if (meta?.tool_name !== "local_work") continue;
    const operation = id(meta.operation_id);
    const key = operation || text(meta.tool_call_id);
    if (!key) continue;
    const item = items.get(key) ?? {
      operation, workId: id(meta.work_id), action: text(meta.action), output: "", error: "",
    };
    if (event.type === "tool_result") {
      const result = toolResultMetadata(meta)?.work_result;
      if (!result || typeof result !== "object") continue;
      item.result = result as Result;
      item.workId = id(item.result.work_id) || id(meta.work_id) || item.workId;
    } else if (event.type === "progress" && meta.trace_kind === "host_output") {
      if (meta.channel === "stderr") item.error += text(event.content);
      else item.output += text(event.content);
    } else if (event.type !== "tool_call") continue;
    items.set(key, item);
  }
  return items;
}

function WorkReceipt({ item, active, zh }: { item: Receipt; active: boolean; zh: boolean }) {
  const { result, operation, action, workId } = item;
  const [details, show] = useState<components["schemas"]["LocalChange"]>();
  const [error, report] = useState("");
  const [busy, setBusy] = useState(false);
  const command = useRef("");
  const change = id(result?.change_id);
  const running = active && !result && action === "terminal";
  const path = text(result?.path);
  const git = action.startsWith("git_");
  const output = text(result?.stdout) || text(result?.output) || text(result?.summary)
    || (git && text(result?.status)) || item.output;
  const stderr = text(result?.stderr) || item.error;
  const status = text(result?.outcome) || (git && (result?.summary || result?.existing !== undefined)
    ? text(result?.commit).slice(0, 10) : text(result?.status));
  const message = text(result?.message) || text(result?.feedback);
  const title = text(result?.title);
  const changeUrl = `v1/host/works/${workId}/changes/${change}`;
  async function request(kind: "diff" | "undo" | "cancel") {
    setBusy(true);
    report("");
    try {
      if (kind === "diff") {
        show(await setupRead(changeUrl));
        return;
      }
      command.current ||= crypto.randomUUID();
      const endpoint = kind === "undo"
        ? `${changeUrl}/undo?command_id=${command.current}` : `v1/host/operations/${operation}/cancel`;
      const response = await fetch(`/leornian/${endpoint}`, { method: "POST" });
      if (!response.ok) throw Error((await response.json()).message || String(response.status));
      if (kind === "undo" && details) {
        show({ ...details, restored: true });
        window.dispatchEvent(new CustomEvent("leornian:work-change", {
          detail: { workId, path, removed: details.before === null },
        }));
      }
    } catch (e) { report(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  if (!running && !title && !change && !output && !stderr && !status && !message && !result?.restored) return null;
  return <div className="my-2 space-y-1 text-sm">
    {workId && (title || path) && <button type="button"
      className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 hover:bg-muted"
      onClick={() => openWork({ id: workId, file: path || undefined })}>
      <FolderOpen size={15} className="shrink-0" /><span className="truncate">{title || path}</span>
    </button>}
    {workId && change && <button type="button" className="ml-2 text-xs underline" disabled={busy}
      onClick={() => details ? show(undefined) : void request("diff")}>
      {zh ? "查看差异" : "View changes"}
    </button>}
    {details && <div className="space-y-1">
      <pre className={pre}><del className="bg-red-500/10">{details.before}</del>{"\n"}
        <ins className="bg-green-500/10">{details.current}</ins></pre>
      {details.restored ? (zh ? "已撤销" : "Undone") : details.changed
        ? (zh ? "文件又有改动，已保留当前内容。" : "The file has changed. Your changes were kept.")
        : <button type="button" className="text-xs underline" disabled={busy} onClick={() => void request("undo")}>
            {details.before === null ? (zh ? "删除这次新建的文件" : "Remove the newly created file")
              : (zh ? "撤销这次修改" : "Undo this edit")}
          </button>}
    </div>}
    {running && operation && <button type="button" disabled={busy} className="text-xs underline"
      onClick={() => void request("cancel")}>{zh ? "停止命令" : "Stop command"}</button>}
    {(running || output || stderr || status) && <details>
      <summary className="cursor-pointer text-xs text-muted-foreground">
        {git ? "Git" : running ? (zh ? "命令执行中" : "Running")
          : (zh ? "执行结果" : "Result")}
        {status && ` · ${status}`}
        {typeof result?.exit_code === "number" && ` · ${result.exit_code}`}
      </summary>
      {output && <pre className={pre}>{output}</pre>}
      {stderr && <pre className={`${pre} text-destructive`}>{stderr}</pre>}
    </details>}
    {text(result?.restored) && <p>{zh ? "已撤销" : "Undone"} · {text(result?.restored)}</p>}
    {(message || error) && <p role="alert" className="text-xs text-destructive">{error || message}</p>}
  </div>;
}

export function WorkReceipts({ events, active }: { events: StreamEvent[]; active: boolean }) {
  const { i18n } = useTranslation();
  const items = useMemo(() => receipts(events), [events]);
  return <>{Array.from(items, ([key, item]) =>
    <WorkReceipt key={key} item={item} active={active} zh={i18n.language.startsWith("zh")} />)}</>;
}
