"""``aodev-devtools apple-fm``: Apple Foundation Models development tooling.

Provides the ``export-transcript`` subcommand that runs a real Apple FM session
and exports its SDK transcript JSON for fixture capture on supported hardware.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any

from aodev_inference.apple_fm.sdk import load_sdk


def _serialize_transcript(transcript: Any) -> Any:
    """Convert a transcript object to JSON-serializable form."""

    if transcript is None or isinstance(transcript, (str, int, float, bool)):
        return transcript
    if isinstance(transcript, list):
        return [_serialize_transcript(item) for item in transcript]
    if isinstance(transcript, dict):
        return {str(k): _serialize_transcript(v) for k, v in transcript.items()}
    # Fall back to __dict__ or str representation.
    if hasattr(transcript, "__dict__"):
        return _serialize_transcript(transcript.__dict__)
    return str(transcript)


def cmd_apple_fm_export_transcript(args: argparse.Namespace) -> int:
    """Run a real Apple FM session and export its transcript JSON to a file."""

    output_path = pathlib.Path(args.output)

    try:
        sdk = load_sdk()
    except ImportError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    try:
        ready = sdk.Session.is_ready()
        reason = sdk.Session.get_availability_reason()
    except Exception as exc:  # noqa: BLE001 - availability probe is best effort
        print(f"ERROR: cannot check Apple Intelligence availability: {exc}", file=sys.stderr)
        return 1
    if not ready:
        print(
            f"ERROR: Apple Intelligence is not available: {reason or 'model not ready'}",
            file=sys.stderr,
        )
        return 1

    prompt = args.prompt or "Hello, this is a transcript capture session."
    try:
        session = sdk.Session(instructions=args.instructions)
        try:
            session.generate(prompt)
            transcript = session.transcript
        finally:
            session.close()
    except Exception as exc:  # noqa: BLE001 - report any SDK failure
        print(f"ERROR: Apple Foundation Models session failed: {exc}", file=sys.stderr)
        return 1

    serializable = _serialize_transcript(transcript)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        output_path.write_text(
            json.dumps(serializable, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"ERROR: cannot write transcript to {output_path}: {exc}", file=sys.stderr)
        return 1

    print(f"Transcript exported to {output_path}")
    return 0


def add_apple_fm_subparsers(sub: argparse._SubParsersAction) -> None:
    """Add the ``apple-fm`` command and its subcommands to the parser."""

    apple_fm = sub.add_parser("apple-fm", help="Apple Foundation Models tooling")
    apple_sub = apple_fm.add_subparsers(dest="subcommand")

    export_parser = apple_sub.add_parser(
        "export-transcript",
        help="Run a real Apple FM session and export its SDK transcript JSON",
    )
    export_parser.add_argument(
        "--output",
        required=True,
        help="Path to write the transcript JSON file.",
    )
    export_parser.add_argument(
        "--prompt",
        default=None,
        help="Prompt to send during the transcript capture session.",
    )
    export_parser.add_argument(
        "--instructions",
        default=None,
        help="Session instructions to use during the capture.",
    )
    export_parser.set_defaults(func=cmd_apple_fm_export_transcript)
