"""Reads config/<profile>.toml and the secrets file next to it. Unknown or impossible settings stop the bot."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from sal.core.engines import ENGINES, RECORD_ONLY
from sal.core.risk import Limits

ROOT = Path(__file__).resolve().parent.parent
MODES = ("trade", "shadow", "off")
SECRET_NAMES = (
    "TELEGRAM_TOKEN",
    "TELEGRAM_CHAT_ID",
    "MT5_LOGIN",
    "MT5_PASSWORD",
    "MT5_SERVER",
    "MT5_PATH",
    "MT5_PORTABLE",
    "MT5_DEDICATED",
    "LIVE_CONFIRM",
    "SAL_CA_BUNDLE",
    "NUSAGATE_KEY",
)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Reports:
    daily: str = "06:00"  # Jakarta time
    evening: str = "22:45"  # weekday nights, empty for never
    error_alert_minutes: int = 30  # the same error is reported to Telegram at most this often
    backups: int = 30


@dataclass(frozen=True)
class Ai:
    """A second opinion before every order. The key is NUSAGATE_KEY in the secrets file."""

    enabled: bool = False
    url: str = "https://api.nusagate.com/v1/chat/completions"
    model: str = "deepseek-v4.1-flash"
    daily_limit_idr: float = 200.0  # per UTC day, so it starts again at 07:00 in Jakarta
    timeout_s: float = 12.0  # per try, and there are three tries
    without_answer: str = "skip"  # or "trade": what happens to a signal when the model gives no answer


@dataclass(frozen=True)
class Config:
    profile: str
    account: str  # "demo", "live", or "paper" (real prices, pretend positions)
    symbols: dict[str, dict[str, str]]  # {"BTCUSD": {"A": "trade", ...}}
    limits: Limits
    armed: bool = False  # live only
    shared_account: bool = False  # another bot trades the same account
    paper_balance: float = 1500.0  # paper only: the pretend balance at the very first start
    idr_rate: float = 165.0  # rupiah for one unit of the account currency
    suffixes: tuple[str, ...] = ("c", "m", "")
    reports: Reports = field(default_factory=Reports)
    ai: Ai = field(default_factory=Ai)
    folder: Path = ROOT / "runtime"

    @property
    def live(self) -> bool:
        return self.account == "live"

    @property
    def label(self) -> str:
        return {"paper": "SIMULASI", "live": "LIVE"}.get(self.account, "DEMO")

    def mode(self, symbol: str, engine: str) -> str:
        return self.symbols.get(symbol, {}).get(engine, "off")


def load_config(profile: str, root: Path = ROOT) -> Config:
    """config/<profile>.toml, with the values of <profile>.local.toml on top. The local file never reaches git."""
    path = root / "config" / f"{profile}.toml"
    if not path.is_file():
        raise ConfigError(f"File konfigurasi tidak ada: {path}")
    data = _read_toml(path)
    local = path.with_name(f"{profile}.local.toml")
    if local.is_file():
        for name, value in _read_toml(local).items():
            data[name] = {**data.get(name, {}), **value} if isinstance(value, dict) else value
    return parse_config(profile, data, Path(os.environ.get("SAL_RUNTIME") or root / "runtime") / profile)


def _read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path.name}: {error}") from None


def parse_config(profile: str, data: dict, folder: Path) -> Config:
    data = dict(data)
    symbols = data.pop("symbols", {})
    risk = _section(data.pop("risk", {}), "risk", PERCENT | {"max_positions", "max_entry_delay_s", "min_lot_overrun"})
    reports = _section(data.pop("reports", {}), "reports", {f.name for f in fields(Reports)})
    ai = Ai(**_section(data.pop("ai", {}), "ai", {f.name for f in fields(Ai)}))
    _check_ai(ai)
    _section(data, "bagian atas", {"account", "armed", "shared_account", "paper_balance", "idr_rate", "suffixes"})

    account = data.get("account")
    if account not in ("demo", "live", "paper"):
        raise ConfigError('account harus "demo", "live", atau "paper"')
    shared = data.get("shared_account", False)
    if not isinstance(shared, bool):
        raise ConfigError("shared_account harus true atau false")
    balance = float(data.get("paper_balance", 1500))
    if balance <= 0:
        raise ConfigError("paper_balance harus lebih dari 0")
    if not symbols:
        raise ConfigError("Belum ada simbol di [symbols]")
    for symbol, engines in symbols.items():
        for engine, mode in engines.items():
            if engine not in ENGINES or mode not in MODES:
                raise ConfigError(f"[symbols.{symbol}] {engine} = {mode!r} tidak dikenal")
            if engine in RECORD_ONLY and mode == "trade":
                raise ConfigError(f'[symbols.{symbol}] mesin {engine} belum boleh order, isi "shadow" atau "off"')

    limits = Limits(
        **{name.removesuffix("_pct"): _number(risk, name) / 100 for name in risk if name in PERCENT},
        **{
            name.removesuffix("_s"): int(_number(risk, name))
            for name in ("max_positions", "max_entry_delay_s")
            if name in risk
        },
        **({"min_lot_overrun": _number(risk, "min_lot_overrun")} if "min_lot_overrun" in risk else {}),
    )
    _check_limits(limits)
    rate = float(data.get("idr_rate", 165))
    if rate <= 0:
        raise ConfigError("idr_rate harus lebih dari 0")
    result = Config(
        profile=profile,
        account=account,
        symbols={s: dict(e) for s, e in symbols.items()},
        limits=limits,
        armed=data.get("armed", False) is True,
        shared_account=shared,
        paper_balance=balance,
        idr_rate=rate,
        suffixes=tuple(data.get("suffixes", ("c", "m", ""))),
        reports=Reports(**reports),
        ai=ai,
        folder=folder,
    )
    clock_minutes(result.reports.daily)
    if result.reports.evening:
        clock_minutes(result.reports.evening)
    return result


PERCENT = {
    "risk_per_trade_pct",
    "max_open_risk_pct",
    "daily_loss_pct",
    "max_drawdown_pct",
    "max_spread_share_pct",
}


def _section(values: dict, name: str, allowed: set[str]) -> dict:
    unknown = set(values) - allowed
    if unknown:
        raise ConfigError(f"Pengaturan tidak dikenal di {name}: {', '.join(sorted(unknown))}")
    return values


def _number(values: dict, name: str) -> float:
    value = values[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} harus angka")
    return value


def _check_limits(x: Limits) -> None:
    """Hard ceilings. They exist so that a typo (3.5 instead of 0.35) cannot empty the account."""
    rules = {
        "risk_per_trade_pct harus di antara 0 dan 1": 0 < x.risk_per_trade <= 0.01,
        "max_open_risk_pct harus di antara risk_per_trade_pct dan 5": x.risk_per_trade <= x.max_open_risk <= 0.05,
        "daily_loss_pct harus di antara 0 dan 5": 0 < x.daily_loss <= 0.05,
        "max_drawdown_pct harus di antara 0 dan 30": 0 < x.max_drawdown <= 0.30,
        "max_spread_share_pct harus di antara 0 dan 25": 0 < x.max_spread_share <= 0.25,
        "max_positions harus di antara 1 dan 20": 1 <= x.max_positions <= 20,
        "max_entry_delay_s harus di antara 5 dan 300": 5 <= x.max_entry_delay <= 300,
        "min_lot_overrun harus di antara 1 dan 2": 1 <= x.min_lot_overrun <= 2,
    }
    for message, ok in rules.items():
        if not ok:
            raise ConfigError(message)


def _check_ai(x: Ai) -> None:
    numbers = {"daily_limit_idr": x.daily_limit_idr, "timeout_s": x.timeout_s}
    for name in numbers:
        _number(numbers, name)
    rules = {
        "enabled harus true atau false": isinstance(x.enabled, bool),
        "url harus diawali https://": isinstance(x.url, str) and x.url.startswith("https://"),
        "model harus diisi": isinstance(x.model, str) and bool(x.model),
        "daily_limit_idr harus di antara 10 dan 5000": 10 <= x.daily_limit_idr <= 5000,
        "timeout_s harus di antara 3 dan 30": 3 <= x.timeout_s <= 30,  # three tries have to fit in the entry delay
        'without_answer harus "skip" atau "trade"': x.without_answer in ("skip", "trade"),
    }
    for message, ok in rules.items():
        if not ok:
            raise ConfigError(f"[ai] {message}")


def clock_minutes(text: str) -> int:
    """'06:00' -> 360"""
    try:
        hour, minute = (int(part) for part in text.split(":"))
    except ValueError:
        raise ConfigError(f"Jam tidak valid: {text!r}, contoh yang benar 06:00") from None
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ConfigError(f"Jam tidak valid: {text!r}")
    return hour * 60 + minute


def load_secrets(profile: str, root: Path = ROOT) -> dict[str, str]:
    """Environment variables win over .env.<profile>, which wins over .env. Values are never logged."""
    secrets: dict[str, str] = {}
    for path in (root / ".env", root / f".env.{profile}"):
        if path.is_file():
            secrets.update(_parse_env(path.read_text(encoding="utf-8-sig")))
    secrets.update({name: os.environ[name] for name in SECRET_NAMES if os.environ.get(name)})
    return {name: value for name, value in secrets.items() if value}


def _parse_env(text: str) -> dict[str, str]:
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name] = value
    return values


def save_secrets(profile: str, updates: dict[str, str], root: Path = ROOT) -> Path:
    """Add or replace values in .env.<profile> without touching the other lines."""
    path = root / f".env.{profile}"
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    left = dict(updates)
    for i, line in enumerate(lines):
        name = line.split("=", 1)[0].strip()
        if "=" in line and name in left:
            lines[i] = f"{name}={left.pop(name)}"
    lines += [f"{name}={value}" for name, value in left.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    return path
