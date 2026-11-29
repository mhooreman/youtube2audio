"""Implementation of the application logic."""

import dataclasses
import enum
import functools
import pathlib
import re
import shlex
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import types
import typing

import click
from loguru import logger

_AUDIO_SUFFIX_TO_FORMAT: typing.Final[typing.Mapping[str, str]] = (
    types.MappingProxyType({
        "aac": "aac",
        "flac": "flac",
        "m4a": "m4a",
        "mp3": "mp3",
        "opus": "opus",
        "ogg": "vorbis",
        "wav": "wav",
    })
)
_REQUIRED_CMDLINE_TOOLS: typing.Final[tuple[str, ...]] = (
    "ffmpeg", "yt-dlp",
    "ffprobe",  # might be used, not guaranteed to be provided by ffmpeg
)


@enum.unique
class ExitCode(enum.IntEnum):
    """Exit codes for the application."""

    SUCCESS = 0  # Won't be used, but fixing 0 so that next are > 0
    MISSING_DEP = enum.auto()
    COMMAND_FAILED = enum.auto()


def _iterable_to_sep_and_last(
    vals: typing.Iterable[object],
    *,
    sep: str = ", ",
    last: str = " and ",
) -> str | None:
    tvals = tuple(map(str, vals))

    match len(tvals):
        case 0:
            return None
        case 1:
            return tvals[0]
        case _:
            return sep.join(tvals[:-1]) + last + tvals[-1]


class _DepsChecker:
    def __call__(self) -> bool:
        """Return True if all dependencies are present."""
        missing: tuple[str, ...] = tuple(
            x
            for x in _REQUIRED_CMDLINE_TOOLS
            if shutil.which(x) is None
        )
        if missing:
            tmissing = _iterable_to_sep_and_last(missing)
            msg = (
                "The following dependencies are missing or not available in "
                f"the PATH: {tmissing}."
            )
            logger.critical(msg)
            return False
        return True


@dataclasses.dataclass(kw_only=True, frozen=True)
class App:
    """Provide the application as callable instances."""

    youtube_id: str
    path_to: pathlib.Path

    def __call__(self) -> None:
        """Execute the instance."""  # ruff: ignore[docstring-missing-exception]
        if not _DepsChecker()():
            raise SystemExit(ExitCode.MISSING_DEP)
        if not self._run_command():
            raise SystemExit(ExitCode.COMMAND_FAILED)

    def _run_command(self) -> bool:
        logger.debug(f"Running {shlex.join(self._command_tuple)}")
        try:
            st = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
                self._command_tuple,
                capture_output=False,
                check=False,
                shell=False,
            )
        except OSError as e:
            logger.error(f"Extraction failed: {e}")
            return False
        if st.returncode == 0:
            return True
        logger.warning(f"Extraction failed with return code: {st.returncode}")
        return False

    @property
    def _youtube_url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.youtube_id}"

    @property
    def _audio_format(self) -> str:
        return _AUDIO_SUFFIX_TO_FORMAT[self.path_to.suffix.lower()[1:]]

    @functools.cached_property
    def _command_tuple(self) -> tuple[str, ...]:
        # Escape literal percent signs to prevent yt-dlp from
        # interpreting the destination path as an output template.
        # So, % becomes %%.
        return (
            "yt-dlp",
            "--verbose",
            "-x",
            "--audio-format", self._audio_format,
            "--audio-quality", "0",
            "--embed-metadata",
            "--embed-thumbnail",
            "--no-playlist",
            "-o", str(self.path_to).replace("%", "%%"),
            self._youtube_url,
        )


def _verify_youtube_id(
    _click_ctx: click.Context,  # cf. pyproject: _click_ctx is dummy
    _click_param: click.Parameter,  # cf. pyproject: _click_param is dummy
    value: str,
) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        msg = "Expected 11 letters, numbers, _ or -"
        raise click.BadParameter(msg)
    return value


def _verify_path_to(
    _click_ctx: click.Context,  # cf. pyproject: _click_ctx is dummy
    _click_param: click.Parameter,  # cf. pyproject: _click_param is dummy
    value: pathlib.Path,
) -> pathlib.Path:
    if (ext := value.suffix.lower()[1:]) not in _AUDIO_SUFFIX_TO_FORMAT:
        supported = _iterable_to_sep_and_last(
            _AUDIO_SUFFIX_TO_FORMAT, last=" or "
        )
        msg = f"Unsupported {ext} output file. Expected: {supported}"
        raise click.BadParameter(msg)
    return value


@click.command()
@click.version_option()
@click.argument(
    "youtube_id", type=str, required=True, callback=_verify_youtube_id
)
@click.argument(
    "path_to", required=True,
    type=click.Path(dir_okay=False, writable=True, path_type=pathlib.Path),
    callback=_verify_path_to
)
def main(youtube_id: str, path_to: pathlib.Path) -> None:
    """Extract audio from youtube video as mp3-like audio files.

    Supported audio formats include mp3, m4a, aac, etc. Exhaustive list
    will be provided by the command line if an unknown format (based on file
    suffix) is requested.

    The youtube id is "what's after ?v=" in the youtube url. For example,
    the id of https://www.youtube.com/watch?v=ujuPiSGQekk is ujuPiSGQekk.
    """
    App(youtube_id=youtube_id, path_to=path_to)()
