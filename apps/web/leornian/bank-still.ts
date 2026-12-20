export function captureBankStill(page: HTMLElement) {
  const frame = page.querySelector("iframe");
  const source = frame?.contentDocument;
  const bank = source?.querySelector(".course-slide[aria-busy] .course-slide-still .dt-bank") ??
    source?.querySelector(".course-slide > :not(.course-slide-still) > .dt-bank");
  if (!frame || !source || !bank) return;

  const still = document.createElement("div");
  still.dataset.bankStill = "";
  still.inert = true;
  still.style.height = `${frame.offsetHeight}px`;
  still.style.overflow = "clip";
  const shadow = still.attachShadow({ mode: "open" });
  for (const sheet of Array.from(source.styleSheets)) {
    if (sheet.disabled || (sheet.href && new URL(sheet.href).origin !== location.origin)) continue;
    const style = document.createElement("style");
    style.textContent = Array.from(sheet.cssRules, rule => rule.cssText).join("\n").replaceAll(":root", "[data-bank-root]");
    shadow.append(style);
  }
  const html = document.importNode(source.documentElement, false);
  html.dataset.bankRoot = "";
  const body = document.importNode(source.body, false);
  const copy = document.importNode(bank, true);
  copy.querySelectorAll("iframe, object, embed, script, link, video, audio, input[type=password], input[type=file]").forEach(node => node.remove());
  copy.querySelectorAll("[autofocus]").forEach(node => node.removeAttribute("autofocus"));
  const canvases = copy.querySelectorAll("canvas");
  bank.querySelectorAll("canvas").forEach((canvas, index) => {
    if (canvas.width && canvas.height) canvases[index]?.getContext("2d")?.drawImage(canvas, 0, 0);
  });
  body.append(copy);
  html.append(body);
  shadow.append(html);
  return still;
}
