"""Google Gemini CLI (`gemini`) — start; "continue" is a new run with the last report.

Verified live on Gemini CLI ``0.71.1`` (successful start and JSON parsing with ``gemini --output-format json -m
gemini-3.5-flash-lite --skip-trust`` and the brief on stdin; unauthenticated exit ``41`` JSON-on-stderr also observed
on ``0.66.0``, and untrusted-folder exit ``55`` observed on ``0.71.1``). Quota/rate-limit wording and documented exit
codes ``42`` / ``53`` remain based on the official docs and have not been triggered live.

* start: ``gemini --output-format json [-m MODEL] [args…]`` with the brief on stdin (a non-TTY run is headless). In an
  untrusted folder (such as a fresh temporary directory), Gemini CLI exits ``55`` unless ``--skip-trust`` is in
  ``args`` or ``GEMINI_CLI_TRUST_WORKSPACE=true`` is set in the environment.
* observed output format (``0.71.1``): on success, a single pretty-printed JSON object on stdout with top-level keys
  ``session_id`` (UUID string), ``response`` (string), and ``stats`` (``models``, ``tools``, ``files``); terminal and
  startup notices go to stderr. On JSON-formatted failures (observed for exit ``41``), the CLI writes a pretty-printed
  JSON object (``session_id``, ``error: {type, message, code}``) to stderr.
* report: the JSON object's ``response``; a failure: its ``error`` object (on stdout or stderr), or a non-zero exit code
  (documented: 1 — error or API failure, 42 — input error, 53 — turn limit exceeded; observed live: 41 — auth missing,
  55 — untrusted directory); it counts as a *limit* when the message mentions a quota or rate limit (the exact wording
  is not documented).
* resume: although the official headless-mode docs omit ``session_id`` from the ``--output-format json`` schema, live
  verification on ``0.71.1`` confirmed top-level ``session_id`` is present and ``--resume <session_id>`` continues the
  same session. This adapter keeps ``can_resume = False`` for now (the dispatcher starts a new run with a "continue"
  brief and the last report); wiring native ``--resume`` is left for a dedicated follow-up.
* limits: not reported by the CLI — configure the worker's windows yourself (the plans have daily request caps).

Approvals for unattended runs are yours to choose — put the flags in the worker's ``args`` (for example
``["--approval-mode", "auto_edit"]``, or ``["--skip-trust"]`` for untrusted folders). Sign-in: your own (Google
sign-in / CLI keyring config, or ``GEMINI_API_KEY`` / ``GOOGLE_API_KEY`` in your environment with ``"auth": "api"``).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from adapters.base import DONE, ERROR, LIMIT, LIMIT_WORDS, Outcome, ProcessAdapter

EXIT_WORDS = {42: "input error (invalid prompt or arguments)", 53: "turn limit exceeded"}


def _object(out: str) -> Dict[str, Any]:
    text = out.strip()
    start = text.find("{")
    while start != -1:
        try:
            obj = json.loads(text[start:])
            return obj if isinstance(obj, dict) else {}
        except ValueError:
            start = text.find("{", start + 1)
    return {}


class GeminiAdapter(ProcessAdapter):
    name = "gemini"
    binary = "gemini"
    can_resume = False
    KEY_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")

    def command(self, task: Dict[str, Any], *, resume: bool, text: str) -> Tuple[List[str], Optional[str]]:
        argv = self.bin() + ["--output-format", "json"]
        if self.worker.get("model"):
            argv += ["-m", str(self.worker["model"])]
        return argv + self.extra(), text

    def parse(self, out: str, err: str, code: int) -> Outcome:
        data = _object(out)
        report = str(data.get("response") or "")
        error = data.get("error") or (_object(err).get("error") if code != 0 else None)
        message = (str(error.get("message") or error) if isinstance(error, dict) else str(error or "")) or \
            (err.strip() if code != 0 else "")
        o = Outcome(DONE, code, report)
        if error or code != 0:
            o.status = LIMIT if LIMIT_WORDS.search(message) else ERROR
            o.why = (EXIT_WORDS.get(code) or (message.strip().splitlines()[-1:] or [f"exit code {code}"])[0])[:300]
        return o
