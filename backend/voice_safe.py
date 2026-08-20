"""Streaming Markdown stripper.

The system prompt forbids Markdown because the same replies are meant to be
usable by a text-to-speech engine on a call. Prompts are best-effort, so the
rule is also enforced here: asterisks, heading hashes, blockquote markers and
list bullets are removed as the tokens stream past.

Works on a stream, so it holds back at most one character (a line-leading '-'
that might turn out to be a bullet).
"""

from __future__ import annotations


class VoiceSafeFilter:
    def __init__(self) -> None:
        self._at_line_start = True
        self._held: str | None = None

    def feed(self, text: str) -> str:
        out: list[str] = []
        for ch in text:
            if self._held is not None:
                held, self._held = self._held, None
                if ch == " ":
                    # "- " at the start of a line: a bullet. Drop both.
                    self._at_line_start = False
                    continue
                out.append(held)

            if ch == "*":
                continue
            if ch == "\n":
                self._at_line_start = True
                out.append(ch)
                continue

            if self._at_line_start:
                if ch in "#>":
                    continue
                if ch in " \t":
                    # Leading whitespace carries no meaning when spoken.
                    continue
                if ch == "-":
                    self._held = "-"
                    continue
                self._at_line_start = False
                out.append(ch)
                continue

            out.append(ch)
        return "".join(out)

    def flush(self) -> str:
        held, self._held = self._held, None
        return held or ""
