// Replaying a finished run: what the page would have been sent at a moment during it. Each frame
// is shaped like a live update, so the page draws a replay exactly as it drew the run itself.
// Nothing here touches the page.

// =============================================================================
// Constants
// =============================================================================

// However long a run took, its replay lasts at most this long.
export const REPLAY_SECONDS = 20;

const NOT_YET_SAID = { status: "running", ended: null, summary: "", latest: "", latestAt: null };


// =============================================================================
// Core logic
// =============================================================================

// How many times faster than real time a run replays.
export function replaySpeed(run) {
  const seconds = (run.ended ?? run.started) - run.started;
  return Math.max(1, seconds / REPLAY_SECONDS);
}

// The run as it stood at ``at``: hosts that had started a task, those that had finished it with
// their results, and the log lines written by then. ``full`` and ``fullLog`` are the finished
// run's state and log, as the server sends them from the start.
export function replayFrame(full, fullLog, at, version) {
  const finished = at >= full.run.ended;
  const cells    = full.cells
    .filter((cell) => cell.started !== null && cell.started <= at)
    .map((cell) => (cell.ended !== null && cell.ended <= at ? cell : { ...cell, ...NOT_YET_SAID }));

  const tasks = new Set(cells.map((cell) => cell.task));
  const plays = new Set(full.tasks.filter((task) => tasks.has(task.id)).map((task) => task.play));
  const said  = new Set(cells.filter((cell) => cell.status !== "running").map((cell) => cell.id));

  const groups = fullLog.groups
    .filter((group) => (group.task ? tasks.has(group.task) : plays.has(group.id) || finished))
    .map((group) => ({ ...group, lines: group.lines.filter(([, , cell]) => !cell || said.has(cell)) }));
  const shown = new Set(groups.map((group) => group.id));

  return {
    update: {
      version,
      now  : at,
      run  : finished ? full.run : { ...full.run, outcome: "running", ended: null, totals: {} },
      plays: full.plays.filter((play) => plays.has(play.id)),
      tasks: full.tasks.filter((task) => tasks.has(task.id)),
      cells,
    },
    log: { version, order: fullLog.order.filter((id) => shown.has(id)), groups },
  };
}
