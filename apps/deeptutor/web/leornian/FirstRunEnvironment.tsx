"use client";

import { useEffect, useRef, useState } from "react";
import { Copy } from "lucide-react";
import { useCopy } from "./CourseSettings";
import { SetupStatus, setupRead, setupWrite } from "./first-run-client";
import type { components } from "./shared/course-contracts";

type Environment = components["schemas"]["ExecutionEnvironments"];
type Wsl = "detected" | "not_detected" | "not_windows" | "unknown";
type Grant = { enabled: boolean };
type Bridge = { invoke: (command: "local_services", args: { action: "enable_wsl" | "prepare_runner" }) =>
  Promise<{ requested?: boolean; restart_required?: boolean }> };
const command = "wsl.exe --install --no-distribution";
const base = "python-standard.v1";

export function FirstRunEnvironment({ settingsOpen, setWorking }: { settingsOpen: boolean; setWorking: (busy: boolean) => void }) {
  const copy = useCopy();
  const [wsl, setWsl] = useState<Wsl | null>(null), [env, setEnv] = useState<Environment | null>(null);
  const [allowed, setAllowed] = useState<boolean | null>(null), [loadError, setLoadError] = useState(false);
  const [action, setAction] = useState<"install" | "configure" | null>(null);
  const [refresh, setRefresh] = useState(0), [watchWsl, setWatchWsl] = useState(false);
  const [restartNeeded, setRestartNeeded] = useState(false);
  const [manual, setManual] = useState(false), [installNote, setInstallNote] = useState(""), [configNote, setConfigNote] = useState("");
  const locked = useRef(false);
  const native = typeof window === "undefined" ? undefined : (window as Window & { __TAURI_INTERNALS__?: Bridge }).__TAURI_INTERNALS__;
  const demand = env?.demands.find(item => item.plan_id === null && item.requirement.recipe_id === base);
  const ready = env?.engine.status === "ready" && demand?.decision === "allow" && demand.status === "ready" && demand.release?.recipe_id === base;
  const complete = ready && allowed === true;
  const review = demand && (demand.status === "blocked_unknown" || (demand.decision !== "allow" && demand.status !== "ready"));
  const pending = !!demand && ["queued", "waiting_engine", "preparing", "verifying"].includes(demand.status);
  const needsEngine = env?.engine.status !== "ready";
  const needsWsl = !!native && needsEngine && wsl !== "detected" && wsl !== "not_windows";
  const watchEnvironment = allowed === true && !!demand && !review && demand.status !== "failed" && !ready;

  useEffect(() => {
    if (settingsOpen || action || restartNeeded) return;
    let current = new AbortController();
    const check = () => {
      current.abort();
      const controller = new AbortController();
      current = controller;
      void setupRead<{ status: Wsl }>("wsl-status", { signal: controller.signal }).then(({ status }) => {
        if (controller.signal.aborted) return;
        setWsl(status);
        if (status === "detected") { setWatchWsl(false); setManual(false); setInstallNote(""); }
      }).catch(() => { if (!controller.signal.aborted) setWsl("unknown"); });
    };
    check();
    const checkVisible = () => { if (!document.hidden) check(); };
    window.addEventListener("focus", checkVisible);
    const interval = watchWsl ? window.setInterval(checkVisible, 5000) : undefined;
    return () => { current.abort(); window.removeEventListener("focus", checkVisible); window.clearInterval(interval); };
  }, [settingsOpen, refresh, watchWsl, action, restartNeeded]);

  useEffect(() => {
    if (settingsOpen || action) return;
    const controller = new AbortController(), { signal } = controller;
    let session: Promise<unknown> | undefined, reading = false;
    const check = async () => {
      if (reading || document.hidden) return;
      reading = true;
      try {
        session ??= setupRead("session", { method: "POST", signal });
        await session;
        const [state, grant] = await Promise.all([
          setupRead<Environment>("v1/execution-environments", { signal }), setupRead<Grant>("chat-runner", { signal }),
        ]);
        if (!signal.aborted) { setEnv(state); setAllowed(grant.enabled); setLoadError(false); }
      } catch {
        session = undefined;
        if (!signal.aborted) { setEnv(null); setAllowed(null); setLoadError(true); }
      } finally { reading = false; }
    };
    const checkOnReturn = () => {
      if (document.hidden) return;
      // A read started before the user returned may still contain the old grant.
      if (reading) setRefresh(value => value + 1);
      else void check();
    };
    void check();
    window.addEventListener("focus", checkOnReturn);
    document.addEventListener("visibilitychange", checkOnReturn);
    const interval = watchEnvironment ? window.setInterval(check, 3000) : undefined;
    return () => {
      controller.abort();
      window.removeEventListener("focus", checkOnReturn);
      document.removeEventListener("visibilitychange", checkOnReturn);
      window.clearInterval(interval);
    };
  }, [settingsOpen, refresh, watchEnvironment, action]);

  async function run(kind: NonNullable<typeof action>) {
    if (locked.current) return;
    if (kind === "install" && !native) { setManual(true); setWatchWsl(true); return; }
    if (kind === "configure" && (allowed === null || !env || needsWsl || review)) return;
    locked.current = true; setAction(kind); setWorking(true);
    const note = kind === "install" ? setInstallNote : setConfigNote;
    note("");
    try {
      if (kind === "install") {
        const result = await native!.invoke("local_services", { action: "enable_wsl" });
        note(!result.requested ? copy("已取消，可稍后安装。", "Cancelled. You can install later.")
          : result.restart_required ? copy("请重启 Windows，然后重新打开 Leornian。", "Restart Windows, then reopen Leornian.")
            : copy("已提交安装，正在检查 WSL 2。", "Installation requested. Checking WSL 2."));
        setWatchWsl(!!result.requested);
        setRestartNeeded(!!result.restart_required);
      } else {
        if (needsEngine && native) await native.invoke("local_services", { action: "prepare_runner" });
        if (!demand) await setupWrite("v1/environment-demands", "POST", { recipe_id: base }, "workspace-python-base-v1");
        else if (demand.status === "failed") await setupWrite(`v1/environment-demands/${demand.id}/rebuild`, "POST", {
          expected_requirement_revision: demand.requirement_revision, expected_decision_revision: demand.decision_revision,
        }, crypto.randomUUID());
        if (!allowed) {
          const grant = await setupWrite<Grant>("chat-runner", "PUT", { enabled: true });
          setAllowed(grant.enabled);
        }
      }
    } catch (error) { note(error instanceof Error ? error.message : String(error)); }
    finally { locked.current = false; setAction(null); setWorking(false); setRefresh(value => value + 1); }
  }

  const configText = complete ? copy("助手现在可以在对话中按需运行代码，比如帮你验算一道题。", "Your assistant can now run code in a conversation, for example to check your math.")
    : loadError ? copy("暂时无法检查运行环境，请重试。", "Couldn’t check the setup. Try again.")
    : !env ? copy("正在检查这台电脑的运行环境…", "Checking the setup on this computer…")
    : review ? copy("请在工作区设置中确认是否允许安装。", "Review the installation permission in workspace settings.")
    : action === "configure" ? copy("正在配置这台电脑的运行环境…", "Setting up this computer to run code…")
    : allowed && needsEngine ? copy("已允许助手运行代码，正在等待桌面版的运行环境连接。", "Code is allowed. Waiting for the desktop app to connect.")
    : allowed && pending ? copy("正在准备运行环境，完成后即可使用。", "Getting everything ready to run code…")
    : demand?.status === "failed" ? copy("配置没有完成，请点「配置」重试。", "Setup didn’t finish. Select Configure to try again.")
    : needsWsl ? copy("请先安装上方的 WSL 2，再点「配置」。", "Install WSL 2 above, then select Configure.")
    : needsEngine && !native ? copy("点「配置」允许助手在对话中按需运行代码。运行前，请先打开桌面版。", "Select Configure to let your assistant run code when needed. Open the desktop app before running code.")
    : copy("配置后，助手可以在对话中按需运行代码，比如帮你验算一道题。", "Let your assistant run code when needed, for example to check your math.");
  const configured = copy("已配置", "Configured");
  return <div className="lr-first-rows">
    {wsl !== "not_windows" && <div className="lr-first-row">
      <div className="lr-first-row-line"><div><strong>Windows · WSL 2</strong>
        <p aria-live="polite">{installNote || (wsl === "detected" ? copy("本机隔离环境的基础组件已就绪。", "The Windows sandbox prerequisite is ready.")
          : wsl === null ? copy("正在检查…", "Checking…") : action === "install" ? copy("正在安装，按 Windows 提示授权。", "Installing. Approve the Windows prompt.")
          : copy("仅运行代码时需要。安装需要管理员权限，可能需重启。", "Only needed to run code. Installation needs administrator approval and may require a restart."))}</p></div>
        <SetupStatus complete={wsl === "detected"} label={copy("已安装", "Installed")}>
          <button type="button" className="lr-first-action" disabled={!wsl || !!action || restartNeeded} onClick={() => void run("install")}>
            {restartNeeded ? copy("待重启", "Restart needed") : action === "install" ? copy("安装中", "Installing") : copy("安装", "Install")}</button>
        </SetupStatus>
      </div>
      {manual && <div className="lr-first-manual">
        <p>{copy("浏览器不能请求管理员权限。请在管理员终端运行：", "Your browser cannot request administrator access. Run in an administrator terminal:")}</p>
        <div className="lr-first-command"><code>{command}</code><button type="button" aria-label={copy("复制命令", "Copy command")}
          onClick={() => void navigator.clipboard.writeText(command).then(() => setInstallNote(copy("命令已复制。", "Command copied.")),
            () => setInstallNote(copy("请选中命令并复制。", "Select and copy the command.")))}><Copy size={16} /></button></div>
      </div>}
    </div>}
    <div className="lr-first-row"><div className="lr-first-row-line"><div><strong>{copy("环境配置", "Environment setup")}</strong>
      <p aria-live="polite">{configNote || configText}</p>
      {review && <a className="lr-first-revoke" href="/settings/workspace">{copy("查看安装许可", "Review permissions")}</a>}
    </div>
      <SetupStatus complete={complete} label={configured}>
        {loadError ? <button type="button" className="lr-first-action"
        onClick={() => setRefresh(value => value + 1)}>{copy("重试", "Retry")}</button>
        : <button type="button" className="lr-first-action" disabled={!!action || !env || allowed === null || needsWsl || !!review || (allowed && pending && !(needsEngine && native))}
          onClick={() => void run("configure")}>{action === "configure" || (allowed && pending && !needsEngine)
            ? copy("配置中", "Configuring") : copy("配置", "Configure")}</button>}
      </SetupStatus>
    </div></div>
  </div>;
}
