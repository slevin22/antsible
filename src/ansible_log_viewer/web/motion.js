// Moving lines and scrolling without sudden jumps.

// =============================================================================
// Constants
// =============================================================================

const BLOCKS    = ".log-group, .lane-row, .latest-line";
const PARTS     = ".log-line";
const SHIFT_ID  = "shift";
const SHIFT_MS  = 160;
const CARRIED   = "data-carried";
const EDGE      = 2;
const UP_KEYS   = new Set(["ArrowUp", "PageUp", "Home"]);

const calm = window.matchMedia("(prefers-reduced-motion: reduce)");


// =============================================================================
// Helpers
// =============================================================================

function isInView(rect, view) {
  return rect.bottom > view.top && rect.top < view.bottom;
}

// Lines are measured only inside blocks that are in view, since a log can be very long.
function movingNodes(container) {
  const view   = container.getBoundingClientRect();
  const blocks = [...container.querySelectorAll(BLOCKS)]
    .filter((node) => isInView(node.getBoundingClientRect(), view));
  return blocks.flatMap((node) => [node, ...node.querySelectorAll(PARTS)]);
}

function topsOf(container, nodes) {
  const view = container.getBoundingClientRect();
  return new Map(nodes.map((node) => [node, node.getBoundingClientRect()])
    .filter(([, rect]) => isInView(rect, view))
    .map(([node, rect]) => [node, rect.top]));
}

function stopShifting(nodes) {
  for (const node of nodes) {
    for (const animation of node.getAnimations()) {
      if (animation.id === SHIFT_ID) animation.cancel();
    }
  }
}

function slide(node, distance) {
  const frames    = [{ transform: `translateY(${distance}px)` }, { transform: "none" }];
  const animation = node.animate(frames, { duration: SHIFT_MS, easing: "ease-out" });
  animation.id    = SHIFT_ID;

  // The mark is an attribute because redrawing a line rewrites its classes.
  node.toggleAttribute(CARRIED, true);
  animation.onfinish = () => node.toggleAttribute(CARRIED, false);
  animation.oncancel = animation.onfinish;
}

function fadeIn(node) {
  node.animate([{ opacity: 0 }, { opacity: 1 }], { duration: SHIFT_MS, easing: "ease-out" }).id = SHIFT_ID;
}


// =============================================================================
// Lines
// =============================================================================

// Note where lines appear to be, including any still sliding, then let them rest so that
// layout can be measured.
export function notePlaces(container) {
  const nodes  = movingNodes(container);
  const places = topsOf(container, nodes);
  stopShifting(nodes);
  return places;
}

// Slide lines from where they were to where they are now. A new line moves along with the
// line above it, so a group that moves up brings the new line in from below. A row inside a
// task that is also sliding moves only by the difference.
export function slideFrom(container, places) {
  if (calm.matches || ![...places.keys()].some((node) => node.isConnected)) return;

  const distances = new Map();
  let previous    = 0;
  for (const [node, after] of topsOf(container, movingNodes(container))) {
    if (places.has(node)) previous = places.get(node) - after;
    distances.set(node, previous);
  }
  for (const [node, distance] of distances) {
    const own = distance - (distances.get(node.parentElement.closest(BLOCKS)) ?? 0);
    if (Math.abs(own) >= 1)     slide(node, own);
    else if (!places.has(node)) fadeIn(node);
  }
}


// =============================================================================
// Scrolling
// =============================================================================

export function scrollBehavior() {
  return calm.matches ? "auto" : "smooth";
}

// Immediate, so that the view never lags behind its content. Sliding the lines afterwards is
// what makes the movement look smooth.
export function scrollToEnd(container) {
  container.scrollTop = container.scrollHeight;
}

// Call back when the viewer scrolls upward by any means. Wheel and keys are noticed at once, so
// that a redraw cannot pull the view back first; everything else is noticed as it scrolls. A
// view that only became shorter or longer has not been scrolled.
export function onScrollUp(container, action) {
  const canScroll = () => container.scrollHeight - container.clientHeight > EDGE && container.scrollTop > 0;
  container.addEventListener("wheel", (event) => {
    if (event.deltaY < 0 && canScroll()) action();
  }, { passive: true });
  container.addEventListener("keydown", (event) => {
    if (UP_KEYS.has(event.key) && canScroll()) action();
  });

  let last = container.scrollTop;
  container.addEventListener("scroll", () => {
    const top    = container.scrollTop;
    const below  = container.scrollHeight - container.clientHeight - top;
    const wentUp = top < last - 1 && below > EDGE;
    last = top;
    if (wentUp) action();
  });
}

// Call back whenever the visible area changes size, for whatever reason.
export function onResize(container, action) {
  new ResizeObserver(action).observe(container);
}
