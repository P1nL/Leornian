export interface FoldTarget {
  rect: DOMRect
  /** The orb to land on; absent while a new thread's orb is still mounting. */
  orb: HTMLElement | null
}

export function foldIntoOrb(
  panel: HTMLElement,
  host: HTMLElement,
  locate: () => FoldTarget | null,
  close: () => void
) {
  const from = panel.getBoundingClientRect()
  const ghost = panel.cloneNode(true) as HTMLElement
  ghost.classList.add('dt-note-fold-ghost')
  ghost.setAttribute('aria-hidden', 'true')
  ghost.inert = true
  Object.assign(ghost.style, {
    left: `${from.left}px`,
    top: `${from.top}px`,
    width: `${from.width}px`,
    height: `${from.height}px`,
  })
  host.appendChild(ghost)
  // A clone starts scrolled to the top; keep the transcript where it was read.
  const originals = panel.querySelectorAll('*')
  const copies = ghost.querySelectorAll('*')
  originals.forEach((el, i) => {
    if (el.scrollTop) copies[i].scrollTop = el.scrollTop
  })
  panel.style.visibility = 'hidden'

  // The card starts collapsing at once, toward where the orb is now; waiting
  // for the page to settle would leave it hanging over the reflowing text.
  const estimate = locate()
  const ex = estimate ? estimate.rect.left + estimate.rect.width / 2 : from.left
  const ey = estimate ? estimate.rect.top + estimate.rect.height / 2 : from.top + from.height / 2
  // Collapse toward the point of the panel nearest the orb, so the card
  // reads as drawn into it rather than shrinking in place.
  const ox = Math.min(Math.max(ex - from.left, 0), from.width)
  const oy = Math.min(Math.max(ey - from.top, 24), from.height - 24)
  const sx = from.left + ox
  const sy = from.top + oy
  const aim = (rect: DOMRect) => {
    ghost.style.setProperty('--fold-x', `${rect.left + rect.width / 2 - sx}px`)
    ghost.style.setProperty('--fold-y', `${rect.top + rect.height / 2 - sy}px`)
  }
  if (estimate) aim(estimate.rect)
  const track = panel.parentElement
  const resize = track && new ResizeObserver(() => {
    const target = locate()
    if (target) aim(target.rect)
  })
  if (track && resize) resize.observe(track)
  ghost.style.transformOrigin = `${ox}px ${oy}px`
  const collapse = ghost.animate(
    [
      { transform: 'translate(0, 0) scale(1)', opacity: 1, filter: 'blur(0px)' },
      {
        transform: 'translate(calc(var(--fold-x, 0px) * .4), calc(var(--fold-y, 0px) * .4)) scale(0.6)',
        opacity: 0.75,
        filter: 'blur(1px)',
        offset: 0.45,
      },
      {
        transform: 'translate(var(--fold-x, 0px), var(--fold-y, 0px)) scale(0.05)',
        opacity: 0,
        filter: 'blur(8px)',
      },
    ],
    { duration: 380, easing: 'cubic-bezier(0.3, 0, 0.2, 1)', fill: 'forwards' }
  )
  const dispose = () => {
    resize?.disconnect()
    ghost.remove()
  }
  void collapse.finished.then(dispose, dispose)
  // Unmount the panel only once the collapse is running on the compositor:
  // the page's re-render then cannot hold its first frames back.
  void collapse.ready.then(close, close)
}
