"""Google Gemini CLI (`gemini`) — start and resume the same session.

Verified live on Gemini CLI ``0.71.1`` (successful start, JSON output format, and two-turn ``--resume <session_id>``
CLI session continuation with ``gemini --output-format json -m gemini-3.5-flash-lite --skip-trust`` and the prompt on
stdin; unauthenticated exit ``41`` JSON-on-stderr also observed on ``0.66.0``, and untrusted-folder exit ``55``
observed on ``0.71.1``). Dispatcher resume integration, quota/rate-limit wording, and documented exit codes ``42`` /
``53`` are tested offline with fixtures/fakes and have not been triggered live through the full scheduler.

* start: ``gemini --output-format json [-m MODEL] [args…]`` with the brief on stdin (a non-TTY run is headless). In an
  untrusted folder (such as a fresh temporary directory), Gemini CLI exits ``55`` unless ``--skip-trust`` is in
  ``args`` or ``GEMINI_CLI_TRUST_WORKSPACE=true`` is set in the environment.
* resume: ``gemini --output-format json --resume <session_id> [-m MODEL] [args…]`` with the follow-up on stdin.
  ``session_id`` is extracted from successful headless JSON stdout output (``can_resume = True``). If a run fails or
  hits a limit before a session is stored, ``parse`` does not treat an error-response ``session_id`` as resumable; when
  no stored session exists (for example older CLI versions or legacy tasks), the scheduler falls back to a fresh run
  with the original brief and the last report.
* observed output format (``0.71.1``): on success, a single pretty-printed JSON object on stdout with top-level keys
  ``session_id`` (string), ``response`` (string), and ``stats`` (``models``, ``tools``, ``files``); terminal and
  startup notices go to stderr. On JSON-formatted failures (observed for exit ``41``), the CLI writes a pretty-printed
  JSON object (``session_id``, ``error: {type, message, code}``) to stderr.
* report: the JSON object's ``response``; a failure: its ``error`` object (on stdout or stderr), or a non-zero exit code
  (documented: 1 — error or API failure, 42 — input error, 53 — turn limit exceeded; observed live: 41 — auth missing,
  55 — untrusted directory); it counts as a *limit* when the message mentions a quota or rate limit (the exact wording
  is not documented).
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


def _session_id(data: Dict[str, Any]) -> str:
    raw = data.get("session_id")
    return raw if isinstance(raw, str) and raw.strip() else ""


class GeminiAdapter(ProcessAdapter):
    name = "gemini"
    binary = "gemini"
    can_resume = True
    KEY_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")

    def command(self, task: Dict[str, Any], *, resume: bool, text: str) -> Tuple[List[str], Optional[str]]:
        argv = self.bin() + ["--output-format", "json"]
        if resume:
            session = task.get("session")
            if not isinstance(session, str) or not session.strip():
                raise ValueError("cannot resume gemini without a session id")
            argv += ["--resume", session]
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
        else:
            o.session = _session_id(data)
        return o
