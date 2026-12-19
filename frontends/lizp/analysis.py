"""Check one lizpc invocation for editor tooling, without writing any file.

``check`` runs the same option validation and compilation as ``lizpc`` and
returns its first error and its warnings. Compilation stops at the first
error, so at most one error is reported. Source offsets count Unicode code
points, as Python string indices do.
"""

import argparse
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .cli import analyze, make_parser
from .native_build import source_overrides
from .reader import Diagnostic, Span


@dataclass(frozen=True)
class Location:
    """A source range: absolute ``file``, code point offsets, 1-based line and column."""

    file: str
    start: int
    end: int
    line: int
    column: int


@dataclass(frozen=True)
class Issue:
    """One error or warning. ``trace`` lists enclosing macro expansions, outermost first."""

    severity: str
    message: str
    code: str | None = None
    location: Location | None = None
    trace: tuple[Location, ...] = ()


class UsageError(Exception):
    """An invalid lizpc option, reported instead of exiting the process."""


class _Parser(argparse.ArgumentParser):
    """Raise on usage errors and never print: stdout may be an editor channel."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, add_help=False, **kwargs)

    def _print_message(self, message, file=None):
        pass

    def error(self, message):
        raise UsageError(message)

    def exit(self, status=0, message=None):
        raise UsageError((message or "").strip() or f"lizpc exited with status {status}")


def _absolute(directory: Path, path: Path | None) -> Path | None:
    if path is None or path.is_absolute():
        return path
    return directory / path


def _location(directory: Path, span: Span) -> Location:
    file = span.source
    if not os.path.isabs(file):
        file = os.path.normpath(directory / file)
    return Location(file, span.start, span.end, span.line, span.column)


def _issue(directory: Path, severity: str, diagnostic: Diagnostic) -> Issue:
    return Issue(
        severity, diagnostic.message, diagnostic.code,
        _location(directory, diagnostic.span) if diagnostic.span is not None else None,
        tuple(_location(directory, frame) for frame in diagnostic.trace))


def check(arguments: Sequence[str], *, directory: str | Path,
          overrides: Mapping[str, str] | None = None) -> tuple[Issue, ...]:
    """Check ``lizpc ARGUMENTS`` as if run in ``directory``.

    ``overrides`` maps file paths to unsaved text that replaces the file's
    contents. ``--out-dir`` is accepted and ignored: nothing is written.
    """
    directory = Path(directory)
    parser = make_parser(_Parser)
    try:
        args = parser.parse_args(list(arguments))
        args.source = _absolute(directory, args.source)
        args.trait = _absolute(directory, args.trait)
        args.behavior_source = _absolute(directory, args.behavior_source)
        args.vm_source = [_absolute(directory, path) for path in args.vm_source]
        with source_overrides({str(_absolute(directory, Path(path))): text
                               for path, text in (overrides or {}).items()}):
            result = analyze(parser, args)
    except UsageError as exc:
        return (Issue("error", f"lizpc: {exc}"),)
    except (OSError, ValueError) as exc:
        # Some build steps rewrap a located Diagnostic as a plain ValueError
        # ("raise ... from"); recover the original to keep its span and trace.
        cause = exc
        while cause is not None and not isinstance(cause, Diagnostic):
            cause = cause.__cause__
        if cause is not None:
            return (_issue(directory, "error", cause),)
        return (Issue("error", str(exc)),)
    return tuple(_issue(directory, "warning", warning) if isinstance(warning, Diagnostic)
                 else Issue("warning", str(warning))
                 for warning in result.warnings)
