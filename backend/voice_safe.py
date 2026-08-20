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


# Openers the prompt bans. Models drift back to these no matter how firmly they
# are told not to, and on a call they cost the listener a second before any
# actual content arrives, so they are also stripped here.
BANNED_OPENERS = (
    "i'd be happy to",
    "i would be happy to",
    "i'd be glad to",
    "absolutely",
    "of course",
    "certainly",
    "sure thing",
    "great question",
    "great choice",
    "perfect",
    "i understand your concern",
    "let me assist you with that",
)

_SENTENCE_END = ".!?"


def _strip_opening_filler(text: str) -> str:
    """Drop a leading sentence that is nothing but filler.

    Only ever removes the *first* sentence, only when it starts with a banned
    opener, and never when it is the entire reply - a short reply is more useful
    than an empty one.
    """
    stripped = text.lstrip()
    lowered = stripped.lower()
    if not any(lowered.startswith(opener) for opener in BANNED_OPENERS):
        return text

    for index, char in enumerate(stripped):
        if char in _SENTENCE_END:
            remainder = stripped[index + 1 :].lstrip()
            return remainder if remainder else text
    return text


class OpeningFillerGate:
    """Holds back the opening sentence so it can be checked before it is sent.

    Buffers until there is a complete first sentence *and* something after it -
    a filler opener often arrives as its own chunk, so releasing at the first
    full stop would judge it with nothing to compare against. Once released,
    everything after streams straight through, so only the opening few words are
    ever delayed.
    """

    def __init__(self, max_hold: int = 120) -> None:
        self._buffer = ""
        self._open = True
        self._max_hold = max_hold

    def _first_sentence_end(self) -> int | None:
        for index, char in enumerate(self._buffer):
            if char not in _SENTENCE_END:
                continue
            # Not a sentence end if it is a decimal point, as in "1.35 crore".
            if index + 1 < len(self._buffer) and self._buffer[index + 1].isdigit():
                continue
            return index
        return None

    def _release(self) -> str:
        self._open = False
        released = _strip_opening_filler(self._buffer)
        self._buffer = ""
        return released

    def feed(self, text: str) -> str:
        if not self._open:
            return text

        self._buffer += text
        if len(self._buffer) >= self._max_hold:
            return self._release()

        end = self._first_sentence_end()
        if end is None:
            return ""
        # Hold until there is content after the first sentence to fall back on.
        if not self._buffer[end + 1 :].strip():
            return ""
        return self._release()

    def flush(self) -> str:
        if not self._open:
            return ""
        return self._release()
