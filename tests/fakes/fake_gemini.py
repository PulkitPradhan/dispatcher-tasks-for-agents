"""Stands for `gemini --output-format json` (headless): one JSON object with session_id / response / stats / error."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import mode, record  # noqa: E402

argv = sys.argv[1:]
text = sys.stdin.read()
record(text)
resume = "--resume" in argv
if resume:
    idx = argv.index("--resume")
    if idx + 1 >= len(argv) or not argv[idx + 1]:
        print(json.dumps({"error": {"type": "Error", "message": "Missing session id for --resume"}}), file=sys.stderr)
        sys.exit(42)
    session = argv[idx + 1]
else:
    session = os.environ.get("FAKE_SESSION_ID", "gem-session-1")

if mode() == "limit":
    print(json.dumps({"session_id": session, "error": {"type": "ApiError", "message": "Quota exceeded: RESOURCE_EXHAUSTED (429)"}}),
          file=sys.stderr)
    sys.exit(1)
if mode() == "error":
    print(json.dumps({"session_id": session, "error": {"type": "Error", "message": "Please set an Auth method", "code": 41}}),
          file=sys.stderr)
    sys.exit(41)
if mode() == "no_session":
    print(json.dumps({"response": f"done: {text[:40]}", "stats": {"models": {}}}))
    sys.exit(0)

word = "resumed" if resume else "done"
print(json.dumps({"session_id": session, "response": f"{word}: {text[:40]}", "stats": {"models": {}}}))
