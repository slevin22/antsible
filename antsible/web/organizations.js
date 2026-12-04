// The Organizations page: every organization this person may enter, and, for instance
// administrators, making and deleting them.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                         from "./backdrop.js";
import { pageParts, setText }                    from "./dom.js";
import { plural }                                from "./format.js";
import { drawNavbar }                            from "./navbar.js";
import { chosenOrganization, readOrganizations } from "./orgs.js";
import { drawOrganizations }                     from "./orgsform.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["count", "organizations"]);


// =============================================================================
// Entry point
// =============================================================================

async function start() {
  drawNavbar("organizations");
  drawBackdrops();
  const orgs = await readOrganizations();
  // Settles the organization in the address, so the bar and links keep it.
  chosenOrganization(orgs.organizations);
  setText(page.count, plural(orgs.organizations.length, "organization"));
  drawOrganizations(page.organizations, orgs);
}

start().catch((error) => setText(page.count, `Organizations could not be read: ${error.message}`));
