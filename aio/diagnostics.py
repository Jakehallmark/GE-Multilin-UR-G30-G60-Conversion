"""
Application & conversion error diagnostics:
  - Captures app-level exceptions (sys.excepthook, threading.excepthook) and
    conversion/verification errors into a rolling session log.
  - Packages diagnostic logs, tracebacks, conversion output, and verification
    mismatches into a timestamped .zip archive.
  - Opens a pre-filled mailto: draft to SUPPORT_EMAIL and highlights the .zip
    in File Explorer for one-drag attachment.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
import threading
import traceback
import urllib.parse
import webbrowser
import zipfile
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

SUPPORT_EMAIL = "jacob.hallmark@powersecure.com"


def _writable_subdir(sub: str) -> Path:
    """Return a writable %LOCALAPPDATA% subdir, falling back to TEMP if locked down."""
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "G30-to-G60-Converter" / sub,
        Path(tempfile.gettempdir()) / "G30-to-G60-Converter" / sub,
    ]
    for path in candidates:
        if not str(path).strip():
            continue
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            continue
    return Path(tempfile.gettempdir())


def diagnostics_root_dir() -> Path:
    local_root = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))
    return local_root / "G30-to-G60-Converter"


def app_log_file() -> Path:
    return _writable_subdir("logs") / "app.log"


def error_reports_dir() -> Path:
    return _writable_subdir("error_reports")


@dataclass(frozen=True)
class DiagnosticBundle:
    zip_path: Path
    title: str
    summary: str
    context: str
    created_at: str


class DiagnosticsRecorder:
    """Thread-safe session logger and diagnostic ZIP builder."""

    def __init__(self, app_version: str = "") -> None:
        self.app_version = app_version
        self._lock = threading.Lock()
        self._buffer: deque[str] = deque(maxlen=1000)
        self._on_unhandled: Optional[Callable[[DiagnosticBundle], None]] = None
        self._prev_sys_hook = sys.excepthook
        self._prev_thread_hook = threading.excepthook

    def log(self, level: str, message: str) -> None:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] [{level.upper():5s}] {message}"
        with self._lock:
            self._buffer.append(line)
            try:
                with open(app_log_file(), "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except OSError:
                pass

    def recent_log_text(self) -> str:
        with self._lock:
            return "\n".join(self._buffer)

    def install_global_hooks(
        self,
        on_unhandled: Optional[Callable[[DiagnosticBundle], None]] = None,
    ) -> None:
        self._on_unhandled = on_unhandled

        def _sys_hook(exc_type, exc_value, exc_tb) -> None:
            tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
            self.log("ERROR", f"Unhandled application exception: {exc_value}")
            try:
                bundle = self.create_error_zip(
                    title="Application Error",
                    summary=f"{exc_type.__name__}: {exc_value}",
                    context="Unhandled exception in GUI thread",
                    traceback_text=tb_text,
                )
                if self._on_unhandled is not None:
                    self._on_unhandled(bundle)
            except Exception:
                pass
            if self._prev_sys_hook is not None:
                self._prev_sys_hook(exc_type, exc_value, exc_tb)

        def _thread_hook(args: threading.ExceptHookArgs) -> None:
            tb_text = "".join(
                traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)
            )
            tname = args.thread.name if args.thread else "background"
            self.log("ERROR", f"Unhandled thread ({tname}) exception: {args.exc_value}")
            try:
                bundle = self.create_error_zip(
                    title="Background Task Error",
                    summary=f"{args.exc_type.__name__}: {args.exc_value}",
                    context=f"Unhandled exception in thread '{tname}'",
                    traceback_text=tb_text,
                )
                if self._on_unhandled is not None:
                    self._on_unhandled(bundle)
            except Exception:
                pass
            if self._prev_thread_hook is not None:
                self._prev_thread_hook(args)

        sys.excepthook = _sys_hook
        threading.excepthook = _thread_hook

    def create_error_zip(
        self,
        *,
        title: str,
        summary: str,
        context: str = "",
        traceback_text: str = "",
        conversion_log: str = "",
        verification_details: str = "",
        source_file: Optional[Path] = None,
        target_label: str = "",
        include_source_file: bool = False,
        dest_dir: Optional[Path] = None,
    ) -> DiagnosticBundle:
        now = datetime.now()
        stamp = now.strftime("%Y%m%d_%H%M%S")
        out_root = dest_dir or error_reports_dir()
        out_root.mkdir(parents=True, exist_ok=True)
        zip_path = out_root / f"G30-G60-Error-Report-{stamp}.zip"
        counter = 2
        while zip_path.exists():
            zip_path = out_root / f"G30-G60-Error-Report-{stamp}_{counter}.zip"
            counter += 1

        env_lines = [
            "G30 to G60 Converter — Diagnostic Error Report",
            "=" * 64,
            f"Created        : {now.strftime('%Y-%m-%d %H:%M:%S')}",
            f"App version    : {self.app_version or '(unknown)'}",
            f"Frozen exe     : {bool(getattr(sys, 'frozen', False))}",
            f"OS             : {platform.platform()}",
            f"Python         : {sys.version.splitlines()[0]}",
            f"Error title    : {title}",
            f"Summary        : {summary}",
        ]
        if context:
            env_lines.append(f"Context        : {context}")
        if source_file is not None:
            env_lines.append(f"Source file    : {source_file.name}")
        if target_label:
            env_lines.append(f"Target base    : {target_label}")
        if traceback_text:
            env_lines.extend(["", "Traceback", "-" * 64, traceback_text.rstrip()])

        summary_doc = "\n".join(env_lines) + "\n"
        session_log = self.recent_log_text()

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("error_summary.txt", summary_doc.encode("utf-8"))
            if conversion_log.strip():
                zf.writestr("conversion_log.txt", conversion_log.encode("utf-8", errors="replace"))
            if verification_details.strip():
                zf.writestr(
                    "verification_report.txt",
                    verification_details.encode("utf-8", errors="replace"),
                )
            if session_log.strip():
                zf.writestr("app_session.log", session_log.encode("utf-8", errors="replace"))
            else:
                # Include persisted app.log tail if available
                log_path = app_log_file()
                if log_path.is_file():
                    tail = "\n".join(
                        log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-500:]
                    )
                    zf.writestr("app_session.log", tail.encode("utf-8", errors="replace"))
            if include_source_file and source_file is not None and source_file.is_file():
                zf.write(source_file, arcname=f"source/{source_file.name}")

        self.log("INFO", f"Diagnostic ZIP written: {zip_path}")
        return DiagnosticBundle(
            zip_path=zip_path,
            title=title,
            summary=summary,
            context=context,
            created_at=now.strftime("%Y-%m-%d %H:%M:%S"),
        )


def reveal_in_explorer(path: Path) -> None:
    """Open Windows Explorer with *path* highlighted (or its parent folder)."""
    target = path.resolve()
    if sys.platform == "win32":
        if target.is_file():
            subprocess.Popen(["explorer", f"/select,{target}"])
        elif target.is_dir():
            os.startfile(target)
        elif target.parent.is_dir():
            os.startfile(target.parent)
    else:
        webbrowser.open(target.parent.as_uri())


def open_email_with_bundle(
    bundle: DiagnosticBundle,
    *,
    app_version: str = "",
    recipient: str = SUPPORT_EMAIL,
) -> None:
    """Open default email client with pre-filled subject/body and highlight the ZIP."""
    ver = app_version or "unknown"
    subject = f"[G30-to-G60 Converter v{ver}] {bundle.title}: {bundle.summary[:80]}"
    body = (
        f"Hi Jacob,\n\n"
        f"I ran into an issue in G30 to G60 Converter (v{ver}).\n\n"
        f"Error: {bundle.title}\n"
        f"Summary: {bundle.summary}\n"
        f"Context: {bundle.context or 'N/A'}\n"
        f"Time: {bundle.created_at}\n\n"
        f"Diagnostic ZIP file (please attach from the Explorer window that just opened):\n"
        f"  {bundle.zip_path}\n\n"
        f"Additional notes:\n"
    )
    mailto = (
        f"mailto:{urllib.parse.quote(recipient)}"
        f"?subject={urllib.parse.quote(subject)}"
        f"&body={urllib.parse.quote(body)}"
    )
    webbrowser.open(mailto)
    reveal_in_explorer(bundle.zip_path)
