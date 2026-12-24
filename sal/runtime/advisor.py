"""A second opinion from a language model, asked after every rule has passed and before the order is sent.

The model may only say yes or no. Stop, size and exit always come from the rules. Only market numbers leave this
computer: no account number, balance, lot size or name. Each question runs in its own thread, so the loop that
guards the open positions never waits for the answer.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sal.config import Ai
from sal.core import clock
from sal.core.bars import Bar
from sal.core.engines import Outlook, Signal
from sal.notify.telegram import tls_context

log = logging.getLogger("sal.ai")

TRIES = 3  # NusaGate sometimes hangs, and then answers the next question within two seconds
RESERVE = 5.0  # rupiah set aside per try. A normal answer costs 1 or 2; a lost answer counts in full
MIN_BARS = 97  # M15 bars for the 24 hour move

PROMPT = """You are the final risk check for a rule-based Bitcoin breakout strategy on M15 bars.
The setup already passed every rule, spread and account check. How the strategy earns: it follows a break, risks a
fixed 1R behind a wide stop, has no take profit, and closes at the end of the New York session. Most trades lose
or stay small and a few large winners pay for them. So a strong, already stretched move in the trade direction is
normal here and is no reason to reject, and an ordinary imperfect setup must be approved.
Reject only when the numbers show a concrete problem: the last bar gave the break back (it closed near the worst end
with a negative body), several facts oppose the trade at the same time, or the spread is large for this stop.
Every number about a move or body is already signed in the trade direction, for BUY and for SELL alike: positive
supports the trade, negative opposes it. "best end" means best for this trade. Use only these data.
Reply with one JSON object:
{"approve":bool,"confidence":0-100,"reason":"at most 16 words in casual Indonesian, naming the deciding number"}"""

SETUPS = {
    "opening-range": "close broke the 09:30-10:00 New York opening range",
    "session-move": "move since 09:30 New York is larger than the 14-session average",
    "level-break": "close broke a multi-day support or resistance level",
    "ema-cross": "EMA9 crossed EMA21",
}

Post = Callable[[str, dict, dict[str, str], float], dict]


@dataclass(frozen=True, slots=True)
class Verdict:
    approve: bool | None  # None: there is no usable answer
    reason: str = ""
    confidence: float = 0.0
    cost: float = 0.0  # rupiah
    seconds: float = 0.0


def facts(s: Signal, bars: Sequence[Bar], view: Outlook, spread: float, now: int) -> dict:
    """What the model gets to see. `bars` are finished M15 bars up to the signal."""
    last, local = bars[-1], clock.new_york(now)
    height = last.high - last.low
    favourable = (last.close - last.low if s.side > 0 else last.high - last.close) / height if height else 0.5

    def moved(since: float, unit: float) -> float:
        return round((last.close - since) * s.side / unit, 2)

    words = {s.side: "with trade", -s.side: "against trade"}
    ahead = view.resistance if s.side > 0 else view.support
    found = {
        "symbol": s.symbol,
        "direction": "BUY" if s.side > 0 else "SELL",
        "setup": SETUPS.get(s.trigger, s.trigger),
        "new_york_time": f"{local.minute // 60:02d}:{local.minute % 60:02d}",
        "hours_until_forced_exit": round((clock.next_flat(now) - now) / clock.HOUR, 1),
        "stop_in_m15_atr": round(s.distance / view.atr_m15, 2),
        "spread_pct_of_stop": round(spread / s.distance * 100, 1),
        "h1_trend_ema50_200": words.get(s.trend, "unclear"),
        "m15_ema9_vs_ema21": words[1 if view.fast > view.slow else -1],
        "last_bar": {
            # In words: as a percentage the model read a strong SELL close as a close at the top
            "closed": "near the best end"
            if favourable > 2 / 3
            else "near the worst end"
            if favourable < 1 / 3
            else "mid",
            "body_in_atr": round((last.close - last.open) * s.side / view.atr_m15, 2),
            "range_in_atr": round(height / view.atr_m15, 2),
        },
        "distance_from_ema21_in_m15_atr": moved(view.slow, view.atr_m15),
        "move_1h_in_h1_atr": moved(bars[-5].close, view.atr_h1),
        "move_4h_in_h1_atr": moved(bars[-17].close, view.atr_h1),
        "move_24h_in_h1_atr": moved(bars[-97].close, view.atr_h1),
    }
    if ahead:
        found["next_level_ahead_in_h1_atr"] = round((ahead - last.close) * s.side / view.atr_h1, 2)
    if "usual_pct" in s.detail:
        found["session_move_vs_usual"] = round(s.detail["move_pct"] / s.detail["usual_pct"], 2)
    return found


class Advisor:
    def __init__(self, settings: Ai, key: str, ca_bundle: str | None = None, post: Post | None = None) -> None:
        self.settings = settings
        self._key = key
        self._tls = None if post else tls_context(ca_bundle)
        self._post = post or self._send
        self._answers: dict[int, Verdict] = {}

    def ask(self, signal_id: int, data: dict) -> None:
        threading.Thread(target=self._work, args=(signal_id, data), name="ai", daemon=True).start()

    def answer(self, signal_id: int) -> Verdict | None:
        """The verdict once it is there. It is handed out once."""
        return self._answers.pop(signal_id, None)

    def _work(self, signal_id: int, data: dict) -> None:
        try:
            self._answers[signal_id] = self.judge(data)
        except Exception as error:  # an answer has to come, or the signal waits until it is too old
            log.warning("AI gagal: %s", self._clean(error))
            self._answers[signal_id] = Verdict(None, self._clean(error), cost=TRIES * RESERVE)

    def judge(self, data: dict) -> Verdict:
        """Ask, and ask again when the answer is unusable. Takes at most TRIES times the timeout."""
        cost, began, problem = 0.0, time.monotonic(), ""
        for _ in range(TRIES):
            spent = RESERVE
            try:
                reply = self._post(self.settings.url, self._payload(data), self._headers(), self.settings.timeout_s)
                spent = price_of(reply)
                approve, confidence, reason = read_reply(reply)
                seconds = time.monotonic() - began
                return Verdict(approve, self._clean(reason), confidence, cost + spent, seconds)
            except urllib.error.HTTPError as error:
                problem = f"HTTP {error.code}"
                if error.code in (400, 401, 402, 403, 404):  # asking again gives the same answer
                    cost += spent
                    break
            except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
                problem = self._clean(f"{type(error).__name__}: {error}")
            cost += spent
            log.warning("AI belum menjawab dengan benar: %s", problem)
        return Verdict(None, problem, 0.0, cost, time.monotonic() - began)

    def _payload(self, data: dict) -> dict:
        return {
            "model": self.settings.model,
            "temperature": 0.1,
            "max_tokens": 350,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "disabled"},  # otherwise the model can use up all tokens before the answer
            "messages": [
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": json.dumps(data, separators=(",", ":"))},
            ],
        }

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    def _send(self, url: str, payload: dict, headers: dict[str, str], timeout: float) -> dict:
        request = urllib.request.Request(url, json.dumps(payload).encode(), headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout, context=self._tls) as answer:
            return json.loads(answer.read(200_000).decode("utf-8"))

    def _clean(self, text: object) -> str:
        return str(text).replace(self._key, "***")[:200]


def price_of(reply: dict) -> float:
    """Rupiah on the bill. NusaGate rounds `cost_idr` up, so counting that can only stop the bot too early."""
    usage = reply.get("usage") if isinstance(reply, dict) else None
    for name, unit in (("cost_idr", 1), ("cost_milli_idr", 1000)):
        value = usage.get(name) if isinstance(usage, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return value / unit
    return RESERVE


def read_reply(reply: dict) -> tuple[bool, float, str]:
    text = re.sub(r"<think>.*?</think>", "", reply["choices"][0]["message"]["content"], flags=re.DOTALL)
    found = json.loads(text[text.index("{") : text.rindex("}") + 1])
    approve, confidence = found["approve"], found.get("confidence", 0)
    if not isinstance(approve, bool):
        raise ValueError("approve bukan true atau false")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 100:
        raise ValueError("confidence di luar 0-100")
    return approve, float(confidence), " ".join(str(found.get("reason", "")).split())
