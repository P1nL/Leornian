/** Yield auxiliary HTTP connections to course streams and inactive tabs' foreground requests. */
export function watchWorkspaceEvents(
  url: string | null,
  receive: (event: MessageEvent) => void,
  refresh: () => void,
  retryMs: number,
) {
  let source: EventSource | undefined
  let fallback: ReturnType<typeof setInterval> | undefined
  const poll = () => {
    if (!document.hidden) refresh()
  }
  const startFallback = () => {
    fallback ??= setInterval(poll, retryMs)
  }
  const stopFallback = () => {
    clearInterval(fallback)
    fallback = undefined
  }
  const close = () => {
    source?.close()
    source = undefined
    stopFallback()
  }
  const open = () => {
    if (!url || document.hidden || source) return
    if (typeof EventSource === 'undefined') return startFallback()
    const active = new EventSource(url, { withCredentials: true })
    source = active
    active.onmessage = event => {
      if (source === active) receive(event)
    }
    active.onerror = () => {
      if (source === active) startFallback()
    }
    active.onopen = () => {
      if (source === active) stopFallback()
    }
  }
  const visibility = () => {
    if (document.hidden) return close()
    open()
    refresh()
  }
  open()
  window.addEventListener('focus', poll)
  document.addEventListener('visibilitychange', visibility)
  return () => {
    close()
    window.removeEventListener('focus', poll)
    document.removeEventListener('visibilitychange', visibility)
  }
}
