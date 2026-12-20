"use client";

import { translate } from "@/i18n/label";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useCourseRead } from "@/leornian/useCourseRead";
import { apiFetch } from "@/shared/api/client";
import type { components } from "@leornian/api-contracts";
import { randomUuid } from "@/lib/random-uuid";
import type { ModelTestState } from "@/lib/model-settings";
import { ModelTestSurface } from "./ModelWorkspaceViews";

type Test = components["schemas"]["WorkspaceModelTest"];
type Props = {
  profileId: string;
  modelId: string;
  model: string;
  saved: boolean;
  connection?: ModelTestState;
  onTest: (onSuccess?: () => void) => Promise<void>;
  children: ReactNode;
};
const path = "/v1/workspace-model-tests";

export function TeachingCompatibility(props: Props) {
  const { catalogDirty, catalogEditable, applying, saving, testRunning } = useSettings();
  const { i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh") ?? false;
  const disabled = applying || saving || !catalogEditable || !!testRunning;
  if (!props.saved || catalogDirty || !props.model.trim()) {
    return <ModelTestSurface title={zh ? "模型测试" : translate("Model test")} modelId={props.model}
      running={props.connection?.state === "running"} disabled={disabled || !props.model.trim()}
      action={zh ? "测试连接" : translate("Test connection")} onTest={() => void props.onTest()}>
      <p className="text-[13px] leading-relaxed text-muted-foreground">{zh
        ? "当前草稿可测试连接和上下文。保存后将同时检查教学兼容性。测试可能产生费用。"
        : translate("Test the draft connection and context window. Save to include teaching compatibility. Charges may apply.")}</p>
      {props.children}
    </ModelTestSurface>;
  }
  return <SavedModelTest {...props} zh={zh} disabled={disabled} />;
}

function SavedModelTest({ profileId, modelId, model, zh, disabled, connection, onTest, children }:
  Props & { zh: boolean; disabled: boolean }) {
  const { data, reload, error } = useCourseRead<Test[]>(path);
  const [submittedFor, setSubmittedFor] = useState<Test[]>();
  const [problem, setProblem] = useState("");
  const submitting = useRef(false);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  const tests = data?.filter(row => row.profile_id === profileId && row.model_id === modelId && row.current);
  const pending = tests?.some(row => row.status === "queued" || row.status === "dispatching");
  const busy = connection?.state === "running" || !!pending || Boolean(data && data === submittedFor);
  useEffect(() => {
    if (!pending) return;
    const timer = window.setTimeout(reload, 2000);
    return () => window.clearTimeout(timer);
  }, [pending, data, reload]);

  function start() {
    if (!data || submitting.current || busy || disabled) return;
    setProblem("");
    void onTest(() => {
      if (!active.current || submitting.current) return;
      submitting.current = true;
      setSubmittedFor(data);
      void testTeaching();
    }).catch(() => {
      setProblem(zh ? "无法启动连接测试。" : translate("Could not start the connection test."));
    });
  }

  async function testTeaching() {
    try {
      const body: components["schemas"]["WorkspaceModelTestInput"] = {
        profile_id: profileId, model_id: modelId, allow_billable: true,
      };
      const response = await apiFetch(`/leornian${path}`, {
        method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": randomUuid() },
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        const result = await response.json();
        setProblem(result.message || `HTTP ${response.status}`);
      }
    } catch {
      setProblem(zh ? "未收到回执，请先核对测试记录。" : translate("No receipt. Check existing tests first."));
    } finally {
      submitting.current = false;
      reload();
    }
  }

  return <ModelTestSurface title={zh ? "模型与教学兼容性" : translate("Model and teaching compatibility")} modelId={model}
    running={busy} disabled={disabled || !data || busy || !!error} action={zh ? "开始测试" : translate("Run test")} onTest={start}>
    <p className="text-[13px] leading-relaxed text-muted-foreground">{zh
      ? "检查连接和上下文长度。连接成功后，最多再发起 3 次请求，检查结构化输出、流式响应和工具调用。测试可能产生费用。"
      : translate("Checks the connection and context window, then sends up to 3 more requests for structured output, streaming and tools. Charges may apply.")}</p>
    {children}
    {problem && <p role="alert">{problem}</p>}
    {error && <p role="alert">{error} <button type="button" className="underline" onClick={reload}>
      {zh ? "重新读取" : translate("Reload tests")}
    </button></p>}
    {tests?.[0] && <div role="status" className="text-[13px]">
      {connection?.state !== "success" && <p className="text-muted-foreground">
        {zh ? "最近一次教学兼容性记录" : translate("Last teaching compatibility result")}
      </p>}
      <Result test={tests[0]} zh={zh} />
    </div>}
    {tests && tests.length > 1 && <details>
      <summary className="cursor-pointer">{zh ? "之前的测试" : translate("Previous tests")}</summary>
      {tests.slice(1).map(test => <Result key={test.id} test={test} zh={zh} />)}
    </details>}
  </ModelTestSurface>;
}

function Result({ test, zh }: { test: Test; zh: boolean }) {
  const labels = {
    queued: zh ? "等待测试" : translate("Queued"), dispatching: zh ? "测试中" : translate("Testing"),
    succeeded: zh ? "测试完成" : translate("Completed"), failed: zh ? "测试失败" : translate("Failed"),
    cancelled: zh ? "已取消" : translate("Cancelled"),
    unknown: zh ? "结果未知，重新测试会发起新请求" : translate("Outcome unknown. Retesting starts new requests."),
  };
  const names = {
    structured_output: zh ? "结构化输出" : translate("Structured output"),
    streaming: zh ? "流式响应" : translate("Streaming"),
    tool_selection: zh ? "工具选择" : translate("Tool selection"),
    tool_roundtrip: zh ? "工具结果回传" : translate("Tool round trip"),
  };
  const observations = zh ? { observed: "已验证", unsupported: "不支持", unknown: "未知" }
    : { observed: "Observed", unsupported: "Unsupported", unknown: "Unknown" };
  const result = test.result;
  return <div className="space-y-2 break-words border-t border-border py-3">
    <p>{new Date(test.created_at).toLocaleString()} · {labels[test.status]} {test.error_code}</p>
    {result && <>
      <dl className="grid gap-x-5 gap-y-1 sm:grid-cols-2">
        {(Object.keys(names) as (keyof typeof names)[]).map(key => <div key={key} className="flex justify-between gap-2">
          <dt className="text-muted-foreground">{names[key]}</dt>
          <dd>{observations[result[key] ?? "unknown"]}</dd>
        </div>)}
      </dl>
      <details>
        <summary className="cursor-pointer">{result.protocol} · {zh ? "调用明细" : translate("Call details")}</summary>
        {result.calls?.map(call => <p key={call.id} className="mt-2 text-xs text-muted-foreground">
          {names[call.stage]} · {call.status}
          {call.elapsed_seconds != null && ` · ${call.elapsed_seconds.toFixed(2)} s`}
          {call.usage && Object.entries(call.usage).map(([key, count]) => ` · ${key} ${count}`)}
          {call.cost != null && ` · ${zh ? "预计" : translate("Est.")} ${call.cost} ${call.currency ?? ""}`}
        </p>)}
      </details>
    </>}
  </div>;
}
