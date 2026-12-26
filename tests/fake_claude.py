#!/usr/bin/env python3
"""Pretends to be Claude Code: same lines on stdout (copied from 2.1.358), no internet and no account. FAKE_CLAUDE says what to do.
It writes down how it was started and what it was asked in $FAKE_CLAUDE_LOG."""
import json
import os
import signal
import sys
import time

how = os.environ.get("FAKE_CLAUDE", "")
args = sys.argv[1:]
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": how != "signed out", "authMethod": "none" if how == "signed out" else "claude.ai"}))
    sys.exit(how == "signed out")


def out(**d):
    print(json.dumps(d), flush=True)


def write(text, i=0):
    out(type="stream_event", event={"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}, parent_tool_use_id=None)
    for k in range(0, len(text), 7):
        out(type="stream_event", event={"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": text[k:k + 7]}},
            parent_tool_use_id=None)


asked = sys.stdin.read()
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as f:
    f.write(json.dumps({"args": args, "asked": asked, "cwd": os.getcwd()}) + "\n")
if how == "crash":
    sys.exit("something broke")
if how == "forgot" and "--resume" in args:
    out(type="result", subtype="error_during_execution", is_error=True, errors=["No conversation found with session ID: abc"])
    sys.exit(1)
out(type="system", subtype="init", session_id="abc", tools=["WebSearch"], apiKeySource="ANTHROPIC_API_KEY" if how == "paid" else "none")
if how == "signed out":
    out(type="result", subtype="success", is_error=True, result="Not logged in · Please run /login", session_id="abc", total_cost_usd=0)
    sys.exit(1)
if how == "slow":
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    write("One moment")
    time.sleep(30)
if how == "stubborn":
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    write("Never")
    time.sleep(30)
if how == "search":
    write("Let me look.")
    out(type="assistant", message={"content": [{"type": "tool_use", "name": "WebSearch", "input": {"query": "mint bluetooth"}}]}, parent_tool_use_id=None)
write(os.environ.get("FAKE_CLAUDE_SAYS", "Hi **Jay**, all good."), 1)
if how == "over":
    out(type="rate_limit_event", rate_limit_info={"status": "rejected", "resetsAt": 1798322400, "rateLimitType": "seven_day", "isUsingOverage": True})
out(type="result", subtype="success", is_error=False, result="whatever", session_id="abc", total_cost_usd=0.0123)
