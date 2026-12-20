/** An iframe has a separate CSS cascade. Reuse the host's compiled DT styles,
 * including its font faces, between the course base and its view-specific CSS. */
export function connectHostAppearance() {
  const frame = window.frameElement as HTMLIFrameElement | null;
  const root = document.documentElement;
  if (!frame) return;
  const host = frame.ownerDocument;
  const base = document.querySelector("link[data-course-base]");
  const sheets = new Map<string, HTMLLinkElement>();
  function syncSheets() {
    const urls = Array.from(host.querySelectorAll<HTMLLinkElement>('link[rel~="stylesheet"]'),
      link => new URL(link.href)).filter(url => url.origin === location.origin && url.pathname.startsWith("/_next/static/"))
      .map(url => url.href);
    for (const [href, link] of sheets) {
      if (!urls.includes(href)) { link.remove(); sheets.delete(href); }
    }
    let previous: Element | null = base;
    for (const href of urls) {
      let link = sheets.get(href);
      if (!link) {
        link = document.createElement("link");
        link.rel = "stylesheet"; link.href = href;
        sheets.set(href, link);
      }
      if (previous) {
        if (previous.nextElementSibling !== link) previous.after(link);
      } else if (!link.isConnected) document.head.prepend(link);
      previous = link;
    }
  }
  function syncTheme() {
    const html = host.documentElement;
    root.className = html.className;
    root.lang = html.lang;
    for (const name of ["--learning-font-scale", "--learning-line-height"]) {
      const value = html.style.getPropertyValue(name);
      if (value) root.style.setProperty(name, value);
      else root.style.removeProperty(name);
    }
    if (html.dataset.uiLayout) root.dataset.uiLayout = html.dataset.uiLayout;
    else delete root.dataset.uiLayout;
  }
  syncTheme(); syncSheets();
  const theme = new MutationObserver(syncTheme);
  theme.observe(host.documentElement, { attributes: true, attributeFilter: ["class", "lang", "style", "data-ui-layout"] });
  const css = new MutationObserver(syncSheets);
  css.observe(host.head, { childList: true, subtree: true, attributeFilter: ["href", "rel"] });
  return () => {
    theme.disconnect(); css.disconnect();
    for (const link of sheets.values()) link.remove();
  };
}

export function sizeCourseFrame(view: string) {
  document.documentElement.dataset.courseView = view;
  const frame = window.frameElement as HTMLIFrameElement | null;
  if (!frame || view === "study") return;
  const content = document.getElementById("root")!;
  const size = new ResizeObserver(() => {
    frame.style.height = `${Math.ceil(content.getBoundingClientRect().height)}px`;
  });
  size.observe(content);
  return () => { size.disconnect(); frame.style.removeProperty("height"); };
}
