# Antsible's .rpm: the shared layout from packaging/install-tree.sh, built without a network
# (COPR builds offline), with the bundled Python packages taken from packaging/vendor/.
#
# Fedora 43 and newer, and RHEL / AlmaLinux / Rocky 9 and 10. EL9's own Python is 3.9, too
# old, so there the package runs on python3.12 from AppStream.

# =============================================================================
# Per-distribution Python
# =============================================================================

%if 0%{?rhel} == 9
%global antsible_python   /usr/bin/python3.12
%global python_prefix     python3.12
%else
%global antsible_python   /usr/bin/python3
%global python_prefix     python3
%endif

# The launchers point at the bundled code by path; nothing here is a Python module for the
# system's interpreter, so the automatic Python dependencies and bytecode do not apply.
%global __requires_exclude_from ^/usr/lib/antsible/lib/.*$
%global __provides_exclude_from ^/usr/lib/antsible/lib/.*$
%global _python_bytecompile_extra 0
%global __brp_python_bytecompile %{nil}


# =============================================================================
# Package
# =============================================================================

Name:           antsible
Version:        0.10.0
Release:        1%{?dist}
Summary:        Web front end for running Ansible playbooks as a team
License:        AGPL-3.0-or-later AND GPL-3.0-or-later AND BSD-3-Clause AND ISC AND (Apache-2.0 OR BSD-2-Clause) AND MIT AND OFL-1.1
Source0:        %{name}-%{version}.tar.gz
Source1:        %{name}-sysusers.conf
BuildArch:      noarch

BuildRequires:  %{antsible_python}
BuildRequires:  systemd-rpm-macros
BuildRequires:  tar
BuildRequires:  gzip

Requires:       %{antsible_python}
Requires:       %{python_prefix}-pyyaml >= 6.0
Requires:       %{python_prefix}-cryptography >= 41.0
Requires:       git-core
Requires:       openssh-clients
Requires:       pam
Requires:       shadow-utils
Requires:       systemd
%{?sysusers_requires_compat}

Recommends:     podman
Recommends:     shadow-utils-subid
Recommends:     sshpass
# 1Password's op, from 1Password's own repository when it has been added (it is in no
# distribution's), for credentials kept in 1Password.
Recommends:     1password-cli
# LDAP and OpenID Connect sign-in. EL9 has neither for python3.12; there they are installed
# with pip, as the Guide says.
%if 0%{?rhel} != 9
Recommends:     python3-ldap
Recommends:     python3-jwt
%endif

%description
Antsible runs Ansible playbooks from Git projects for a team, with live logs, surveys,
schedules, workflows, a credential vault and sign-in through PAM, LDAP or OpenID Connect.

It bundles a pinned ansible-core and runs as the antsible user under systemd. Configuration
lives in /etc/antsible and state in /var/lib/antsible.


# =============================================================================
# Build
# =============================================================================

%prep
%autosetup

%build
# Nothing to compile: bytecode is made on the installed system, for the Python there.

%install
sh packaging/install-tree.sh %{buildroot} %{antsible_python}


# =============================================================================
# Scriptlets
# =============================================================================

%pre
%sysusers_create_compat %{SOURCE1}

%post
/usr/lib/antsible/post-install
%systemd_post antsible.service
# Started on first install, so the setup code is waiting in the journal; upgrades restart it
# in %%postun instead.
if [ "$1" -eq 1 ] && [ -d /run/systemd/system ]; then
    systemctl enable --now antsible.service >/dev/null 2>&1 || :
fi

%preun
%systemd_preun antsible.service
if [ "$1" -eq 0 ]; then
    find /usr/lib/antsible/lib -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || :
fi

%postun
%systemd_postun_with_restart antsible.service
# The drop-in that points the service at the sealed key goes with the package; the key itself,
# like the rest of /etc/antsible, is kept.
if [ "$1" -eq 0 ]; then
    rm -rf /etc/systemd/system/antsible.service.d
fi


# =============================================================================
# Files
# =============================================================================

%files
%license /usr/share/licenses/antsible/
/usr/bin/antsible*
/usr/bin/ants-*
/usr/lib/antsible/
%{_unitdir}/antsible.service
%{_sysusersdir}/antsible.conf
%dir %attr(0750, antsible, antsible) /etc/antsible
%dir %attr(3770, antsible, antsible) /var/lib/antsible-runs


%changelog
* Fri Dec 04 2026 Antsible maintainers <maintainers@antsible.invalid> - 0.10.0-1
- Groups and rules for inventories, Auto interpret, public artifacts, the audits' fixes

* Thu Dec 03 2026 Antsible maintainers <maintainers@antsible.invalid> - 0.9.0-1
- First release candidate: .deb, .rpm and container image
