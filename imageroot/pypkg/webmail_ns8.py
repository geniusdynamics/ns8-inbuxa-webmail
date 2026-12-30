# Copyright (C) 2026 Genius Dynamics
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import subprocess
import sys

import agent
import agent.tasks
import webmail_config as config


def provider_action(module_id, action, fallback):
    try:
        result = agent.tasks.run(
            f"module/{module_id}", action, extra={"isNotificationHidden": True},
        )
        if result.get("exit_code") == 0 and isinstance(result.get("output"), type(fallback)):
            return result["output"]
    except Exception:
        # Older and non-Inbuxa providers may not offer these optional actions.
        pass
    return fallback


def discover(selected=None):
    rdb = agent.redis_connect(use_replica=True)
    providers = {}
    records = agent.list_service_providers(rdb, "jmap", "http", sortby="module_seq_desc")
    for record in records:
        uuid = record.get("module_uuid")
        module_id = record.get("module_id")
        if not uuid or not module_id or uuid in providers or (selected and uuid != selected):
            continue
        settings = provider_action(module_id, "get-configuration", {})
        domains = provider_action(module_id, "list-domains", [])
        host = settings.get("host")
        try:
            url = config.http_url(
                record.get("url") or settings.get("public_url") or (f"https://{host}" if host else ""),
                "mail_server",
            )
        except config.InvalidSetting:
            continue
        admin = settings.get("admin_url") or record.get("admin_url") or ""
        if admin:
            try:
                admin = config.http_url(admin, "admin_url")
            except config.InvalidSetting:
                admin = ""
        primary = settings.get("mail_domain") or record.get("domain") or ""
        names = [primary, *(row.get("domain") for row in domains if isinstance(row, dict))]
        providers[uuid] = {
            "module_uuid": uuid,
            "label": record.get("label") or record.get("ui_name") or module_id,
            "url": url,
            "adminUrl": admin,
            "domain": config.domain_key(primary) if isinstance(primary, str) else "",
            "domains": sorted({
                config.domain_key(name) for name in names
                if isinstance(name, str) and not name.startswith("_")
                and config.HOSTNAME.fullmatch(config.domain_key(name))
            }),
        }
    return providers


def resolve_provider(settings, allow_cached=False):
    if settings["server_mode"] == "manual":
        return {}
    uuid = settings["mail_server"]
    if not uuid:
        raise config.InvalidSetting("mail_server", "select_provider")
    try:
        found = discover(uuid).get(uuid)
    except Exception:
        found = None
    if found:
        return found
    cached = config.read_json(config.PROVIDER_FILE, {})
    if allow_cached and cached.get("module_uuid") == uuid:
        return cached
    raise config.InvalidSetting("mail_server", "provider_unavailable")


def invalid(error):
    agent.set_status("validation-failed")
    json.dump([{"field": error.field, "parameter": error.field, "error": error.code}], sys.stdout)
    raise SystemExit(2)


def render(settings, provider):
    os.makedirs("webmail-config", mode=0o700, exist_ok=True)
    return config.render(settings, provider)


def service(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check, stdout=sys.stderr)


def reapply():
    settings = config.load_settings()
    if settings["host"]:
        result = agent.tasks.run(
            os.environ["AGENT_ID"], "configure-module", {"lets_encrypt": False},
            extra={"isNotificationHidden": True},
        )
        agent.assert_exp(result.get("exit_code") == 0, "Webmail configuration could not be reapplied")


def refresh():
    with config.state_lock():
        settings = config.load_settings()
        if not settings["host"] or settings["server_mode"] != "discovered":
            return
        try:
            provider = resolve_provider(settings)
        except config.InvalidSetting:
            print(agent.SD_WARNING + "JMAP provider unavailable; keeping the saved endpoint", file=sys.stderr)
            return
        changed = render(settings, provider)
        config.write_json(config.PROVIDER_FILE, provider)
        if changed:
            service("--no-block", "try-restart", "inbuxa-webmail-app.service")
