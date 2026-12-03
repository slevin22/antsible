"""The project's ansible.cfg, through an allowlist (docs/SECURITY.md, section 3).

A repository's own ``ansible.cfg`` would apply to every run started in it, and some settings can
write the log, with its secrets, to a file of the project's choosing (``log_path``), load code
from paths outside the project (plugin paths), run a local command (``ssh_args`` with a
ProxyCommand), ask for input, or stop checking certificates. So Antsible writes the
configuration Ansible uses itself, in the run's private folder: only settings reviewed as safe
are kept, every other one (including any a later ansible-core adds) is dropped and named on the
template, and an organization's administrators may allow more for one project by name
(``ansible_cfg: { allow: [section.key] }`` in its project.yml).

``REFUSED`` lists every other setting ansible-core 2.16 to 2.21 knows; a test compares it with
the installed version's, so an upgrade that adds a setting fails until it is reviewed here.
"""

# =============================================================================
# Imports
# =============================================================================

import configparser

from dataclasses import dataclass, field
from pathlib     import Path


# =============================================================================
# Constants
# =============================================================================

CONFIG_NAME = "ansible.cfg"
MAX_BYTES   = 256 * 1024
FALSE_WORDS = frozenset({"false", "no", "0", "off", "n", "f"})

# Reviewed as safe for any project: how plays run and what they show, never where files go,
# what code loads, or what runs on this server.
ALLOWED = frozenset({
    "defaults.action_warnings", "defaults.allow_broken_conditionals", "defaults.any_errors_fatal",
    "defaults.callback_format_pretty", "defaults.callback_result_format",
    "defaults.callback_result_indentation", "defaults.callback_result_yaml_line_width",
    "defaults.check_mode_markers", "defaults.collections_on_ansible_version_mismatch",
    "defaults.cow_selection", "defaults.deprecation_warnings", "defaults.devel_warning",
    "defaults.display_failed_stderr", "defaults.display_included_hosts",
    "defaults.display_ok_hosts", "defaults.display_skipped_hosts", "defaults.duplicate_dict_key",
    "defaults.error_on_missing_handler", "defaults.error_on_undefined_vars",
    "defaults.force_handlers", "defaults.force_valid_group_names", "defaults.forks",
    "defaults.gather_subset", "defaults.gather_timeout", "defaults.gathering",
    "defaults.hash_behaviour", "defaults.host_key_checking", "defaults.inject_facts_as_vars",
    "defaults.internal_poll_interval", "defaults.interpreter_python",
    "defaults.invalid_task_attribute_failed", "defaults.jinja2_native",
    "defaults.jinja2_native_warning", "defaults.localhost_warning", "defaults.max_diff_size",
    "defaults.module_compression", "defaults.module_strict_utf8_response", "defaults.no_log",
    "defaults.no_target_syslog", "defaults.nocows", "defaults.null_representation",
    "defaults.poll_interval", "defaults.precedence", "defaults.private_role_vars",
    "defaults.remote_port", "defaults.remote_user", "defaults.run_vars_plugins",
    "defaults.show_custom_stats", "defaults.show_per_host_start",
    "defaults.show_task_path_on_failure", "defaults.strategy",
    "defaults.string_conversion_action", "defaults.system_warnings", "defaults.task_timeout",
    "defaults.timeout", "defaults.transport", "defaults.use_persistent_connections",
    "defaults.verbosity", "defaults.win_async_startup_timeout",
    "defaults.worker_session_isolation", "defaults.yaml_valid_extensions", "diff.always",
    "diff.context", "inventory.any_unparsed_is_failed", "inventory.enable_plugins",
    "inventory.host_pattern_mismatch", "inventory.ignore_extensions", "inventory.ignore_patterns",
    "inventory.inventory_unparsed_warning", "inventory.unparsed_is_failed",
    "persistent_connection.command_timeout", "persistent_connection.connect_retry_timeout",
    "persistent_connection.connect_timeout", "privilege_escalation.agnostic_become_prompt",
    "privilege_escalation.become", "privilege_escalation.become_allow_same_user",
    "privilege_escalation.become_flags", "privilege_escalation.become_method",
    "privilege_escalation.become_user", "ssh_connection.host_key_checking",
    "ssh_connection.pipelining", "ssh_connection.retries", "ssh_connection.scp_if_ssh",
    "ssh_connection.sftp_batch_mode", "ssh_connection.timeout", "ssh_connection.transfer_method",
    "ssh_connection.usetty", "tags.run", "tags.skip",
})

# Reviewed and refused: kept out unless an organization allows one for a project by name.
REFUSED = frozenset({
    "callback_tree.directory", "colors.changed", "colors.console_prompt", "colors.debug",
    "colors.deprecate", "colors.diff_add", "colors.diff_lines", "colors.diff_remove",
    "colors.doc_constant", "colors.doc_deprecated", "colors.doc_link", "colors.doc_module",
    "colors.doc_plugin", "colors.doc_reference", "colors.error", "colors.highlight",
    "colors.included", "colors.ok", "colors.skip", "colors.unreachable", "colors.verbose",
    "colors.warn", "connection.pipelining", "connection.retries", "connection.ssh_agent",
    "connection.ssh_agent_executable", "connection.ssh_agent_key_lifetime",
    "defaults.action_plugins", "defaults.admin_users", "defaults.allow_embedded_templates",
    "defaults.allow_unsafe_lookups", "defaults.allow_world_readable_tmpfiles",
    "defaults.ansible_managed", "defaults.ask_pass", "defaults.ask_vault_pass",
    "defaults.async_dir", "defaults.become_password_file", "defaults.become_plugins",
    "defaults.bin_ansible_callbacks", "defaults.cache_plugins", "defaults.callback_plugins",
    "defaults.callbacks_enabled", "defaults.cliconf_plugins", "defaults.collections_path",
    "defaults.collections_paths", "defaults.collections_scan_sys_path",
    "defaults.common_remote_group", "defaults.connection_password_file",
    "defaults.connection_plugins", "defaults.cowpath", "defaults.cowsay_enabled_stencils",
    "defaults.debug", "defaults.display_args_to_stdout", "defaults.display_traceback",
    "defaults.doc_fragment_plugins", "defaults.docsite_root_url", "defaults.editor",
    "defaults.enable_task_debugger", "defaults.executable", "defaults.fact_caching",
    "defaults.fact_caching_connection", "defaults.fact_caching_prefix",
    "defaults.fact_caching_timeout", "defaults.fact_path", "defaults.facts_modules",
    "defaults.filter_plugins", "defaults.force_color", "defaults.home",
    "defaults.httpapi_plugins", "defaults.inject_invocation", "defaults.inventory",
    "defaults.inventory_ignore_extensions", "defaults.inventory_ignore_patterns",
    "defaults.inventory_plugins", "defaults.jinja2_extensions", "defaults.keep_remote_files",
    "defaults.library", "defaults.local_tmp", "defaults.log_filter", "defaults.log_path",
    "defaults.log_verbosity", "defaults.lookup_plugins", "defaults.module_args",
    "defaults.module_ignore_exts", "defaults.module_name", "defaults.module_utils",
    "defaults.netconf_plugins", "defaults.network_group_modules", "defaults.nocolor",
    "defaults.old_plugin_cache_clear", "defaults.pager", "defaults.pipelining",
    "defaults.playbook_dir", "defaults.playbook_vars_root", "defaults.plugin_filters_cfg",
    "defaults.private_key_file", "defaults.python_module_rlimit_nofile", "defaults.remote_tmp",
    "defaults.retry_files_enabled", "defaults.retry_files_save_path", "defaults.roles_path",
    "defaults.stdout_callback", "defaults.strategy_plugins", "defaults.su",
    "defaults.syslog_facility", "defaults.system_tmpdirs", "defaults.target_log_info",
    "defaults.task_debugger_ignore_errors", "defaults.terminal_plugins", "defaults.test_plugins",
    "defaults.validate_action_group_metadata", "defaults.vars_plugins",
    "defaults.vars_plugins_enabled", "defaults.vault_encrypt_identity",
    "defaults.vault_encrypt_salt", "defaults.vault_identity", "defaults.vault_identity_list",
    "defaults.vault_id_match", "defaults.vault_password_file", "defaults.verbose_to_stderr",
    "galaxy.cache_dir", "galaxy.collection_skeleton", "galaxy.collection_skeleton_ignore",
    "galaxy.collections_path_warning", "galaxy.disable_gpg_verify", "galaxy.display_progress",
    "galaxy.gpg_keyring", "galaxy.ignore_certs", "galaxy.ignore_signature_status_codes",
    "galaxy.required_valid_signature_count", "galaxy.role_skeleton",
    "galaxy.role_skeleton_ignore", "galaxy.server", "galaxy.server_list", "galaxy.server_timeout",
    "galaxy.token_path", "inventory.cache", "inventory.cache_connection",
    "inventory.cache_plugin", "inventory.cache_prefix", "inventory.cache_timeout",
    "inventory.export", "inventory_plugin_generator.use_extra_vars",
    "inventory_plugin_script.always_show_stderr", "inventory_plugins.use_extra_vars",
    "inventory_plugin_yaml.yaml_valid_extensions", "jinja2.dont_type_filters",
    "netconf_connection.ssh_config", "paramiko_connection.banner_timeout",
    "paramiko_connection.host_key_auto_add", "paramiko_connection.host_key_checking",
    "paramiko_connection.look_for_keys", "paramiko_connection.private_key_file",
    "paramiko_connection.proxy_command", "paramiko_connection.pty",
    "paramiko_connection.record_host_keys", "paramiko_connection.remote_port",
    "paramiko_connection.remote_user", "paramiko_connection.timeout",
    "paramiko_connection.use_rsa_sha2_algorithms",
    "persistent_connection.ansible_connection_path", "persistent_connection.control_path_dir",
    "powershell.async_dir", "powershell.remote_tmp", "privilege_escalation.become_ask_pass",
    "privilege_escalation.become_exe", "runas_become_plugin.flags",
    "runas_become_plugin.password", "runas_become_plugin.user", "selinux.libvirt_lxc_noseclabel",
    "selinux.special_context_filesystems", "ssh_connection.control_path",
    "ssh_connection.control_path_dir", "ssh_connection.password_mechanism",
    "ssh_connection.pkcs11_provider", "ssh_connection.scp_executable",
    "ssh_connection.scp_extra_args", "ssh_connection.sftp_executable",
    "ssh_connection.sftp_extra_args", "ssh_connection.ssh_args", "ssh_connection.ssh_common_args",
    "ssh_connection.ssh_executable", "ssh_connection.ssh_extra_args",
    "ssh_connection.sshpass_prompt", "ssh_connection.verbosity", "su_become_plugin.executable",
    "su_become_plugin.flags", "su_become_plugin.localized_prompts", "su_become_plugin.password",
    "su_become_plugin.user", "sudo_become_plugin.chdir", "sudo_become_plugin.executable",
    "sudo_become_plugin.flags", "sudo_become_plugin.password", "sudo_become_plugin.user",
    "url_lookup.agent", "url_lookup.ca_path", "url_lookup.ciphers", "url_lookup.follow_redirects",
    "url_lookup.force", "url_lookup.force_basic_auth", "url_lookup.timeout",
    "url_lookup.unix_socket", "url_lookup.unredirected_headers", "url_lookup.use_gssapi",
    "url_lookup.use_netrc", "vars_host_group_vars.stage", "winrm.kinit_env_vars",
})

# Allowed, but worth saying on the template when turned off.
WARN_WHEN_OFF = {
    "defaults.host_key_checking"      : "Host keys are not checked (from ansible.cfg).",
    "ssh_connection.host_key_checking": "Host keys are not checked (from ansible.cfg).",
}


# =============================================================================
# Types
# =============================================================================

@dataclass
class ProjectConfig:
    """What a repository's ansible.cfg gives a run, and what it does not."""

    kept    : dict[str, dict[str, str]] = field(default_factory=dict)
    ignored : list[str]                 = field(default_factory=list)
    warnings: list[str]                 = field(default_factory=list)


# =============================================================================
# Core Logic
# =============================================================================

def read_project_config(root: Path, allowed_here: tuple[str, ...] = ()) -> ProjectConfig:
    """The settings of ``root/ansible.cfg`` a run may have. ``allowed_here`` are those the
    project's organization allowed it beyond the reviewed list."""
    found = ProjectConfig()
    path  = root / CONFIG_NAME
    try:
        if path.is_symlink() and not path.resolve().is_relative_to(root.resolve()):
            # A link out of the repository could read any INI file the server can.
            found.ignored.append(f"{CONFIG_NAME} (it links outside the repository)")
            return found
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return found
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return found
    parser = configparser.ConfigParser(interpolation=None, strict=False, default_section="\0")
    try:
        parser.read_string(text)
    except configparser.Error:
        found.ignored.append("ansible.cfg (it could not be read)")
        return found
    allowed = ALLOWED | frozenset(allowed_here)
    for section in parser.sections():
        for key, value in parser.items(section, raw=True):
            name = f"{section.strip().lower()}.{key.strip().lower()}"
            if name not in allowed:
                found.ignored.append(name)
                continue
            found.kept.setdefault(section.strip().lower(), {})[key.strip().lower()] = value
            if name in WARN_WHEN_OFF and value.strip().lower() in FALSE_WORDS:
                found.warnings.append(WARN_WHEN_OFF[name])
    found.warnings = sorted(set(found.warnings))
    return found


def write_config(private: Path, config: ProjectConfig) -> Path:
    """Write the configuration a run uses into its private folder; returns its path."""
    lines = ["# Written by Antsible for this run: the project's reviewed settings only."]
    for section, values in config.kept.items():
        lines.append(f"[{section}]")
        lines += [f"{key} = {value}" for key, value in values.items()
                  if "\n" not in value and "\r" not in value]
    path = private / CONFIG_NAME
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path
