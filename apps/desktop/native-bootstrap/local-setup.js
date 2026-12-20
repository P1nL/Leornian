const message = document.querySelector("#message");
const retry = document.querySelector("#retry");
const failure = document.querySelector(".failure");
async function openWorkspace() {
  failure.hidden = true;
  message.textContent = "";
  try {
    const invoke = window.__TAURI_INTERNALS__?.invoke;
    if (!invoke) throw Error("请从已安装的 Leornian 打开工作区。");
    const state = await invoke("local_services", { action: "start" });
    const address = new URL(state.frontend_url);
    if (state.application !== "ready" || address.protocol !== "http:" || address.hostname !== "127.0.0.1")
      throw Error("本机工作区尚未就绪。");
    location.replace(address.href);
  } catch (error) {
    message.textContent = String(error);
    failure.hidden = false;
    retry.focus();
  }
}
retry.addEventListener("click", openWorkspace);
void openWorkspace();
