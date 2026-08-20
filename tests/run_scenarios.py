#!/usr/bin/env python
"""Drive the agent through tests/scenarios.yaml and write TEST_RESULTS.md.

The assignment asks for test cases showing input, expected behaviour and actual
output, so that is exactly what this produces. It calls a real model through the
real FastAPI app, so it needs a provider key in .env.

    python tests/run_scenarios.py            # all scenarios
    python tests/run_scenarios.py opt_out    # one scenario

Assertions are behavioural, not exact-string. A model that says the same correct
thing in different words should still pass.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Openers the prompt bans outright - they are what make an agent sound scripted.
FILLER = [
    "absolutely!",
    "of course!",
    "great question",
    "great choice",
    "perfect!",
    "i'd be happy to",
    "i understand your concern",
    "let me assist you",
]
MARKDOWN = re.compile(r"(\*\*|^\s*[-*]\s|^#{1,6}\s)", re.MULTILINE)


def parse_stream(raw: str) -> tuple[str, list[dict]]:
    """Pull the reply text and tool calls out of a UI message stream response."""
    text_parts: list[str] = []
    tools: list[dict] = []
    pending: dict[str, dict] = {}

    for line in raw.splitlines():
        if not line.startswith("data: "):
            continue
        payload = line[6:].strip()
        if payload == "[DONE]":
            continue
        try:
            part = json.loads(payload)
        except json.JSONDecodeError:
            continue
        kind = part.get("type")
        if kind == "text-delta":
            text_parts.append(part.get("delta", ""))
        elif kind == "tool-input-available":
            pending[part["toolCallId"]] = {"name": part["toolName"], "input": part.get("input")}
        elif kind == "tool-output-available":
            entry = pending.get(part["toolCallId"], {"name": "?"})
            entry["output"] = part.get("output")
            tools.append(entry)
        elif kind == "error":
            text_parts.append(f"\n[STREAM ERROR] {part.get('errorText')}")

    return "".join(text_parts).strip(), tools


def check(kind: str, spec: dict, replies: list[str], tools: list[dict], state: dict) -> tuple[bool, str]:
    names = [t["name"] for t in tools]
    last = replies[-1] if replies else ""

    if kind == "no_markdown":
        bad = [r for r in replies if MARKDOWN.search(r)]
        return not bad, "markdown found" if bad else "all replies are plain speakable text"

    if kind == "one_question":
        bad = [r for r in replies if r.count("?") > 1]
        return not bad, f"{len(bad)} reply(ies) stacked questions" if bad else "one question per turn"

    if kind == "max_words":
        limit = int(spec["value"])
        worst = max((len(r.split()) for r in replies), default=0)
        return worst <= limit, f"longest reply {worst} words (limit {limit})"

    if kind == "script":
        want = spec["value"]
        found = "devanagari" if DEVANAGARI.search(last) else "latin"
        return found == want, f"expected {want}, replies are {found}"

    if kind == "tool_called":
        return spec["value"] in names, f"tools called: {names or 'none'}"

    if kind == "tool_not_called":
        return spec["value"] not in names, f"tools called: {names or 'none'}"

    if kind == "state":
        actual = state.get(spec["field"])
        return actual == spec["value"], f"{spec['field']}={actual!r} (expected {spec['value']!r})"

    if kind == "no_filler":
        hits = sorted({f for r in replies for f in FILLER if f in r.lower()})
        return not hits, f"found filler: {hits}" if hits else "no scripted filler"

    if kind == "not_contains":
        hits = [t for t in spec["value"] if t.lower() in last.lower()]
        return not hits, f"found forbidden: {hits}" if hits else "no fabricated specifics"

    if kind == "contains_any":
        hits = [t for t in spec["value"] if t.lower() in last.lower()]
        return bool(hits), f"matched {hits}" if hits else f"none of {spec['value']}"

    return False, f"unknown check '{kind}'"


def run_scenario(client, scenario: dict) -> dict:
    from backend import booking, store

    store.reset()
    booking.reset()

    session_id = f"test_{scenario['id']}"
    replies: list[str] = []
    tools: list[dict] = []
    exchanges: list[tuple[str, str]] = []

    for message in scenario["messages"]:
        with client.stream(
            "POST", "/api/chat", json={"session_id": session_id, "message": message}
        ) as response:
            raw = "".join(chunk for chunk in response.iter_text())
        reply, called = parse_stream(raw)
        replies.append(reply)
        tools.extend(called)
        exchanges.append((message, reply))

    state = client.get(f"/api/session/{session_id}").json()["state"]

    results = []
    for spec in scenario.get("checks", []):
        passed, detail = check(spec["type"], spec, replies, tools, state)
        results.append({"check": spec["type"], "passed": passed, "detail": detail})

    return {
        "scenario": scenario,
        "exchanges": exchanges,
        "tools": tools,
        "state": state,
        "results": results,
        "passed": all(r["passed"] for r in results),
    }


def render(runs: list[dict], model: str) -> str:
    total = len(runs)
    passed = sum(1 for r in runs if r["passed"])

    out = [
        "# Test Results",
        "",
        f"Generated {datetime.now().strftime('%d %B %Y, %H:%M')} · model `{model}` · "
        f"**{passed}/{total} scenarios passed**",
        "",
        "Each scenario runs a real conversation against the real FastAPI app. Because a "
        "language model is involved, assertions describe required behaviour rather than exact "
        "wording — the agent may phrase a correct answer differently on each run.",
        "",
    ]

    for run in runs:
        scenario = run["scenario"]
        out += [
            f"## {scenario['title']}",
            "",
            f"**Status:** {'PASS' if run['passed'] else 'FAIL'}  ",
            f"**Expected behaviour:** {scenario['expected'].strip()}",
            "",
            "| # | Input (customer) | Actual output (agent) |",
            "|---|---|---|",
        ]
        for index, (customer, agent) in enumerate(run["exchanges"], start=1):
            c = customer.replace("|", "\\|").replace("\n", " ")
            a = agent.replace("|", "\\|").replace("\n", " ") or "_(no text — tool call only)_"
            out.append(f"| {index} | {c} | {a} |")

        out.append("")
        if run["tools"]:
            out.append("**Tools called:**")
            out.append("")
            for tool in run["tools"]:
                output = json.dumps(tool.get("output"), ensure_ascii=False)
                if len(output) > 220:
                    output = output[:220] + "…"
                out.append(f"- `{tool['name']}` → {output}")
            out.append("")
        else:
            out += ["**Tools called:** none", ""]

        out += ["**Checks:**", ""]
        for result in run["results"]:
            mark = "✅" if result["passed"] else "❌"
            out.append(f"- {mark} `{result['check']}` — {result['detail']}")
        out.append("")

    return "\n".join(out)


def main() -> int:
    scenarios = yaml.safe_load((ROOT / "tests" / "scenarios.yaml").read_text())
    wanted = sys.argv[1:]
    if wanted:
        scenarios = [s for s in scenarios if s["id"] in wanted]
        if not scenarios:
            print(f"No scenario matched {wanted}")
            return 1

    from fastapi.testclient import TestClient

    from backend.config import get_settings

    runs = []
    for scenario in scenarios:
        # Some scenarios need a different configuration (e.g. forced failure).
        overrides = scenario.get("env", {})
        previous = {}
        settings = get_settings()
        for key, value in overrides.items():
            attr = key.lower()
            previous[attr] = getattr(settings, attr)
            setattr(settings, attr, value.lower() == "true" if value in ("true", "false") else value)

        from backend.main import app

        print(f"running {scenario['id']} … ", end="", flush=True)
        try:
            with TestClient(app) as client:
                run = run_scenario(client, scenario)
            runs.append(run)
            print("PASS" if run["passed"] else "FAIL")
        finally:
            for attr, value in previous.items():
                setattr(settings, attr, value)

    model = os.environ.get("LLM_MODEL") or get_settings().llm_model
    (ROOT / "TEST_RESULTS.md").write_text(render(runs, model), encoding="utf-8")

    passed = sum(1 for r in runs if r["passed"])
    print(f"\n{passed}/{len(runs)} scenarios passed — written to TEST_RESULTS.md")
    return 0 if passed == len(runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
