# Copyright (C) 2026 Genius Dynamics
# SPDX-License-Identifier: GPL-3.0-or-later

import copy
import fcntl
import json
import os
import re
import secrets
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

DEFAULTS = {
    "host": "",
    "http2https": True,
    "lets_encrypt": False,
    "app_name": "Inbuxa Webmail",
    "server_mode": "discovered",
    "mail_server": "",
    "mail_server_url": "https://mail.example.com",
    "admin_url": "",
    "oauth_client_id": "ihasmail-inbuxa",
    "mail_servers": [],
    "administration": True,
    "image_proxy": True,
    "push_url": "",
    "settings_policy": {},
    "session_ttl": 43200,
    "session_backend": "memory",
    "public_host": "",
    "max_upload_bytes": 52428800,
    "secure_cookies": "auto",
    "immutable": True,
}
SECRET_FILE = Path("webmail-secrets.env")
SETTINGS_FILE = Path("settings.json")
PROVIDER_FILE = Path("selected-provider.json")
HOSTNAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
ENV_FIELDS = (
    "app_name", "oauth_client_id", "administration", "image_proxy", "push_url",
    "session_ttl", "max_upload_bytes", "secure_cookies", "immutable",
)


class InvalidSetting(ValueError):
    def __init__(self, field, code):
        self.field = field
        self.code = code
        super().__init__(code)


@contextmanager
def state_lock():
    with open(".webmail.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_private(path, content):
    data = content.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        path.chmod(0o600)
        return False
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
    return True


def write_json(path, value):
    return write_private(path, json.dumps(value, indent=2, allow_nan=False) + "\n")


def write_env(path, values):
    return write_private(path, "".join(f"{key}={value}\n" for key, value in values.items()))


def load_settings():
    saved = read_json(SETTINGS_FILE, {})
    return {**copy.deepcopy(DEFAULTS), **{key: saved[key] for key in DEFAULTS if key in saved}}


def load_secrets():
    if not SECRET_FILE.exists():
        return {}
    return dict(line.split("=", 1) for line in SECRET_FILE.read_text().split("\n") if line)


def ensure_secrets(replacement=""):
    if replacement and not re.fullmatch(r"[!-~]{1,1024}", replacement):
        raise InvalidSetting("oauth_client_secret", "invalid_secret")
    saved = load_secrets()
    updated = {}
    for key in ("APP_SECRET", "OAUTH_CLIENT_SECRET"):
        updated[key] = saved.get(key) or secrets.token_urlsafe(48)
    if saved.get("APP_SECRET_PREVIOUS"):
        updated["APP_SECRET_PREVIOUS"] = saved["APP_SECRET_PREVIOUS"]
    if replacement:
        updated["OAUTH_CLIENT_SECRET"] = replacement
    write_env(SECRET_FILE, updated)


def set_app_secrets(current, previous=""):
    for value in (current, previous) if previous else (current,):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", value):
            raise ValueError("Use a randomly generated base64url secret (43–128 characters)")
    if current == previous:
        raise ValueError("The current and previous keys must differ")
    saved = load_secrets()
    saved["APP_SECRET"] = current
    if previous:
        saved["APP_SECRET_PREVIOUS"] = previous
    else:
        saved.pop("APP_SECRET_PREVIOUS", None)
    write_env(SECRET_FILE, saved)


def http_url(value, field):
    if isinstance(value, str):
        value = value.strip()
        try:
            parsed = urlsplit(value)
            if (
                parsed.scheme in ("http", "https")
                and parsed.hostname and parsed.username is None and parsed.port != 0
                and not re.search(r"[\s\x00-\x1f\x7f\\]", value)
            ):
                return value.rstrip("/")
        except ValueError:
            pass
    raise InvalidSetting(field, "invalid_url")


def domain_key(value):
    return value.strip().lower().removesuffix(".")


def mail_routes(rows):
    routes = {}
    for row in rows:
        raw_domain = row["domain"]
        if raw_domain.startswith("_"):
            continue
        domain = domain_key(raw_domain)
        # The upstream parser uses a plain JavaScript object.
        if not domain or domain == "constructor":
            raise InvalidSetting("mail_servers", "invalid_domain")
        if domain in routes:
            raise InvalidSetting("mail_servers", "duplicate_domain")
        url = http_url(row["url"], "mail_servers")
        if "adminUrl" in row:
            routes[domain] = {"url": url, "adminUrl": http_url(row["adminUrl"], "mail_servers")}
        else:
            routes[domain] = url
    return routes


def normalize_policy(policy):
    for name in ("defaults", "enforced"):
        if name in policy and not isinstance(policy[name], dict):
            raise InvalidSetting("settings_policy", "invalid_policy")
    changes = policy.get("changes", [])
    if not isinstance(changes, list):
        raise InvalidSetting("settings_policy", "invalid_policy")
    seen = set()
    for change in changes:
        version = change.get("version") if isinstance(change, dict) else None
        if not isinstance(version, str) or not version.strip() or not isinstance(change.get("settings"), dict):
            raise InvalidSetting("settings_policy", "invalid_policy")
        version = version.strip()
        if version in seen:
            raise InvalidSetting("settings_policy", "invalid_policy")
        seen.add(version)
    try:
        json.dumps(policy, allow_nan=False)
    except ValueError:
        raise InvalidSetting("settings_policy", "invalid_policy") from None
    return policy


def merge_settings(previous, request):
    config = {**previous, **{key: request[key] for key in DEFAULTS if key in request}}
    try:
        host = domain_key(config["host"]).encode("idna").decode("ascii")
    except UnicodeError:
        host = ""
    if len(host) > 253 or not HOSTNAME.fullmatch(host):
        raise InvalidSetting("host", "host_format")
    config["host"] = host
    if config["public_host"]:
        try:
            public_host = domain_key(config["public_host"]).encode("idna").decode("ascii")
        except UnicodeError:
            public_host = ""
        if len(public_host) > 253 or not HOSTNAME.fullmatch(public_host):
            raise InvalidSetting("public_host", "host_format")
        config["public_host"] = public_host
    if config["session_backend"] == "cookie":
        if config["push_url"]:
            raise InvalidSetting("push_url", "cookie_requires_relay")
        if config["secure_cookies"] == "0":
            raise InvalidSetting("secure_cookies", "cookie_requires_https")
    elif config["public_host"]:
        raise InvalidSetting("public_host", "public_host_requires_cookie")
    for field in ("app_name", "oauth_client_id"):
        text = config[field].strip()
        if not text or re.search(r"[\x00-\x1f\x7f]", text):
            raise InvalidSetting(field, "invalid_text")
        config[field] = text
    if config["server_mode"] == "manual":
        config["mail_server"] = ""
    for field in ("mail_server_url", "admin_url", "push_url"):
        if config[field] or field == "mail_server_url":
            config[field] = http_url(config[field] or DEFAULTS[field], field)
    routes = mail_routes(config["mail_servers"])
    config["mail_servers"] = [
        {"domain": domain, **(value if isinstance(value, dict) else {"url": value})}
        for domain, value in routes.items()
    ]
    normalize_policy(config["settings_policy"])
    return config


def public_url(settings):
    host = settings["public_host"] or settings["host"]
    return "https://" + host if host else ""


def render(settings, provider):
    provider = provider or {}
    url = provider.get("url") or settings["mail_server_url"]
    admin = settings["admin_url"] or provider.get("adminUrl", "")
    routes = mail_routes(settings["mail_servers"])
    for domain in provider.get("domains", []):
        routes.setdefault(domain, {"url": url, "adminUrl": admin} if admin else url)
    env = {
        "PUBLIC_URL": public_url(settings),
        "MAIL_SERVER_URL": url,
        "ADMIN_URL": admin,
        "TRUST_PROXY": "1",
        "SESSION_FILE": "",
        "SESSION_BACKEND": settings["session_backend"],
        "MAIL_SERVERS_FILE": "/run/inbuxa/mail-servers.json",
        "SETTINGS_POLICY_FILE": "/run/inbuxa/settings-policy.json",
    }
    for field in ENV_FIELDS:
        value = settings[field]
        env[field.upper()] = int(value) if isinstance(value, bool) else value
    if settings["session_backend"] == "cookie":
        env["PUSH_MODE"] = "relay"
        env["SECURE_COOKIES"] = "1"
    changed = write_json(Path("webmail-config/mail-servers.json"), routes)
    changed |= write_json(Path("webmail-config/settings-policy.json"), settings["settings_policy"])
    changed |= write_env(Path("webmail.env"), env)
    return changed
