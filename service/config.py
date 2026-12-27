"""Settings for the intake service, read from a TOML file kept outside every repository.

The file is --config, else INTAKE_CONFIG. See config.example.toml. Secrets, job data and the
config itself are refused when they sit inside a Git repository.
"""
import os
import re
import tomllib
from pathlib import Path

ADDRESS = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")


class ConfigError(RuntimeError):
    pass


def in_repository(path):
    path = Path(path).resolve()
    return any((p / ".git").exists() for p in [path, *path.parents])


class Config:
    def __init__(self, raw, base):
        def get(section, key, kind, default=None):
            value = raw.get(section, {}).get(key, default)
            if value is None:
                raise ConfigError("the config has no %s.%s" % (section, key))
            if not isinstance(value, kind) or isinstance(value, bool):
                raise ConfigError("%s.%s has the wrong type" % (section, key))
            return value

        def address(section, key):
            value = get(section, key, str).strip().lower()
            if not ADDRESS.match(value):
                raise ConfigError("%s.%s is not an e-mail address" % (section, key))
            return value

        def outside(section, key, default):
            path = (base / get(section, key, str, default)).resolve()
            if in_repository(path):
                raise ConfigError("%s.%s is inside a Git repository; keep it outside" % (section, key))
            return path

        self.account = address("google", "account")
        self.group = address("google", "group")
        self.domain = get("google", "allowed_domain", str).strip().lower().lstrip("@")
        if not self.domain:
            raise ConfigError("google.allowed_domain is empty")
        self.client_file = outside("google", "client_file", "client.json")
        self.token_file = outside("google", "token_file", "token.json")
        self.data_dir = outside("paths", "data_dir", "data")
        self.send_as = get("mail", "send_as", str, "account")
        if self.send_as not in ("group", "account"):
            raise ConfigError('mail.send_as must be "group" or "account"')
        self.admins = [a.strip().lower() for a in get("admins", "emails", list)]
        if not self.admins or not all(ADDRESS.match(a) for a in self.admins):
            raise ConfigError("admins.emails needs at least one e-mail address")

        def positive(section, key, default):
            value = get(section, key, int, default)
            if value < 1:
                raise ConfigError("%s.%s must be 1 or more" % (section, key))
            return value

        self.days = positive("mail", "days", 14)
        self.max_files = positive("limits", "files", 50)
        self.max_bytes = positive("limits", "megabytes", 200) * 1000 * 1000
        self.max_attempts = positive("limits", "attempts", 5)
        self.corrections = get("corrections", "mode", str, "off")
        if self.corrections not in ("off", "session"):
            raise ConfigError('corrections.mode must be "off" or "session"')
        self.retention_days = positive("paths", "retention_days", 30)


def add_config_arg(ap):
    ap.add_argument("--config", help="settings file, outside every repository (default: INTAKE_CONFIG)")


def load(path=None):
    path = path or os.environ.get("INTAKE_CONFIG")
    if not path:
        raise ConfigError("no settings: give --config FILE or set INTAKE_CONFIG (see config.example.toml)")
    path = Path(path).resolve()
    if in_repository(path):
        raise ConfigError("the config is inside a Git repository; copy it outside and edit the copy")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise ConfigError("cannot read the config: %s" % e.strerror) from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError("the config is not valid TOML: %s" % e) from None
    return Config(raw, path.parent)
