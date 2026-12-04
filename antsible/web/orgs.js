// Which organization the page is working in. It is carried in the address (?org=), so a link
// opens in the right one, and remembered in this browser for the next visit.

// =============================================================================
// Constants
// =============================================================================

const STORAGE   = "antsible-org";
const PARAMETER = "org";
const STAND_IN  = "default";


// =============================================================================
// Helpers
// =============================================================================

function stored() {
  try {
    return localStorage.getItem(STORAGE);
  } catch {
    return null;
  }
}

function remember(slug) {
  try {
    localStorage.setItem(STORAGE, slug);
  } catch {
    // The choice still applies to this page; it just will not be remembered.
  }
}


// =============================================================================
// Core logic
// =============================================================================

let reading = null;

const SIGNED_OUT = { instance: "", admin: false, organizations: [] };

// The organizations this person may enter, read once per page. Someone not yet signed in has
// none; the page sends them to sign in by itself.
export function readOrganizations() {
  reading ??= fetch("api/orgs", { headers: { Accept: "application/json" } }).then((response) => {
    if (response.status === 401) return SIGNED_OUT;
    if (!response.ok) throw new Error(`organizations could not be read (${response.status})`);
    return response.json();
  });
  return reading;
}

// The organization in the address if it is one of the person's, else the remembered one, else
// their first. Once settled it is written into the address, so links and reloads keep it.
export function chosenOrganization(organizations) {
  const slugs   = organizations.map((organization) => organization.slug);
  const address = new URL(location.href);
  const wanted  = [address.searchParams.get(PARAMETER), stored()];
  const chosen  = wanted.find((slug) => slugs.includes(slug)) ?? slugs[0] ?? "";
  if (hasOrganizations(organizations) && address.searchParams.get(PARAMETER) !== chosen) {
    address.searchParams.set(PARAMETER, chosen);
    history.replaceState(history.state, "", address);
  }
  return chosen;
}

// Whether there is anything to choose between: real organizations, not only the stand-in that
// exists when none are configured.
export function hasOrganizations(organizations) {
  return organizations.length > 1 || (organizations.length === 1 && organizations[0].slug !== STAND_IN);
}

// Open the same page in another organization. Runs and files differ between them, so the page
// starts afresh rather than keeping what it showed.
export function switchOrganization(slug) {
  remember(slug);
  const address = new URL(location.href);
  address.searchParams.set(PARAMETER, slug);
  address.hash = "";
  location.assign(address);
}

// An address with the organization added, for requests and links.
export function inOrganization(path, slug) {
  if (!slug) return path;
  return `${path}${path.includes("?") ? "&" : "?"}${PARAMETER}=${encodeURIComponent(slug)}`;
}

// What this person may write in an organization, by the rule saving uses: the organization's
// own files (a new project, an inventory read's schedule) and which projects' files. Pages offer
// only what can be saved; when it cannot be read, they offer nothing to make.
// Given a config file's path, ``file`` says whether that file may be saved.
export async function readWritable(slug, path = "") {
  try {
    const address = path ? `api/config/writable?${new URLSearchParams({ path })}` : "api/config/writable";
    const reply = await fetch(inOrganization(address, slug), { headers: { Accept: "application/json" } });
    if (reply.ok) return await reply.json();
  } catch {
    // Offers nothing, as below.
  }
  return { organization: false, projects: [], file: false };
}
