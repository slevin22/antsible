// The words the Artifacts page uses where they depend on what the artifacts are: a count of
// names and versions, and what removing a version takes with it.

// =============================================================================
// Imports
// =============================================================================

import { plural } from "./format.js";


// =============================================================================
// Core logic
// =============================================================================

// "1 artifact, 8 versions": the names kept and the versions under them.
export function countText(artifacts) {
  const versions = artifacts.reduce((total, item) => total + item.versions.length, 0);
  return `${plural(artifacts.length, "artifact")}, ${plural(versions, "version")}`;
}

// The templates that use a version, as "Deploy and Backup" (or "Deploy, Backup and Check");
// empty when none is known.
export function userNames(row) {
  const names = (row.used_by ?? []).map((user) => user.name);
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

// What removing one version, or several, means. A public version's link stops working; a
// project's version fails the runs that ask for it, and the templates known to use it are named.
export function removeWords(rows, isPublic) {
  if (isPublic) return "Their links stop working. This cannot be undone.";
  const users = [...new Set(rows.flatMap((row) => (row.used_by ?? []).map((user) => user.name)))];
  const names = userNames({ used_by: users.map((name) => ({ name })) });
  return `${names ? `${names} ${users.length === 1 ? "uses" : "use"} ${rows.length === 1 ? "it" : "these"}. ` : ""}Runs that ask for ${rows.length === 1 ? "this version" : "these versions"} will fail. This cannot be undone.`;
}
