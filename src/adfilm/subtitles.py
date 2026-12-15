"""Subtitle (SRT) generation timed to the planned voiceover."""
from __future__ import annotations

import textwrap

MAX_LINE_CHARS = 42


def srt_timestamp(seconds: float) -> str:
    ms_total = int(round(seconds * 1000))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_srt(campaign: dict) -> str:
    """One cue per scene, spanning exactly that scene's timeline slot."""
    blocks = []
    for i, scene in enumerate(campaign["scenes"], start=1):
        text = "\n".join(
            textwrap.wrap(scene["voiceover"], width=MAX_LINE_CHARS)
        )
        blocks.append(
            f"{i}\n{srt_timestamp(scene['start_seconds'])} --> "
            f"{srt_timestamp(scene['end_seconds'])}\n{text}\n"
        )
    return "\n".join(blocks)
