"use client";

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, Check, ChevronRight } from "lucide-react";
import { useCopy } from "./CourseSettings";
import { FirstRunEnvironment } from "./FirstRunEnvironment";
import { SetupStatus, setupRead, setupWrite } from "./first-run-client";
import { LeornianLogo } from "./LeornianLogo";
import { useStartupCheck } from "./PageStage";
import { SlidingPane } from "./SlidingPane";
import { slideEase } from "./slide";
import "./first-run.css";

const steps = ["welcome", "model", "environment"] as const;
type Step = typeof steps[number] | "complete";
type ModelSettings = { provider: boolean; model: boolean };

export function FirstRun({ children, settingsOpen }: { children: ReactNode; settingsOpen: boolean }) {
  const copy = useCopy(), pathname = usePathname(), router = useRouter();
  const dedicated = pathname === "/first-run";
  const skip = /^\/(?:settings|login|register|admin)(?:\/|$)/.test(pathname ?? "");
  const [step, setStep] = useState<Step | null>(null), [arrived, setArrived] = useState(false);
  const [attempt, setAttempt] = useState(0), [loadFailed, setLoadFailed] = useState(false);
  const [saving, setSaving] = useState(false), [working, setWorking] = useState(false), [error, setError] = useState("");
  const [models, setModels] = useState<ModelSettings | null>(null), [modelError, setModelError] = useState(false);
  const mark = useRef<HTMLDivElement>(null);
  const guiding = !skip && step !== null && step !== "complete";
  const starting = useStartupCheck(!skip && step === null && !loadFailed, guiding || loadFailed);
  const titleId = `lr-setup-title-${step}`;

  useEffect(() => {
    if (skip) return;
    if (window.top !== window.self) { setStep("complete"); return; }
    const controller = new AbortController();
    setStep(null); setArrived(false); setLoadFailed(false); setError("");
    void setupRead<{ step: Step }>("first-run", { signal: controller.signal }).then(({ step: saved }) => {
      if (!controller.signal.aborted) setStep(dedicated && saved === "complete" ? "welcome" : saved);
    }).catch(() => { if (!controller.signal.aborted) setLoadFailed(true); });
    return () => controller.abort();
  }, [dedicated, skip, attempt]);

  useLayoutEffect(() => {
    const owl = mark.current;
    if (!guiding || !owl || arrived) return;
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (preference.matches || !owl.animate) { setArrived(true); return; }
    const rect = owl.getBoundingClientRect(), viewport = owl.closest("main")!.getBoundingClientRect();
    const offsetX = viewport.left + viewport.width / 2 - rect.left - rect.width / 2;
    const offsetY = viewport.top + viewport.height / 2 - rect.top - rect.height / 2;
    const motion = owl.animate([{ transform: `translate(${offsetX}px, ${offsetY}px)` }, { transform: "none" }],
      { duration: 520, easing: slideEase });
    motion.onfinish = () => setArrived(true);
    const finish = () => motion.finish();
    preference.addEventListener("change", finish);
    return () => { motion.onfinish = null; motion.cancel(); preference.removeEventListener("change", finish); };
  }, [guiding, arrived]);

  useEffect(() => {
    if (guiding && arrived) document.getElementById(titleId)?.focus({ preventScroll: true });
  }, [titleId, guiding, arrived]);

  useEffect(() => {
    if (step !== "model" || skip || settingsOpen) return;
    let request: AbortController;
    const refresh = () => {
      request?.abort();
      const controller = new AbortController();
      request = controller;
      void setupRead<ModelSettings>("first-run-model", { signal: controller.signal }).then(value => {
        if (!controller.signal.aborted) { setModels(value); setModelError(false); }
      }).catch(() => { if (!controller.signal.aborted) { setModels(null); setModelError(true); } });
    };
    refresh();
    window.addEventListener("focus", refresh);
    return () => { request.abort(); window.removeEventListener("focus", refresh); };
  }, [step, settingsOpen, skip]);

  async function go(next: Step) {
    if (saving || working) return;
    setSaving(true); setError("");
    try {
      await setupWrite("first-run", "PUT", { step: next });
      setStep(next);
      if (dedicated && next === "complete") router.replace("/chat");
    } catch (cause) { setError((cause as Error).message); }
    finally { setSaving(false); }
  }

  if (skip || step === "complete") return <>{children}</>;
  const labels = [copy("欢迎", "Welcome"), copy("语言模型", "Language model"), copy("本机运行（可选）", "Local execution (optional)")];
  const index = step === null ? -1 : steps.indexOf(step);
  const title = [copy("准备你的学习空间", "Make yourself at home"), copy("选择回答问题的模型", "Choose the model that answers"),
    copy("在这台电脑上运行代码", "Run code on this computer")][index];
  const configured = copy("已配置", "Configured");
  return <main className="lr-first" data-phase={!guiding ? "loading" : arrived ? "ready" : "moving"}
    aria-label={guiding ? undefined : copy("正在打开 Leornian", "Opening Leornian")} aria-labelledby={guiding ? titleId : undefined}>
    <section className="lr-first-sheet">
      <div className="lr-first-owl" ref={mark}>
        {(!starting || guiding || loadFailed) && <LeornianLogo width={60} height={60} alt="" motion="loading" />}
      </div>
      {loadFailed && !guiding && <div className="lr-first-failure" role="alert">
        {copy("未能打开本机工作区。", "Could not open the local workspace.")}
        <button type="button" onClick={() => setAttempt(value => value + 1)}>{copy("重试", "Retry")}</button>
      </div>}
      {guiding && <div className="lr-first-content" inert={!arrived} aria-hidden={!arrived || undefined}>
        <ol className="lr-first-steps" aria-label={copy("首次设置进度", "Setup progress")}>{labels.map((label, position) =>
          <li key={position} aria-current={position === index ? "step" : undefined}>
            {position < index && (position !== 1 || (models?.provider && models.model))
              ? <Check size={13} aria-hidden /> : <span>{position + 1}</span>}{label}
          </li>)}</ol>
        <div className="lr-first-stage"><SlidingPane paneKey={step} order={index} enabled={arrived}>
          <h1 id={titleId} tabIndex={-1}>{title}</h1>
          {step === "model" && <>
            <div className="lr-first-rows">
              {([{ key: "provider", href: "/settings/connections", title: copy("配置提供方", "Configure provider") },
                { key: "model", href: "/settings/services", title: copy("选择默认模型", "Choose default model") }] as const).map(item =>
                <a key={item.key} className="lr-first-row lr-first-link" href={item.href}>
                  <strong>{item.title}</strong>
                  <SetupStatus complete={models?.[item.key] === true} label={configured}><ChevronRight size={18} aria-hidden /></SetupStatus>
                </a>)}
              <button type="button" className="lr-first-row lr-first-link" disabled={saving || working}
                onClick={() => void go("environment")}>
                <span>{copy("可选：配置本机运行", "Optional local setup")}</span><ChevronRight size={18} aria-hidden />
              </button>
            </div>
            {modelError && <p role="status">{copy("暂时读不到配置。重新打开设置即可检查。", "Could not read settings. Reopen either setting to check again.")}</p>}
          </>}
          {step === "environment" && <FirstRunEnvironment settingsOpen={settingsOpen} setWorking={setWorking} />}
          {error && <p role="alert">{error}</p>}
          <footer>{index > 0 && <button className="lr-first-back" disabled={saving || working} onClick={() => void go(steps[index - 1])}>
            <ArrowLeft size={16} aria-hidden />{copy("上一步", "Back")}</button>}
            <button className="lr-first-next" disabled={saving || working} onClick={() => void go(step === "welcome" ? "model" : "complete")}>
              {step === "welcome" ? copy("开始设置", "Get started") : step === "model" && !(models?.provider && models.model)
                ? copy("稍后配置，继续", "Set up later and continue") : copy("进入学习空间", "Enter workspace")}
              <ArrowRight size={16} aria-hidden /></button>
          </footer>
        </SlidingPane></div>
      </div>}
    </section>
  </main>;
}
