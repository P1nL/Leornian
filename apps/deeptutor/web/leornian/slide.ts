export const shelfEase: [number, number, number, number] = [0.32, 0.08, 0.24, 1];
export const slideEase = "cubic-bezier(.32, .08, .24, 1)";
export const motionQuery = "(prefers-reduced-motion: reduce)";

export function slide(incoming: HTMLElement, outgoing: HTMLElement | null, direction: number,
  start: number, interrupted: boolean, done: () => void, header?: HTMLElement | null) {
  const horizontal = direction !== 0;
  const width = horizontal ? incoming.getBoundingClientRect().width : 0;
  const position = (offset: number) => ({
    transform: horizontal ? `translateX(${direction * width * offset}px)` : `translateY(${-100 * offset}%)`,
  });
  const timing: KeyframeAnimationOptions = {
    duration: (horizontal ? 300 : 320) * Math.max(.45, start),
    delay: interrupted ? 55 : 0,
    easing: slideEase,
    fill: "both",
  };
  const enter = incoming.animate([position(start), position(0)], timing);
  const exit = horizontal && outgoing?.animate([position(start - 1), position(-1)], timing);
  const bar = header?.animate([position(start), position(0)], timing);
  let active = true;
  const cancel = () => {
    active = false;
    enter.cancel();
    if (exit) exit.cancel();
    bar?.cancel();
  };
  void enter.finished.then(() => {
    if (!active) return;
    active = false;
    enter.cancel();
    bar?.cancel();
    done();
  }, () => {});
  return {
    direction, cancel,
    remaining: () => start * (1 - (enter.effect?.getComputedTiming().progress ?? 0)),
  };
}
