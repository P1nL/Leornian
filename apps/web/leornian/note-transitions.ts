import { motionQuery, slideEase } from "./slide";

export function observeNoteBlocks(root: HTMLElement | null) {
  if (!root || !root.animate) return;
  const preference = window.matchMedia(motionQuery);
  const block = (node: Node): node is HTMLElement =>
    node instanceof HTMLElement && node.matches(".bn-block-outer[data-id]");
  const observer = new MutationObserver(records => {
    if (preference.matches) return;
    const added: HTMLElement[] = [];
    const removed = new Set<string | undefined>();
    for (const record of records) {
      if (!(record.target instanceof Element) || !record.target.matches(".bn-block-group")) continue;
      for (const node of record.removedNodes) if (block(node)) removed.add(node.dataset.id);
      for (const node of record.addedNodes) if (block(node)) added.push(node);
    }
    const fresh = added.filter(node => !removed.has(node.dataset.id) && root.contains(node));
    if (fresh.length !== 1) return;
    const row = fresh[0];
    const height = row.offsetHeight;
    if (!height) return;
    const animation = row.animate([
      { height: "0px", translate: "0 -6px" }, { height: `${height}px`, translate: "0 0" },
    ], { duration: 180, easing: slideEase });
    const release = () => animation.cancel();
    const cleanup = () => root.removeEventListener("beforeinput", release);
    root.addEventListener("beforeinput", release, { once: true });
    void animation.finished.then(cleanup, cleanup);
  });
  observer.observe(root, { childList: true, subtree: true });
  return () => observer.disconnect();
}

export function updateNoteTable(root: HTMLElement | null | undefined, id: string, action: string, update: () => void) {
  if (!root || (action !== "Add row" && action !== "Add column") || window.matchMedia(motionQuery).matches) {
    update();
    return;
  }
  const locate = () => root.querySelector<HTMLElement>(`.bn-block-outer[data-id="${CSS.escape(id)}"]`);
  const before = locate();
  const table = before?.querySelector("table");
  if (!before?.animate || !table) {
    update();
    return;
  }
  const height = before.getBoundingClientRect().height;
  const rows = table.rows.length;
  const widths = Array.from(table.querySelectorAll("col"), column => column.getBoundingClientRect().width);
  update();
  const after = locate();
  const next = after?.querySelector("table");
  if (!after || !next) return;
  const timing = { duration: 220, easing: slideEase };
  if (action === "Add row" && next.rows.length > rows) {
    const end = after.getBoundingClientRect().height;
    after.animate([{ height: `${height}px`, overflow: "clip" }, { height: `${end}px`, overflow: "clip" }], timing);
  }
  if (action === "Add column") {
    const columns = Array.from(next.querySelectorAll("col"));
    const ends = columns.map(column => column.getBoundingClientRect().width);
    if (columns.length === widths.length + 1) {
      columns.forEach((column, index) => column.animate([
        { width: `${widths[index] ?? 0}px` }, { width: `${ends[index]}px` },
      ], timing));
    }
    for (const row of next.rows) row.lastElementChild?.animate([
      { clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" },
    ], timing);
  }
}
