// Settings filled in from a few answers. Nothing here touches the page.

// =============================================================================
// Constants
// =============================================================================

const DOMAIN = /^[a-z0-9-]+(\.[a-z0-9-]+)+$/i;
const HOST   = /^[a-z0-9.-]+$/i;

// Follows groups inside groups. Only Active Directory understands this rule.
const NESTED_MEMBER = "member:1.2.840.113556.1.4.1941:";


// =============================================================================
// Core logic
// =============================================================================

// LDAP settings for a domain. The server is a domain controller's full name, because that is
// the name on its certificate; the search account may be given without its domain.
export function activeDirectory({ domain, controller, account }) {
  if (!DOMAIN.test(domain))   throw new Error("Enter the domain, such as example.com.");
  if (!HOST.test(controller)) throw new Error("Enter a domain controller, such as dc1.example.com.");

  const server = controller.includes(".") ? controller : `${controller}.${domain}`;
  const base   = domain.split(".").map((label) => `DC=${label}`).join(",");
  const bind   = !account || /[@=\\]/.test(account) ? account : `${account}@${domain}`;
  const name   = "(|(sAMAccountName={username})(userPrincipalName={username}))";
  return {
    enabled             : true,
    url                 : `ldaps://${server}`,
    start_tls           : false,
    bind_dn             : bind,
    user_base           : base,
    user_filter         : `(&(objectCategory=person)(objectClass=user)${name})`,
    username_attribute  : "sAMAccountName",
    group_base          : base,
    group_filter        : `(&(objectCategory=group)(${NESTED_MEMBER}={dn}))`,
    group_name_attribute: "sAMAccountName",
  };
}
