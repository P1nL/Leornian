const revision = page => page.querySelector('meta[name="course-pane-build"]')?.content;
const loaded = revision(document);

async function checkPane() {
  if (!document.hidden) {
    try {
      const response = await fetch(location.pathname, { cache: "no-store" });
      if (response.ok) {
        const content = new DOMParser().parseFromString(await response.text(), "text/html");
        const next = revision(content);
        if (next && next !== loaded) {
          location.reload();
          return;
        }
      }
    } catch {}
  }
  setTimeout(checkPane, 1200);
}

if (loaded) setTimeout(checkPane, 1200);
