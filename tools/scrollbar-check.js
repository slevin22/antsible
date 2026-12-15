// Scrollbar check: run in the browser console on any Antsible page (or pass it to a browser
// tool) to list every visible scrollbar that runs into a rounded corner, of its own box or of
// a box around it. Panels keep their bars inside their curves by setting --bar-start and
// --bar-end (base.css) beside their border-radius; this finds a panel that forgot. Run it with
// the window short enough for the panels to scroll, and with any pop-up open. An empty list
// means every bar is inside its outline. Firefox's thin bars cannot be inset and are not checked.

// =============================================================================
// Helpers
// =============================================================================

(() => {
  // A length custom property of ``box``, in pixels. It is measured on a probe inside the box,
  // given the box's own value: the probe would otherwise have the default every element gets.
  const pixels = (box, name) => {
    const probe = document.createElement("div");
    probe.style.position   = "absolute";
    probe.style.visibility = "hidden";
    probe.style.height     = getComputedStyle(box).getPropertyValue(name).trim() || "0px";
    box.append(probe);
    const height = probe.getBoundingClientRect().height;
    probe.remove();
    return height;
  };

  const radius = (box, corner) => parseFloat(getComputedStyle(box)[`border${corner}Radius`]) || 0;

  // How far a strip ``width`` wide along the straight edge rises into a corner of ``r`` before
  // the curve leaves it: the room a bar needs at that end.
  const reach = (r, width) => (width >= r ? r : r - Math.sqrt(r * r - (r - width) * (r - width)));


  // ===========================================================================
  // Core logic
  // ===========================================================================

  const found = [];
  for (const box of document.querySelectorAll("*")) {
    const style = getComputedStyle(box);
    if (!/(auto|scroll)/.test(style.overflowY) || box.scrollHeight <= box.clientHeight + 1) continue;
    const rect = box.getBoundingClientRect();
    if (!rect.width || !rect.height) continue;
    const borderRight = parseFloat(style.borderRightWidth);
    const bar = rect.width - box.clientWidth - parseFloat(style.borderLeftWidth) - borderRight;
    // Overlay bars take no room and fade out; only bars that stand are checked.
    if (bar < 1) continue;
    const left   = rect.right - borderRight - bar;
    const top    = rect.top + parseFloat(style.borderTopWidth) + pixels(box, "--bar-start");
    const bottom = rect.bottom - parseFloat(style.borderBottomWidth) - pixels(box, "--bar-end");
    for (let outer = box; outer && outer !== document.documentElement; outer = outer.parentElement) {
      const edge = outer.getBoundingClientRect();
      for (const [corner, atTop] of [["TopRight", true], ["BottomRight", false]]) {
        const r = radius(outer, corner);
        if (r < 2 || edge.right - left > r || edge.right < left) continue;
        const needs = reach(r, edge.right - left);
        const has   = atTop ? top - edge.top : edge.bottom - bottom;
        if (has < needs - 1) {
          found.push({ scroller: box.id || box.className || box.tagName, corner,
                       of: outer === box ? "itself" : outer.id || outer.className || outer.tagName,
                       radius: Math.round(r), needs: Math.round(needs), has: Math.round(has) });
        }
      }
    }
  }
  return found;
})();
