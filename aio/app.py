"""
Standalone G30 → G60 Relay Settings Converter GUI (Flet).

Split-Rail Studio layout:
  - Single Convert: auto-detects G30 .urs or .xml, inspects source firmware &
    order code, converts to selected G60 firmware (8.4x–8.8x), writes a full
    HTML conversion report (_OR.html) beside every output, and runs post-write
    register verification.
  - Batch Queue: drop/add multiple G30 files and convert all to a single target
    G60 firmware into a chosen destination folder, with strict per-file
    isolation and non-colliding output names.
  - Base Templates: inspect bundled G60 templates and Analogoperand CSV maps.
  - Tabbed About dialog: About, Converter What's New, and G30/G60 Firmware notes.
  - Diagnostics: captures app & conversion errors, packages logs into a ZIP,
    and prompts to email jacob.hallmark@powersecure.com.
"""

from __future__ import annotations

import io
import os
import sys
import traceback
import webbrowser
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent


def _bootstrap_flet_desktop_for_frozen() -> None:
    """Use bundled Flet desktop client from a writable %LOCALAPPDATA% dir."""
    if not getattr(sys, "frozen", False) or os.environ.get("FLET_VIEW_PATH"):
        return

    bundle_root = Path(getattr(sys, "_MEIPASS", APP_DIR))
    archive = bundle_root / "flet_desktop" / "app" / "flet-windows.zip"
    if not archive.is_file():
        return

    try:
        import flet_desktop.version as flet_desktop_version  # type: ignore[import-untyped]
    except ImportError:
        return

    local_root = Path(
        os.environ.get("LOCALAPPDATA", os.environ.get("TEMP", "."))
    )
    cache_root = (
        local_root
        / "G30-to-G60-Converter"
        / f"flet-desktop-{flet_desktop_version.version}"
    )
    client_dir = cache_root / "flet"
    client_exe = client_dir / "flet.exe"
    ready_marker = cache_root / ".ready"

    if ready_marker.is_file() and client_exe.is_file():
        os.environ["FLET_VIEW_PATH"] = str(client_dir)
        return

    cache_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as zf:
        zf.extractall(cache_root)

    if not client_exe.is_file():
        raise FileNotFoundError(
            f"Bundled Flet desktop client is missing flet.exe after extracting {archive}"
        )

    ready_marker.touch()
    os.environ["FLET_VIEW_PATH"] = str(client_dir)


if getattr(sys, "frozen", False):
    _bootstrap_flet_desktop_for_frozen()
    _bundle_root = Path(getattr(sys, "_MEIPASS", APP_DIR))
    for _path in (_bundle_root, APP_DIR):
        if str(_path) not in sys.path:
            sys.path.insert(0, str(_path))
else:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    if str(APP_DIR) not in sys.path:
        sys.path.insert(0, str(APP_DIR))

import flet as ft  # noqa: E402

from convert_g30_to_g60 import (  # noqa: E402
    _COM1_RELOCATABLE_LABELS,
    _COM1_TO_COM2_LABELS,
    _DNP_CHANNEL_PORT_LABELS,
    _MODBUS_SLAVE_ADDRESS_LABEL,
    convert,
    derive_g30_identity_from_urs_stem,
    derive_output_device_name,
    derive_output_file_stem,
    detect_modbus_slave_address,
    parse_xml,
    plan_com_port_relocation,
    resolve_analogoperand_csv_detailed,
    ur_title_case,
    validate_g30_settings_xml,
    validate_modbus_slave_address,
)
from convert_g30_to_g60_urs import (  # noqa: E402
    UrsConversionStats,
    convert_urs,
    firmware_dir,
)
from urs_io import find_companion_xml, parse_urs_file, resolve_urs_template  # noqa: E402
from verify_conversion import VerificationResult, write_verification_report  # noqa: E402

from app_version import get_version_info  # noqa: E402
from base_templates import BaseTemplateInfo, app_base_dir, discover_base_templates  # noqa: E402
from diagnostics import (  # noqa: E402
    SUPPORT_EMAIL,
    DiagnosticBundle,
    DiagnosticsRecorder,
    open_email_with_bundle,
    reveal_in_explorer,
)
from release_notes_data import (  # noqa: E402
    CONVERTER_CHANGELOG,
    G30_FIRMWARE_NOTES,
    G60_FIRMWARE_NOTES,
)


def _click(handler: Any) -> Any:
    return handler


def _controls(controls: list[Any]) -> list[ft.Control]:
    return cast(list[ft.Control], controls)


@dataclass(frozen=True)
class Palette:
    navy: str
    background: str
    sidebar: str
    card: str
    border: str
    text: str
    dim: str
    accent: str
    ok: str
    ok_bg: str
    warn: str
    warn_bg: str
    error: str
    error_bg: str
    on_accent: str
    chip_bg: str
    selected_bg: str
    log_bg: str


LIGHT_PALETTE = Palette(
    navy="#1a2744",
    background="#f4f6f9",
    sidebar="#eaeef4",
    card="#ffffff",
    border="#d8dee8",
    text="#1a1d23",
    dim="#5c6676",
    accent="#1d6fb8",
    ok="#157347",
    ok_bg="#e8f5ee",
    warn="#a15c07",
    warn_bg="#fef5e7",
    error="#b91c1c",
    error_bg="#fdecec",
    on_accent="#ffffff",
    chip_bg="#e8f1fb",
    selected_bg="#edf5fd",
    log_bg="#f0f3f8",
)

DARK_PALETTE = Palette(
    navy="#e8edf5",
    background="#11151d",
    sidebar="#171c27",
    card="#1d2432",
    border="#2d3649",
    text="#eaedf2",
    dim="#97a2b5",
    accent="#4a9eed",
    ok="#3ecf7a",
    ok_bg="#142e21",
    warn="#f0a84b",
    warn_bg="#332512",
    error="#f27474",
    error_bg="#36181a",
    on_accent="#ffffff",
    chip_bg="#1b2e47",
    selected_bg="#1a2a40",
    log_bg="#141923",
)


def default_output_dir() -> Path:
    return Path.home() / "Desktop" / "G60_Conversion"


def _human_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


@dataclass
class SourceFileInfo:
    path: Path
    fmt: str  # "urs" or "xml"
    g30_fw: str
    order_code: str
    device_name_raw: str
    register_count: int
    size_bytes: int
    csv_status: str  # "exact" | "fallback" | "xml" | "missing"
    csv_note: str
    com_relocation_note: str = ""
    modbus_status: str = "missing"  # "found" | "default_254" | "missing"
    modbus_address: int | None = None
    error: str = ""


@dataclass
class BatchItem:
    info: SourceFileInfo
    status: str = "queued"  # queued | running | ok | mismatch | error
    status_detail: str = ""
    modbus_input: str = ""
    output_path: Path | None = None
    report_path: Path | None = None
    verification: VerificationResult | None = None
    log_text: str = ""
    traceback_text: str = ""


def inspect_g30_file(path: Path, target_fw: str = "") -> SourceFileInfo:
    """Read-only inspection of a G30 .urs or .xml file for live UI display."""
    if not path.is_file():
        return SourceFileInfo(
            path=path, fmt="", g30_fw="", order_code="", device_name_raw="",
            register_count=0, size_bytes=0, csv_status="missing", csv_note="",
            error="File not found.",
        )

    ext = path.suffix.lower()
    size = path.stat().st_size
    if ext == ".urs":
        try:
            parsed = parse_urs_file(path)
        except Exception as exc:
            return SourceFileInfo(
                path=path, fmt="urs", g30_fw="", order_code="", device_name_raw="",
                register_count=0, size_bytes=size, csv_status="missing", csv_note="",
                error=f"Could not parse .urs file: {exc}",
            )
        order_code = (parsed.order_code or "").strip()
        if order_code.upper().startswith("G60"):
            return SourceFileInfo(
                path=path, fmt="urs", g30_fw=parsed.firmware_version,
                order_code=order_code, device_name_raw="",
                register_count=len(parsed.data_rows), size_bytes=size,
                csv_status="missing", csv_note="",
                error="This file is a G60 export. Select a G30 source file.",
            )
        if order_code and not order_code.upper().startswith("G30"):
            return SourceFileInfo(
                path=path, fmt="urs", g30_fw=parsed.firmware_version,
                order_code=order_code, device_name_raw="",
                register_count=len(parsed.data_rows), size_bytes=size,
                csv_status="missing", csv_note="",
                error=f"Unexpected relay model ({order_code}). Expected a G30 export.",
            )

        companion = find_companion_xml(path)
        g30_fw = parsed.firmware_version or ""
        if companion and companion.exists():
            try:
                comp_root = parse_xml(companion)
                dev_raw = comp_root.get("deviceName", order_code)
                g30_fw = comp_root.get("version", g30_fw) or g30_fw
            except Exception:
                dev_raw = derive_g30_identity_from_urs_stem(path.stem)
        else:
            dev_raw = derive_g30_identity_from_urs_stem(path.stem)

        fw_root = firmware_dir()
        g30_csv, g30_exp, g30_exact = resolve_analogoperand_csv_detailed(
            fw_root / "g30", preferred_fw=g30_fw
        )
        g60_csv, _g60_exp, _g60_exact = resolve_analogoperand_csv_detailed(
            fw_root / "g60", preferred_fw=target_fw
        )
        if companion and companion.exists():
            csv_status = "exact"
            csv_note = f"Companion XML found ({companion.name}) — full signal table active."
        elif g30_csv and g60_csv and g30_exact:
            csv_status = "exact"
            csv_note = f"Exact Analogoperand CSV match: {g30_csv.name} + {g60_csv.name}"
        elif g30_csv and g60_csv:
            csv_status = "fallback"
            csv_note = (
                f"Legacy G30 FW {g30_fw or '?'}: missing _{g30_exp}.csv; using {g30_csv.name} "
                "fallback + URS annotations (verify User Display Pages in EnerVista)."
            )
        else:
            csv_status = "missing"
            csv_note = "Analogoperand CSV tables unavailable; User Display remapping limited."

        urs_lookup = parsed.data_lookup()
        g30_serial_values = {
            lbl: urs_lookup[(lbl, "1", "1", "1")].value
            for lbl in (*_COM1_RELOCATABLE_LABELS, *_COM1_TO_COM2_LABELS)
            if (lbl, "1", "1", "1") in urs_lookup
        }
        g30_dnp_ports = {
            lbl: (urs_lookup[(lbl, "1", "1", "1")].value, "")
            for lbl in _DNP_CHANNEL_PORT_LABELS
            if (lbl, "1", "1", "1") in urs_lookup
        }
        com_plan = plan_com_port_relocation(
            order_code,
            g30_serial_values,
            g60_has_com1=False,
            g60_has_com2=True,
            g30_dnp_ports=g30_dnp_ports,
        )

        mb_row = urs_lookup.get((_MODBUS_SLAVE_ADDRESS_LABEL, "1", "1", "1"))
        modbus_status, modbus_address = detect_modbus_slave_address(
            mb_row.value if mb_row is not None else None
        )

        return SourceFileInfo(
            path=path,
            fmt="urs",
            g30_fw=g30_fw,
            order_code=order_code,
            device_name_raw=dev_raw,
            register_count=len(parsed.data_rows),
            size_bytes=size,
            csv_status=csv_status,
            csv_note=csv_note,
            com_relocation_note=com_plan.reason if com_plan.active else "",
            modbus_status=modbus_status,
            modbus_address=modbus_address,
        )

    if ext == ".xml":
        try:
            root = validate_g30_settings_xml(path)
        except Exception as exc:
            return SourceFileInfo(
                path=path, fmt="xml", g30_fw="", order_code="", device_name_raw="",
                register_count=0, size_bytes=size, csv_status="missing", csv_note="",
                error=str(exc),
            )
        reg_count = sum(1 for _ in root.iter("Setting"))
        g30_serial_values = {}
        g30_dnp_ports = {}
        raw_modbus: str | None = None
        for s in root.iter("Setting"):
            if (s.get("group", "0"), s.get("module", "0"), s.get("item", "0"), s.get("bit", "0")) != ("1", "1", "1", "0"):
                continue
            lid = s.get("labelID", "")
            if lid in _COM1_RELOCATABLE_LABELS or lid in _COM1_TO_COM2_LABELS:
                g30_serial_values[lid] = s.get("value", "")
            elif lid in _DNP_CHANNEL_PORT_LABELS:
                g30_dnp_ports[lid] = (s.get("value", ""), s.get("EnumValue", ""))
            elif lid == _MODBUS_SLAVE_ADDRESS_LABEL:
                raw_modbus = s.get("value", "")
        order_code = root.get("orderCode", "")
        com_plan = plan_com_port_relocation(
            order_code,
            g30_serial_values,
            g60_has_com1=False,
            g60_has_com2=True,
            g30_dnp_ports=g30_dnp_ports,
        )
        modbus_status, modbus_address = detect_modbus_slave_address(raw_modbus)
        return SourceFileInfo(
            path=path,
            fmt="xml",
            g30_fw=root.get("version", ""),
            order_code=order_code,
            device_name_raw=root.get("deviceName", ""),
            register_count=reg_count,
            size_bytes=size,
            csv_status="xml",
            csv_note="XML export includes embedded EnumType 10013 signal table + full HTML report (_OR.html).",
            com_relocation_note=com_plan.reason if com_plan.active else "",
            modbus_status=modbus_status,
            modbus_address=modbus_address,
        )

    return SourceFileInfo(
        path=path, fmt="", g30_fw="", order_code="", device_name_raw="",
        register_count=0, size_bytes=size, csv_status="missing", csv_note="",
        error="Unsupported file type. Select a G30 .urs or .xml export.",
    )


def predict_output_stem(info: SourceFileInfo, template: BaseTemplateInfo) -> str:
    dev = ur_title_case(
        derive_output_device_name(
            info.device_name_raw or info.path.stem,
            template.order_code or "G60",
        )
    )
    return derive_output_file_stem(dev, template.version)


class ConverterStudio:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.version_info = get_version_info()
        self.diagnostics = DiagnosticsRecorder(app_version=self.version_info.display)
        self.diagnostics.log("INFO", f"App started ({self.version_info.display})")

        self.file_picker = ft.FilePicker()
        page.services.append(self.file_picker)

        self.templates: list[BaseTemplateInfo] = []
        self.selected_template_idx = 0

        # Navigation & tab state
        self.nav_mode = "single"  # single | batch | templates
        self.inspector_tab = "verify"  # verify | mapping | log
        self.about_tab = "about"  # about | changelog | firmware
        self.fw_notes_side = "g60"  # g60 | g30

        # Single-convert state
        self.single_info: SourceFileInfo | None = None
        self.single_out_dir = str(default_output_dir())
        self.single_modbus_input = ""
        self.single_busy = False
        self.single_log = ""
        self.single_error = ""
        self.single_output: Path | None = None
        self.single_report: Path | None = None
        self.single_verification: VerificationResult | None = None
        self.single_vr_path: Path | None = None
        self.single_stats: UrsConversionStats | None = None

        # Batch-queue state (strictly isolated per item)
        self.batch_items: list[BatchItem] = []
        self.batch_out_dir = str(default_output_dir())
        self.batch_busy = False
        self.batch_progress_text = ""

        # Error dialog state
        self._pending_bundle: DiagnosticBundle | None = None
        self._pending_bundle_kwargs: dict[str, Any] = {}
        self._include_source_in_zip = False

        # Dialog instances
        self.about_dialog = ft.AlertDialog(modal=True)
        self.error_dialog = ft.AlertDialog(modal=True)
        self.modbus_dialog = ft.AlertDialog(modal=True)

        # Root layout containers
        self.rail_container = ft.Container(width=206)
        self.main_container = ft.Container(expand=True)

        self._configure_page()
        self._reload_bases()
        self.diagnostics.install_global_hooks(on_unhandled=self._on_unhandled_bundle)
        self._render()

    @property
    def _pal(self) -> Palette:
        return DARK_PALETTE if self._is_dark_effective() else LIGHT_PALETTE

    def _is_dark_effective(self) -> bool:
        mode = self.page.theme_mode
        if mode == ft.ThemeMode.DARK:
            return True
        if mode == ft.ThemeMode.LIGHT:
            return False
        brightness = getattr(self.page, "platform_brightness", ft.Brightness.LIGHT)
        return brightness == ft.Brightness.DARK

    def _configure_page(self) -> None:
        self.page.title = f"G30 → G60 Converter {self.version_info.version}"
        self.page.padding = 0
        self.page.theme_mode = ft.ThemeMode.SYSTEM
        self.page.window.width = 1040
        self.page.window.height = 740
        self.page.window.min_width = 860
        self.page.window.min_height = 620
        self.page.on_platform_brightness_change = self._on_platform_brightness_change
        self._apply_theme()

    def _apply_theme(self) -> None:
        pal = self._pal
        self.page.bgcolor = pal.background
        self.page.theme = ft.Theme(font_family="Segoe UI", color_scheme_seed=pal.accent)
        self.page.dark_theme = ft.Theme(font_family="Segoe UI", color_scheme_seed=pal.accent)

    def _on_platform_brightness_change(self, _e: ft.PlatformBrightnessChangeEvent) -> None:
        if self.page.theme_mode == ft.ThemeMode.SYSTEM:
            self._apply_theme()
            self._render()

    async def _toggle_theme(self, _e: ft.ControlEvent) -> None:
        self.page.theme_mode = (
            ft.ThemeMode.LIGHT if self._is_dark_effective() else ft.ThemeMode.DARK
        )
        self._apply_theme()
        self._render()

    def _reload_bases(self) -> None:
        self.templates = discover_base_templates(app_base_dir())
        if not self.templates:
            return
        # Default to G60 Base.xml (860), or newest if absent
        default_idx = next(
            (i for i, t in enumerate(self.templates) if t.path.name == "G60 Base.xml"),
            len(self.templates) - 1,
        )
        self.selected_template_idx = default_idx

    def _selected_template(self) -> BaseTemplateInfo:
        if not self.templates:
            raise ValueError("No G60 base templates found in bundled bases/ folder.")
        return self.templates[self.selected_template_idx]

    def _on_unhandled_bundle(self, bundle: DiagnosticBundle) -> None:
        self._pending_bundle = bundle
        self._pending_bundle_kwargs = {}
        try:
            self.page.run_task(self._open_error_dialog_async)
        except Exception:
            pass

    def _show_snackbar(self, message: str) -> None:
        self.page.show_dialog(ft.SnackBar(content=ft.Text(message)))

    # ── Render root ──────────────────────────────────────────────────────────

    def _render(self) -> None:
        pal = self._pal
        self.rail_container.bgcolor = pal.sidebar
        self.rail_container.border = ft.Border(right=ft.BorderSide(1, pal.border))
        self.rail_container.content = self._build_rail()

        self.main_container.bgcolor = pal.background
        self.main_container.content = self._build_main_view()

        if not self.page.controls:
            self.page.add(
                ft.Row(
                    expand=True,
                    spacing=0,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    controls=_controls([self.rail_container, self.main_container]),
                )
            )
        else:
            self.page.update()

    # ── Left Navigation Rail (Clean — no Bundled Assets footer box) ──────────

    def _build_rail(self) -> ft.Control:
        pal = self._pal

        def nav_button(key: str, icon: Any, label: str, badge_text: str = "") -> ft.Control:
            active = self.nav_mode == key
            row_controls: list[ft.Control] = [
                ft.Icon(icon, size=18, color=pal.accent if active else pal.dim),
                ft.Text(
                    label,
                    size=13,
                    weight=ft.FontWeight.W_600 if active else ft.FontWeight.W_500,
                    color=pal.accent if active else pal.text,
                    expand=True,
                ),
            ]
            if badge_text:
                row_controls.append(
                    ft.Container(
                        bgcolor=pal.chip_bg if active else pal.card,
                        border=ft.Border.all(1, pal.border),
                        border_radius=10,
                        padding=ft.Padding.symmetric(horizontal=7, vertical=1),
                        content=ft.Text(
                            badge_text,
                            size=11,
                            weight=ft.FontWeight.W_600,
                            color=pal.accent if active else pal.dim,
                        ),
                    )
                )
            return ft.Container(
                bgcolor=pal.selected_bg if active else None,
                border=ft.Border(
                    left=ft.BorderSide(3, pal.accent if active else "transparent")
                ),
                border_radius=6,
                padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                on_click=lambda _e, k=key: self._set_nav(k),
                content=ft.Row(spacing=10, controls=row_controls),
            )

        def footer_button(icon: Any, label: str, on_click: Any) -> ft.Control:
            return ft.Container(
                border_radius=6,
                padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                on_click=_click(on_click),
                content=ft.Row(
                    spacing=10,
                    controls=[
                        ft.Icon(icon, size=17, color=pal.dim),
                        ft.Text(label, size=12, color=pal.dim, weight=ft.FontWeight.W_500),
                    ],
                ),
            )

        batch_badge = str(len(self.batch_items)) if self.batch_items else ""

        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=16),
            content=ft.Column(
                expand=True,
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=_controls([
                    ft.Column(
                        spacing=16,
                        controls=_controls([
                            # Brand header
                            ft.Container(
                                padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                                content=ft.Row(
                                    spacing=10,
                                    controls=[
                                        ft.Container(
                                            width=32,
                                            height=32,
                                            border_radius=8,
                                            bgcolor=pal.accent,
                                            alignment=ft.Alignment.CENTER,
                                            content=ft.Text(
                                                "UR",
                                                size=13,
                                                weight=ft.FontWeight.W_700,
                                                color=pal.on_accent,
                                            ),
                                        ),
                                        ft.Column(
                                            spacing=1,
                                            controls=[
                                                ft.Text(
                                                    "G30 → G60",
                                                    size=14,
                                                    weight=ft.FontWeight.W_700,
                                                    color=pal.navy,
                                                ),
                                                ft.Text(
                                                    f"v{self.version_info.version}",
                                                    size=11,
                                                    color=pal.dim,
                                                ),
                                            ],
                                        ),
                                    ],
                                ),
                            ),
                            ft.Divider(height=1, color=pal.border),
                            ft.Column(
                                spacing=4,
                                controls=_controls([
                                    nav_button("single", ft.Icons.TRANSFORM, "Single Convert"),
                                    nav_button("batch", ft.Icons.LAYERS_OUTLINED, "Batch Queue", batch_badge),
                                    nav_button("templates", ft.Icons.MEMORY, "Base Templates"),
                                ]),
                            ),
                        ]),
                    ),
                    ft.Column(
                        spacing=2,
                        controls=_controls([
                            ft.Divider(height=1, color=pal.border),
                            footer_button(
                                ft.Icons.LIGHT_MODE if self._is_dark_effective() else ft.Icons.DARK_MODE,
                                "Light Mode" if self._is_dark_effective() else "Dark Mode",
                                self._toggle_theme,
                            ),
                            footer_button(
                                ft.Icons.BUG_REPORT_OUTLINED,
                                "Send Error Log",
                                self._manual_export_diagnostics,
                            ),
                            footer_button(
                                ft.Icons.INFO_OUTLINE,
                                "About & Changes",
                                self._open_about_dialog,
                            ),
                        ]),
                    ),
                ]),
            ),
        )

    def _set_nav(self, key: str) -> None:
        if self.single_busy or self.batch_busy:
            return
        self.nav_mode = key
        self._render()

    def _card(self, content: ft.Control, *, padding: int = 16, border_color: str | None = None) -> ft.Container:
        pal = self._pal
        return ft.Container(
            bgcolor=pal.card,
            border=ft.Border.all(1, border_color or pal.border),
            border_radius=10,
            padding=padding,
            content=content,
        )

    def _pill(self, text: str, fg: str, bg: str) -> ft.Container:
        return ft.Container(
            bgcolor=bg,
            border_radius=5,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            content=ft.Text(text, size=11, weight=ft.FontWeight.W_600, color=fg),
        )

    def _firmware_dropdown(self, *, disabled: bool = False) -> ft.Dropdown:
        pal = self._pal
        options = []
        for idx, t in enumerate(self.templates):
            tag = ""
            if t.path.name == "G60 Base.xml":
                tag = " (Default)"
            elif idx == len(self.templates) - 1:
                tag = " (Latest)"
            pair_note = "" if t.has_urs_pair else " [XML only]"
            options.append(
                ft.DropdownOption(
                    key=str(idx),
                    text=f"Firmware {t.version}{tag}{pair_note}",
                )
            )
        return ft.Dropdown(
            value=str(self.selected_template_idx) if self.templates else None,
            options=options,
            dense=True,
            disabled=disabled,
            border_color=pal.border,
            text_size=13,
            width=235,
            on_select=_click(self._on_select_firmware),
        )

    def _on_select_firmware(self, event: ft.ControlEvent) -> None:
        try:
            idx = int(event.control.value)
        except (TypeError, ValueError):
            return
        if 0 <= idx < len(self.templates):
            self.selected_template_idx = idx
            if self.single_info is not None:
                self.single_info = inspect_g30_file(
                    self.single_info.path, target_fw=self._selected_template().version
                )
            self._render()

    # ── Main View Router ─────────────────────────────────────────────────────

    def _build_main_view(self) -> ft.Control:
        if not self.templates:
            return ft.Container(
                padding=32,
                content=self._card(
                    ft.Column(
                        spacing=8,
                        controls=[
                            ft.Text("No G60 base templates found.", size=16, weight=ft.FontWeight.W_600, color=self._pal.error),
                            ft.Text(f"Expected G60 Base*.xml under {app_base_dir()}", size=13, color=self._pal.dim),
                        ],
                    )
                ),
            )
        if self.nav_mode == "batch":
            return self._build_batch_view()
        if self.nav_mode == "templates":
            return self._build_templates_view()
        return self._build_single_view()

    # ── VIEW 1: SINGLE CONVERT ───────────────────────────────────────────────

    def _build_single_view(self) -> ft.Control:
        pal = self._pal
        template = self._selected_template()
        info = self.single_info
        valid_source = info is not None and not info.error
        urs_blocked = valid_source and info.fmt == "urs" and not template.has_urs_pair

        async def browse_single(_e: ft.ControlEvent) -> None:
            files = await self.file_picker.pick_files(
                dialog_title="Select G30 source file (.urs or .xml)",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["urs", "xml"],
                allow_multiple=False,
            )
            if files and files[0].path:
                self.single_info = inspect_g30_file(Path(files[0].path), target_fw=template.version)
                self.single_modbus_input = ""
                self.single_error = ""
                self.single_log = ""
                self.single_output = None
                self.single_report = None
                self.single_verification = None
                self.single_vr_path = None
                self.single_stats = None
                self.diagnostics.log("INFO", f"Selected single source: {self.single_info.path.name}")
                self._render()

        async def browse_single_out(_e: ft.ControlEvent) -> None:
            directory = await self.file_picker.get_directory_path(
                dialog_title="Select output folder",
                initial_directory=self.single_out_dir or None,
            )
            if directory:
                self.single_out_dir = directory
                self._render()

        # Left card: Source G30
        if info is None:
            source_body = ft.Column(
                spacing=10,
                controls=_controls([
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text("SOURCE · G30", size=11, weight=ft.FontWeight.W_700, color=pal.dim),
                            self._pill(".URS / .XML Auto-Detect", pal.accent, pal.chip_bg),
                        ],
                    ),
                    ft.Text("No source file selected", size=15, weight=ft.FontWeight.W_600, color=pal.text),
                    ft.Text(
                        "Browse for a G30 .urs device export or UR Setup .xml export.",
                        size=12,
                        color=pal.dim,
                    ),
                    ft.Row(
                        controls=_controls([
                            ft.OutlinedButton(
                                content="Browse File…",
                                icon=ft.Icons.UPLOAD_FILE,
                                disabled=self.single_busy,
                                on_click=_click(browse_single),
                            )
                        ])
                    ),
                ]),
            )
        elif info.error:
            source_body = ft.Column(
                spacing=8,
                controls=_controls([
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text("SOURCE · G30", size=11, weight=ft.FontWeight.W_700, color=pal.dim),
                            self._pill("Invalid Source", pal.error, pal.error_bg),
                        ],
                    ),
                    ft.Text(info.path.name, size=14, weight=ft.FontWeight.W_600, color=pal.text, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(info.error, size=12, color=pal.error),
                    ft.OutlinedButton(
                        content="Choose Another File…",
                        icon=ft.Icons.UPLOAD_FILE,
                        disabled=self.single_busy,
                        on_click=_click(browse_single),
                    ),
                ]),
            )
        else:
            source_body = ft.Column(
                spacing=8,
                controls=_controls([
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text("SOURCE · G30", size=11, weight=ft.FontWeight.W_700, color=pal.dim),
                            self._pill(
                                f"{info.fmt.upper()} · FW {info.g30_fw or '?'}",
                                pal.accent,
                                pal.chip_bg,
                            ),
                        ],
                    ),
                    ft.Text(
                        info.path.name,
                        size=14,
                        weight=ft.FontWeight.W_700,
                        color=pal.text,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Text(
                        (
                            f"{info.order_code or '(order code unavailable)'}  ·  {info.register_count:,} regs  ·  {_human_size(info.size_bytes)}"
                            + (
                                f"  ·  Modbus Addr: {info.modbus_address}"
                                if info.modbus_status == "found" and info.modbus_address is not None
                                else ""
                            )
                        ),
                        size=11,
                        font_family="Consolas",
                        color=pal.dim,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Row(
                        spacing=8,
                        controls=_controls([
                            ft.OutlinedButton(
                                content="Change File…",
                                icon=ft.Icons.FOLDER_OPEN,
                                disabled=self.single_busy,
                                on_click=_click(browse_single),
                            ),
                        ]),
                    ),
                ]),
            )

        # Right card: Target G60
        expected_out = (
            f"{predict_output_stem(info, template)}.{info.fmt}"
            if valid_source and info is not None
            else "Select a G30 file to preview output"
        )
        can_convert = valid_source and not urs_blocked and not self.single_busy and bool(self.single_out_dir.strip())

        target_body = ft.Column(
            spacing=8,
            controls=_controls([
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=_controls([
                        ft.Text("TARGET · G60", size=11, weight=ft.FontWeight.W_700, color=pal.dim),
                        self._firmware_dropdown(disabled=self.single_busy),
                    ]),
                ),
                ft.Text(
                    expected_out,
                    size=14,
                    weight=ft.FontWeight.W_700,
                    color=pal.text if valid_source else pal.dim,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Text(
                    f"{template.order_code}  ·  + _OR.html conversion report",
                    size=11,
                    font_family="Consolas",
                    color=pal.dim,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=_controls([
                        ft.Container(
                            expand=True,
                            bgcolor=pal.background,
                            border=ft.Border.all(1, pal.border),
                            border_radius=6,
                            padding=ft.Padding.symmetric(horizontal=10, vertical=7),
                            content=ft.Text(
                                self.single_out_dir,
                                size=11,
                                font_family="Consolas",
                                color=pal.dim,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ),
                        ft.OutlinedButton(
                            content="Folder…",
                            disabled=self.single_busy,
                            on_click=_click(browse_single_out),
                        ),
                        ft.FilledButton(
                            content="Converting…" if self.single_busy else "Run Conversion",
                            icon=ft.Icons.PLAY_ARROW if not self.single_busy else None,
                            disabled=not can_convert,
                            on_click=_click(self._start_single_convert),
                        ),
                    ]),
                ),
            ]),
        )

        # Status notice banner
        banners: list[ft.Control] = []
        if urs_blocked:
            banners.append(
                self._status_banner(
                    ft.Icons.WARNING_AMBER_ROUNDED,
                    f"Firmware {template.version} has no paired .urs template — choose another target firmware or use an XML source.",
                    pal.warn,
                    pal.warn_bg,
                )
            )
        elif valid_source and info is not None:
            if info.csv_status == "exact":
                banners.append(self._status_banner(ft.Icons.CHECK_CIRCLE_OUTLINE, info.csv_note, pal.ok, pal.ok_bg))
            elif info.csv_status == "fallback":
                banners.append(self._status_banner(ft.Icons.WARNING_AMBER_ROUNDED, info.csv_note, pal.warn, pal.warn_bg))
            elif info.csv_status == "xml":
                banners.append(self._status_banner(ft.Icons.INFO_OUTLINE, info.csv_note, pal.accent, pal.chip_bg))
            if info.com_relocation_note:
                banners.append(self._status_banner(ft.Icons.SWAP_HORIZ, info.com_relocation_note, pal.accent, pal.chip_bg))
            if not urs_blocked and info.modbus_status in ("missing", "default_254"):
                mb_is_missing = info.modbus_status == "missing"
                mb_fg = pal.warn if mb_is_missing else pal.accent
                mb_bg = pal.warn_bg if mb_is_missing else pal.chip_bg
                mb_msg = (
                    "Modbus Slave Address was not found in this source file (common on 9E .urs exports). "
                    "Enter the site's Modbus address (1–254) below so it is written directly into the G60 file."
                    if mb_is_missing
                    else "Source file uses factory default Modbus Slave Address 254 (EnerVista often omits live addresses in offline copies). "
                    "Enter a site address (1–254) to override, or leave blank to keep 254."
                )

                def on_single_modbus_change(e: ft.ControlEvent) -> None:
                    raw = (e.control.value or "").strip()
                    self.single_modbus_input = raw
                    try:
                        validate_modbus_slave_address(raw)
                        e.control.error = None
                    except ValueError:
                        e.control.error = "Enter 1–254"
                    e.control.update()

                initial_mb_err: str | None = None
                if self.single_modbus_input:
                    try:
                        validate_modbus_slave_address(self.single_modbus_input)
                    except ValueError:
                        initial_mb_err = "Enter 1–254"

                banners.append(
                    ft.Container(
                        bgcolor=mb_bg,
                        border=ft.Border.all(1, mb_fg),
                        border_radius=8,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=9),
                        content=ft.Row(
                            spacing=12,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=_controls([
                                ft.Icon(
                                    ft.Icons.WARNING_AMBER_ROUNDED if mb_is_missing else ft.Icons.INFO_OUTLINE,
                                    size=18,
                                    color=mb_fg,
                                ),
                                ft.Text(mb_msg, size=12, color=mb_fg, expand=True),
                                ft.TextField(
                                    width=155,
                                    label="Modbus Addr (1–254)",
                                    hint_text="e.g. 4" if mb_is_missing else "254 (default)",
                                    value=self.single_modbus_input,
                                    error=initial_mb_err,
                                    dense=True,
                                    text_size=12,
                                    keyboard_type=ft.KeyboardType.NUMBER,
                                    input_filter=ft.NumbersOnlyInputFilter(),
                                    bgcolor=pal.card,
                                    disabled=self.single_busy,
                                    on_change=on_single_modbus_change,
                                ),
                            ]),
                        ),
                    )
                )

        # Lower Tabbed Inspector
        inspector_card = self._build_single_inspector(template)

        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=24, vertical=20),
            content=ft.Column(
                expand=True,
                spacing=14,
                scroll=ft.ScrollMode.AUTO,
                controls=_controls([
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Column(
                                spacing=2,
                                controls=[
                                    ft.Text("Single File Conversion", size=20, weight=ft.FontWeight.W_700, color=pal.navy),
                                    ft.Text(
                                        "Select a G30 .urs or .xml file, pick your target G60 firmware, and convert with full HTML report + verification.",
                                        size=12,
                                        color=pal.dim,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=_controls([
                            ft.Container(expand=5, content=self._card(source_body, padding=16)),
                            ft.Container(
                                padding=ft.Padding.only(top=52),
                                content=ft.Container(
                                    width=32,
                                    height=32,
                                    border_radius=16,
                                    bgcolor=pal.card,
                                    border=ft.Border.all(1, pal.border),
                                    alignment=ft.Alignment.CENTER,
                                    content=ft.Icon(ft.Icons.ARROW_FORWARD, size=18, color=pal.accent),
                                ),
                            ),
                            ft.Container(expand=6, content=self._card(target_body, padding=16)),
                        ]),
                    ),
                    *banners,
                    inspector_card,
                ]),
            ),
        )

    def _status_banner(self, icon: Any, text: str, fg: str, bg: str) -> ft.Container:
        return ft.Container(
            bgcolor=bg,
            border=ft.Border.all(1, fg),
            border_radius=8,
            padding=ft.Padding.symmetric(horizontal=12, vertical=9),
            content=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(icon, size=17, color=fg),
                    ft.Text(text, size=12, color=fg, expand=True),
                ],
            ),
        )

    def _build_single_inspector(self, template: BaseTemplateInfo) -> ft.Control:
        pal = self._pal

        def tab_btn(key: str, label: str) -> ft.Control:
            active = self.inspector_tab == key
            return ft.Container(
                padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                border=ft.Border(
                    bottom=ft.BorderSide(2, pal.accent if active else "transparent")
                ),
                on_click=lambda _e, k=key: self._set_inspector_tab(k),
                content=ft.Text(
                    label,
                    size=12,
                    weight=ft.FontWeight.W_600 if active else ft.FontWeight.W_500,
                    color=pal.accent if active else pal.dim,
                ),
            )

        body: ft.Control
        if self.inspector_tab == "verify":
            body = self._build_single_verify_tab()
        elif self.inspector_tab == "mapping":
            body = self._build_single_mapping_tab(template)
        else:
            body = ft.Container(
                bgcolor=pal.log_bg,
                border_radius=6,
                padding=12,
                content=ft.Column(
                    scroll=ft.ScrollMode.AUTO,
                    height=240,
                    controls=[
                        ft.Text(
                            self.single_log or "(No conversion log yet — run a conversion to see full output.)",
                            font_family="Consolas",
                            size=11,
                            color=pal.text if self.single_log else pal.dim,
                            selectable=True,
                        )
                    ],
                ),
            )

        return ft.Container(
            bgcolor=pal.card,
            border=ft.Border.all(1, pal.border),
            border_radius=10,
            content=ft.Column(
                spacing=0,
                controls=_controls([
                    ft.Container(
                        bgcolor=pal.sidebar,
                        border=ft.Border(bottom=ft.BorderSide(1, pal.border)),
                        border_radius=ft.BorderRadius.only(top_left=9, top_right=9),
                        padding=ft.Padding.symmetric(horizontal=8),
                        content=ft.Row(
                            spacing=4,
                            controls=_controls([
                                tab_btn("verify", "Verification & Output"),
                                tab_btn("mapping", "Mapping & Details"),
                                tab_btn("log", "Console Log"),
                            ]),
                        ),
                    ),
                    ft.Container(padding=16, content=body),
                ]),
            ),
        )

    def _set_inspector_tab(self, tab: str) -> None:
        self.inspector_tab = tab
        self._render()

    def _build_single_verify_tab(self) -> ft.Control:
        pal = self._pal
        if self.single_busy:
            return ft.Container(
                padding=32,
                alignment=ft.Alignment.CENTER,
                content=ft.Column(
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=12,
                    controls=[
                        ft.ProgressRing(width=36, height=36, color=pal.accent),
                        ft.Text("Converting settings, generating HTML report & verifying registers…", size=13, weight=ft.FontWeight.W_600),
                    ],
                ),
            )

        if self.single_error:
            return ft.Column(
                spacing=12,
                controls=_controls([
                    self._status_banner(ft.Icons.ERROR_OUTLINE, f"Conversion failed: {self.single_error}", pal.error, pal.error_bg),
                    ft.Row(
                        spacing=8,
                        controls=_controls([
                            ft.FilledButton(
                                content="Email Diagnostic ZIP",
                                icon=ft.Icons.EMAIL_OUTLINED,
                                on_click=_click(self._reopen_last_error_dialog),
                            ),
                            ft.OutlinedButton(
                                content="View Console Log",
                                on_click=lambda _e: self._set_inspector_tab("log"),
                            ),
                        ]),
                    ),
                ]),
            )

        if self.single_verification is None:
            return ft.Container(
                padding=24,
                alignment=ft.Alignment.CENTER,
                content=ft.Column(
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=6,
                    controls=[
                        ft.Icon(ft.Icons.VERIFIED_USER_OUTLINED, size=34, color=pal.dim),
                        ft.Text("Ready to convert", size=14, weight=ft.FontWeight.W_600, color=pal.text),
                        ft.Text(
                            "Every conversion writes an _OR.html review report beside the output file and verifies every register on disk.",
                            size=12,
                            color=pal.dim,
                            text_align=ft.TextAlign.CENTER,
                        ),
                    ],
                ),
            )

        ver = self.single_verification
        actions: list[ft.Control] = []
        if self.single_output and self.single_output.is_file():
            actions.append(
                ft.FilledButton(
                    content=f"Open {self.single_output.suffix.upper().lstrip('.')} File",
                    icon=ft.Icons.DESCRIPTION_OUTLINED,
                    on_click=lambda _e: os.startfile(self.single_output) if self.single_output else None,
                )
            )
        if self.single_report and self.single_report.is_file():
            actions.append(
                ft.OutlinedButton(
                    content="Open HTML Report",
                    icon=ft.Icons.ASSESSMENT_OUTLINED,
                    on_click=lambda _e: webbrowser.open(self.single_report.as_uri()) if self.single_report else None,
                )
            )
        actions.append(
            ft.OutlinedButton(
                content="Open Output Folder",
                icon=ft.Icons.FOLDER_OPEN,
                on_click=lambda _e: reveal_in_explorer(self.single_output or Path(self.single_out_dir)),
            )
        )
        if not ver.ok:
            actions.append(
                ft.OutlinedButton(
                    content="Email Diagnostic ZIP",
                    icon=ft.Icons.EMAIL_OUTLINED,
                    on_click=_click(self._reopen_last_error_dialog),
                )
            )

        def kpi(title: str, val: str, sub: str, color: str | None = None) -> ft.Control:
            return ft.Container(
                expand=True,
                bgcolor=pal.background,
                border=ft.Border.all(1, pal.border),
                border_radius=8,
                padding=12,
                content=ft.Column(
                    spacing=2,
                    controls=[
                        ft.Text(title, size=11, color=pal.dim),
                        ft.Text(val, size=18, weight=ft.FontWeight.W_700, font_family="Consolas", color=color or pal.text),
                        ft.Text(sub, size=11, color=pal.dim),
                    ],
                ),
            )

        dropped_str = f"{self.single_stats.dropped_g30:,}" if self.single_stats else "See HTML"
        adj_sub = f"{self.single_stats.auto_adjusted:,} auto-adjusted" if self.single_stats else "G30 → G60"

        controls_list: list[ft.Control] = [
            self._status_banner(
                ft.Icons.VERIFIED if ver.ok else ft.Icons.WARNING_AMBER_ROUNDED,
                (
                    f"Verification PASSED — {ver.registers_checked:,} registers match expected values on disk (0 mismatches)."
                    if ver.ok
                    else f"Verification found {len(ver.mismatches):,} mismatch(es) out of {ver.registers_checked:,} registers — review before relay import."
                ),
                pal.ok if ver.ok else pal.warn,
                pal.ok_bg if ver.ok else pal.warn_bg,
            ),
            ft.Row(
                spacing=10,
                controls=_controls([
                    kpi("Verified on Disk", f"{ver.registers_checked:,}", "0 mismatches" if ver.ok else f"{len(ver.mismatches)} mismatches", pal.ok if ver.ok else pal.warn),
                    kpi("Transferred", f"{ver.transferred_verified:,}", adj_sub),
                    kpi("G60 Defaults", f"{ver.defaults_verified:,}", "G60-only registers"),
                    kpi("G30 Dropped", dropped_str, "Not in G60 template"),
                ]),
            ),
            ft.Row(wrap=True, spacing=8, controls=actions),
        ]

        if not ver.ok:
            controls_list.append(
                ft.Container(
                    bgcolor=pal.log_bg,
                    border_radius=6,
                    padding=10,
                    content=ft.Column(
                        scroll=ft.ScrollMode.AUTO,
                        height=150,
                        controls=[
                            ft.Text(
                                ver.format_mismatch_details(),
                                font_family="Consolas",
                                size=11,
                                color=pal.text,
                                selectable=True,
                            )
                        ],
                    ),
                )
            )

        return ft.Column(spacing=12, controls=controls_list)

    def _build_single_mapping_tab(self, template: BaseTemplateInfo) -> ft.Control:
        pal = self._pal
        info = self.single_info
        out_name = f"{predict_output_stem(info, template)}.{info.fmt}" if info and not info.error else "—"
        rep_name = f"{predict_output_stem(info, template)}_OR.html" if info and not info.error else "—"
        enc = "Latin-1 · Windows CRLF" if (info and info.fmt == "urs") else "UTF-16 LE XML + UTF-8 HTML"
        modbus_summary = "—"
        if info and not info.error:
            manual_mb: int | None = None
            try:
                manual_mb = validate_modbus_slave_address(self.single_modbus_input)
            except ValueError:
                manual_mb = None
            if manual_mb is not None:
                modbus_summary = f"Manual: {manual_mb}"
            elif info.modbus_status == "found" and info.modbus_address is not None:
                modbus_summary = f"From G30: {info.modbus_address}"
            elif info.modbus_status == "default_254":
                modbus_summary = "Default: 254 (from G30)"
            else:
                modbus_summary = "Default: 254 (missing in G30)"
        return ft.Row(
            spacing=14,
            vertical_alignment=ft.CrossAxisAlignment.START,
            controls=_controls([
                ft.Container(
                    expand=True,
                    bgcolor=pal.background,
                    border=ft.Border.all(1, pal.border),
                    border_radius=8,
                    padding=14,
                    content=ft.Column(
                        spacing=6,
                        controls=[
                            ft.Text("Active Conversion Rules", size=13, weight=ft.FontWeight.W_600),
                            ft.Text("• Composite register key matching: (labelID, group, module, item, bit)", size=12, color=pal.dim),
                            ft.Text("• FlexLogic syntax opcode widening (with > 0xFFFF wide-code guard)", size=12, color=pal.dim),
                            ft.Text("• Hardware-address operand suffix matching (e.g. H7a, H8a, VO1–VO96)", size=12, color=pal.dim),
                            ft.Text("• Assign-VO base shift (12800+n → 3276800+n) with site VO labels", size=12, color=pal.dim),
                            ft.Text("• IPv4 packed uint32 (URS) / width-3 dotted-quad (XML) preservation", size=12, color=pal.dim),
                            ft.Text("• User-Display item +0x40000 remapping via IEC61850 CSV join or EnumType 10013", size=12, color=pal.dim),
                        ],
                    ),
                ),
                ft.Container(
                    expand=True,
                    bgcolor=pal.background,
                    border=ft.Border.all(1, pal.border),
                    border_radius=8,
                    padding=14,
                    content=ft.Column(
                        spacing=6,
                        controls=[
                            ft.Text("Planned Output Artifacts", size=13, weight=ft.FontWeight.W_600),
                            ft.Text(f"Output file   : {out_name}", size=12, font_family="Consolas", color=pal.text),
                            ft.Text(f"HTML report   : {rep_name}", size=12, font_family="Consolas", color=pal.text),
                            ft.Text(f"Output folder : {self.single_out_dir}", size=12, font_family="Consolas", color=pal.dim),
                            ft.Text(f"Template base : {template.path.name} (FW {template.version})", size=12, color=pal.dim),
                            ft.Text(f"Modbus Addr   : {modbus_summary}", size=12, font_family="Consolas", color=pal.text),
                            ft.Text(f"Encoding      : {enc}", size=12, color=pal.dim),
                        ],
                    ),
                ),
            ]),
        )

    def _start_single_convert(self, _e: ft.ControlEvent) -> None:
        if self.single_info is None or self.single_info.error or self.single_busy:
            return
        template = self._selected_template()
        info = self.single_info
        out_dir = Path(self.single_out_dir.strip() or str(default_output_dir()))

        try:
            modbus_override = validate_modbus_slave_address(self.single_modbus_input)
        except ValueError as exc:
            self._show_snack(str(exc))
            return

        if info.modbus_status == "missing" and modbus_override is None:
            self._open_modbus_prompt_dialog(info, template, out_dir)
            return

        self._launch_single_conversion(info, template, out_dir, modbus_override)

    def _open_modbus_prompt_dialog(
        self,
        info: SourceFileInfo,
        template: BaseTemplateInfo,
        out_dir: Path,
    ) -> None:
        pal = self._pal
        addr_field = ft.TextField(
            label="Modbus Slave Address (1–254)",
            hint_text="e.g. 4",
            value=self.single_modbus_input,
            dense=True,
            text_size=13,
            keyboard_type=ft.KeyboardType.NUMBER,
            input_filter=ft.NumbersOnlyInputFilter(),
            width=220,
        )

        def on_dialog_change(e: ft.ControlEvent) -> None:
            raw = (e.control.value or "").strip()
            if not raw:
                e.control.error = None
                e.control.update()
                return
            try:
                validate_modbus_slave_address(raw)
                e.control.error = None
            except ValueError:
                e.control.error = "Enter a whole number 1–254"
            e.control.update()

        def apply_and_convert(_e: ft.ControlEvent) -> None:
            raw = (addr_field.value or "").strip()
            if not raw:
                addr_field.error = "Enter 1–254, or choose Keep Default (254)"
                addr_field.update()
                return
            try:
                addr = validate_modbus_slave_address(raw)
            except ValueError:
                addr_field.error = "Enter a whole number 1–254"
                addr_field.update()
                return
            self.single_modbus_input = str(addr)
            self.page.pop_dialog()
            self._launch_single_conversion(info, template, out_dir, addr)

        def keep_default(_e: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            self._launch_single_conversion(info, template, out_dir, None)

        addr_field.on_change = on_dialog_change
        addr_field.on_submit = apply_and_convert

        self.modbus_dialog.title = ft.Row(
            spacing=8,
            controls=[
                ft.Icon(ft.Icons.ROUTER_OUTLINED, color=pal.warn, size=20),
                ft.Text("Enter Modbus Slave Address", size=16, weight=ft.FontWeight.W_700),
            ],
        )
        self.modbus_dialog.content = ft.Container(
            width=440,
            content=ft.Column(
                tight=True,
                spacing=12,
                controls=_controls([
                    ft.Text(
                        f"'{info.path.name}' does not include a Modbus Slave Address (common on 9E G30 .urs exports). "
                        "Enter the site's Modbus Slave Address so it is written directly into the converted G60 file:",
                        size=12,
                        color=pal.text,
                    ),
                    addr_field,
                    ft.Text(
                        "If you leave it at the default (254), the technician will need to set it on site in EnerVista or on the G60 front panel.",
                        size=11,
                        color=pal.dim,
                    ),
                ]),
            ),
        )
        self.modbus_dialog.actions = _controls([
            ft.TextButton(content="Cancel", on_click=lambda _e: self.page.pop_dialog()),
            ft.OutlinedButton(content="Keep Default (254)", on_click=_click(keep_default)),
            ft.FilledButton(content="Apply & Convert", on_click=_click(apply_and_convert)),
        ])
        self.modbus_dialog.actions_alignment = ft.MainAxisAlignment.END
        self.page.show_dialog(self.modbus_dialog)

    def _launch_single_conversion(
        self,
        info: SourceFileInfo,
        template: BaseTemplateInfo,
        out_dir: Path,
        modbus_override: int | None,
    ) -> None:
        self.single_busy = True
        self.single_error = ""
        self.single_log = ""
        self.single_output = None
        self.single_report = None
        self.single_verification = None
        self.single_vr_path = None
        self.single_stats = None
        self.inspector_tab = "verify"
        self._render()

        self.diagnostics.log("INFO", f"Starting single {info.fmt.upper()} conversion: {info.path.name} -> FW{template.version}")
        self.page.run_thread(self._run_single_worker, info, template, out_dir, modbus_override)

    def _run_single_worker(
        self,
        info: SourceFileInfo,
        template: BaseTemplateInfo,
        out_dir: Path,
        modbus_override: int | None = None,
    ) -> None:
        buf = io.StringIO()
        err: Exception | None = None
        tb_text = ""
        out_path: Path | None = None
        rep_path: Path | None = None
        ver: VerificationResult | None = None
        stats: UrsConversionStats | None = None

        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            with redirect_stdout(buf), redirect_stderr(buf):
                if info.fmt == "urs":
                    urs_tpl = resolve_urs_template(template.path, app_base_dir())
                    res = convert_urs(
                        info.path,
                        urs_tpl,
                        template.path,
                        out_dir,
                        write_report=True,
                        modbus_slave_address=modbus_override,
                    )
                    out_path = res.output_path
                    rep_path = res.report_path
                    ver = res.verification
                    stats = res.stats
                else:
                    stem = predict_output_stem(info, template)
                    ver = convert(
                        info.path,
                        template.path,
                        out_dir,
                        modbus_slave_address=modbus_override,
                    )
                    out_path = out_dir / f"{stem}.xml"
                    rep_path = out_dir / f"{stem}_OR.html"
                    if not out_path.is_file():
                        xmls = sorted(out_dir.glob("*.xml"), key=lambda p: p.stat().st_mtime, reverse=True)
                        out_path = xmls[0] if xmls else None
                    if not rep_path.is_file() and out_path is not None:
                        cand = out_path.with_name(f"{out_path.stem}_OR.html")
                        rep_path = cand if cand.is_file() else None
        except Exception as exc:
            err = exc
            tb_text = traceback.format_exc()

        self.page.run_task(
            self._on_single_done, info, template, out_path, rep_path, ver, stats, buf.getvalue(), err, tb_text
        )

    async def _on_single_done(
        self,
        info: SourceFileInfo,
        template: BaseTemplateInfo,
        out_path: Path | None,
        rep_path: Path | None,
        ver: VerificationResult | None,
        stats: UrsConversionStats | None,
        log_text: str,
        err: Exception | None,
        tb_text: str,
    ) -> None:
        self.single_busy = False
        self.single_log = log_text
        self.single_output = out_path
        self.single_report = rep_path
        self.single_verification = ver
        self.single_stats = stats

        if err is not None:
            self.single_error = f"{type(err).__name__}: {err}"
            self.diagnostics.log("ERROR", f"Single conversion failed ({info.path.name}): {self.single_error}")
            self._render()
            self._trigger_error_report(
                title="Conversion Error",
                summary=self.single_error,
                context=f"Single {info.fmt.upper()} conversion of {info.path.name} -> {template.label}",
                traceback_text=tb_text,
                conversion_log=log_text,
                source_file=info.path,
                target_label=template.label,
            )
            return

        if ver is not None and not ver.ok:
            if out_path is not None:
                try:
                    self.single_vr_path = write_verification_report(
                        ver, out_path, source_path=info.path, template_label=template.label
                    )
                except OSError:
                    pass
            self.diagnostics.log("WARN", f"Verification mismatches ({len(ver.mismatches)}) on {info.path.name}")
            self._render()
            self._trigger_error_report(
                title="Verification Mismatch",
                summary=ver.format_short(),
                context=f"Post-write verification on {info.path.name} -> {template.label}",
                conversion_log=log_text,
                verification_details=ver.format_mismatch_details(),
                source_file=info.path,
                target_label=template.label,
            )
            return

        self.diagnostics.log(
            "INFO",
            f"Single conversion succeeded: {out_path.name if out_path else '?'} ({ver.registers_checked if ver else 0} regs verified)",
        )
        self._render()

    # ── VIEW 2: BATCH QUEUE (Strictly Isolated) ──────────────────────────────

    def _build_batch_view(self) -> ft.Control:
        pal = self._pal
        template = self._selected_template()

        async def add_batch_files(_e: ft.ControlEvent) -> None:
            files = await self.file_picker.pick_files(
                dialog_title="Add G30 files to Batch Queue (.urs and/or .xml)",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["urs", "xml"],
                allow_multiple=True,
            )
            if not files:
                return
            existing = {item.info.path.resolve() for item in self.batch_items}
            added = 0
            for f in files:
                if not f.path:
                    continue
                p = Path(f.path).resolve()
                if p in existing:
                    continue
                info = inspect_g30_file(p, target_fw=template.version)
                item = BatchItem(
                    info=info,
                    status="error" if info.error else "queued",
                    status_detail=info.error or ("Ready" if info.csv_status != "fallback" else "CSV 740 fallback"),
                )
                self.batch_items.append(item)
                existing.add(p)
                added += 1
            if added:
                self.diagnostics.log("INFO", f"Added {added} file(s) to Batch Queue")
            self._render()

        async def browse_batch_out(_e: ft.ControlEvent) -> None:
            directory = await self.file_picker.get_directory_path(
                dialog_title="Select batch output folder",
                initial_directory=self.batch_out_dir or None,
            )
            if directory:
                self.batch_out_dir = directory
                self._render()

        valid_queued = [
            it for it in self.batch_items
            if not it.info.error and not (it.info.fmt == "urs" and not template.has_urs_pair)
        ]

        rows_ui: list[ft.Control] = []
        if not self.batch_items:
            rows_ui.append(
                ft.Container(
                    padding=36,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=8,
                        controls=_controls([
                            ft.Icon(ft.Icons.LAYERS_OUTLINED, size=36, color=pal.dim),
                            ft.Text("No files in queue", size=14, weight=ft.FontWeight.W_600),
                            ft.Text(
                                "Click 'Add Files…' to queue multiple G30 .urs or .xml files. Each file converts independently with its own _OR.html report.",
                                size=12,
                                color=pal.dim,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ]),
                    ),
                )
            )
        else:
            # Table header
            rows_ui.append(
                ft.Container(
                    bgcolor=pal.sidebar,
                    padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                    border=ft.Border(bottom=ft.BorderSide(1, pal.border)),
                    content=ft.Row(
                        controls=[
                            ft.Text("G30 Source File", size=11, weight=ft.FontWeight.W_700, color=pal.dim, expand=4),
                            ft.Text("Format / FW", size=11, weight=ft.FontWeight.W_700, color=pal.dim, width=105),
                            ft.Text("Order Code", size=11, weight=ft.FontWeight.W_700, color=pal.dim, expand=3),
                            ft.Text("Modbus", size=11, weight=ft.FontWeight.W_700, color=pal.dim, width=92),
                            ft.Text("Status", size=11, weight=ft.FontWeight.W_700, color=pal.dim, width=180),
                            ft.Text("Actions", size=11, weight=ft.FontWeight.W_700, color=pal.dim, width=84),
                        ]
                    ),
                )
            )
            for idx, item in enumerate(self.batch_items):
                if item.status == "ok":
                    st_ctrl: ft.Control = self._pill(f"✓ {item.status_detail}", pal.ok, pal.ok_bg)
                elif item.status == "running":
                    st_ctrl = self._pill("Converting…", pal.accent, pal.chip_bg)
                elif item.status == "mismatch":
                    st_ctrl = self._pill(f"⚠ {item.status_detail}", pal.warn, pal.warn_bg)
                elif item.status == "error":
                    st_ctrl = self._pill(f"✗ {item.status_detail[:28]}", pal.error, pal.error_bg)
                else:
                    st_ctrl = ft.Text(item.status_detail or "Queued", size=11, color=pal.dim)

                row_actions: list[ft.Control] = []
                if item.report_path and item.report_path.is_file():
                    rp = item.report_path
                    row_actions.append(
                        ft.IconButton(
                            icon=ft.Icons.ASSESSMENT_OUTLINED,
                            icon_size=17,
                            tooltip=f"Open {rp.name}",
                            on_click=lambda _e, p=rp: webbrowser.open(p.as_uri()),
                        )
                    )
                if not self.batch_busy:
                    row_actions.append(
                        ft.IconButton(
                            icon=ft.Icons.CLOSE,
                            icon_size=16,
                            tooltip="Remove from queue",
                            on_click=lambda _e, i=idx: self._remove_batch_item(i),
                        )
                    )

                if item.info.modbus_status == "found" and item.info.modbus_address is not None:
                    mb_ctrl: ft.Control = ft.Text(
                        str(item.info.modbus_address),
                        size=11,
                        font_family="Consolas",
                        color=pal.text,
                    )
                elif item.info.error:
                    mb_ctrl = ft.Text("—", size=11, color=pal.dim)
                else:
                    def make_batch_mb_handler(it: BatchItem):
                        def on_change(e: ft.ControlEvent) -> None:
                            raw = (e.control.value or "").strip()
                            it.modbus_input = raw
                            try:
                                validate_modbus_slave_address(raw)
                                e.control.error = None
                            except ValueError:
                                e.control.error = "1–254"
                            e.control.update()
                        return on_change

                    b_err: str | None = None
                    if item.modbus_input:
                        try:
                            validate_modbus_slave_address(item.modbus_input)
                        except ValueError:
                            b_err = "1–254"
                    mb_ctrl = ft.TextField(
                        width=78,
                        hint_text="Addr?" if item.info.modbus_status == "missing" else "254",
                        value=item.modbus_input,
                        error=b_err,
                        dense=True,
                        text_size=11,
                        keyboard_type=ft.KeyboardType.NUMBER,
                        input_filter=ft.NumbersOnlyInputFilter(),
                        disabled=self.batch_busy,
                        on_change=make_batch_mb_handler(item),
                    )

                rows_ui.append(
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                        border=ft.Border(bottom=ft.BorderSide(1, pal.border)),
                        content=ft.Row(
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=_controls([
                                ft.Text(item.info.path.name, size=12, weight=ft.FontWeight.W_600, expand=4, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Text(
                                    f"{item.info.fmt.upper() or '?'} · {item.info.g30_fw or '?'}",
                                    size=11,
                                    font_family="Consolas",
                                    color=pal.dim,
                                    width=105,
                                ),
                                ft.Text(
                                    item.info.order_code or "—",
                                    size=11,
                                    font_family="Consolas",
                                    color=pal.dim,
                                    expand=3,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.Container(width=92, content=mb_ctrl),
                                ft.Container(width=180, content=st_ctrl),
                                ft.Row(width=84, spacing=0, controls=row_actions),
                            ]),
                        ),
                    )
                )

        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=24, vertical=20),
            content=ft.Column(
                expand=True,
                spacing=14,
                controls=_controls([
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                        controls=_controls([
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text("Batch Conversion Queue", size=20, weight=ft.FontWeight.W_700, color=pal.navy),
                                    ft.Text(
                                        "Drop multiple G30 files and convert all to a single target G60 firmware.",
                                        size=12,
                                        color=pal.dim,
                                    ),
                                ],
                            ),
                            ft.Row(
                                spacing=8,
                                controls=_controls([
                                    self._firmware_dropdown(disabled=self.batch_busy),
                                    ft.OutlinedButton(
                                        content="Add Files…",
                                        icon=ft.Icons.ADD,
                                        disabled=self.batch_busy,
                                        on_click=_click(add_batch_files),
                                    ),
                                    ft.OutlinedButton(
                                        content="Clear",
                                        disabled=self.batch_busy or not self.batch_items,
                                        on_click=lambda _e: self._clear_batch(),
                                    ),
                                    ft.FilledButton(
                                        content=(
                                            self.batch_progress_text
                                            if self.batch_busy
                                            else f"Convert All ({len(valid_queued)})"
                                        ),
                                        icon=ft.Icons.PLAY_ARROW if not self.batch_busy else None,
                                        disabled=self.batch_busy or not valid_queued,
                                        on_click=_click(self._start_batch_convert),
                                    ),
                                ]),
                            ),
                        ]),
                    ),
                    # Dedicated Destination Folder Picker
                    self._card(
                        ft.Row(
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=_controls([
                                ft.Text("Output Folder:", size=12, weight=ft.FontWeight.W_600, color=pal.dim),
                                ft.Container(
                                    expand=True,
                                    bgcolor=pal.background,
                                    border=ft.Border.all(1, pal.border),
                                    border_radius=6,
                                    padding=ft.Padding.symmetric(horizontal=10, vertical=7),
                                    content=ft.Text(
                                        self.batch_out_dir,
                                        size=12,
                                        font_family="Consolas",
                                        color=pal.text,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                ),
                                ft.OutlinedButton(
                                    content="Browse…",
                                    disabled=self.batch_busy,
                                    on_click=_click(browse_batch_out),
                                ),
                                ft.OutlinedButton(
                                    content="Open Folder",
                                    icon=ft.Icons.FOLDER_OPEN,
                                    on_click=lambda _e: reveal_in_explorer(Path(self.batch_out_dir)),
                                ),
                            ]),
                        ),
                        padding=12,
                    ),
                    # Queue Table
                    ft.Container(
                        expand=True,
                        bgcolor=pal.card,
                        border=ft.Border.all(1, pal.border),
                        border_radius=10,
                        content=ft.Column(
                            expand=True,
                            spacing=0,
                            scroll=ft.ScrollMode.AUTO,
                            controls=rows_ui,
                        ),
                    ),
                ]),
            ),
        )

    def _remove_batch_item(self, idx: int) -> None:
        if 0 <= idx < len(self.batch_items) and not self.batch_busy:
            self.batch_items.pop(idx)
            self._render()

    def _clear_batch(self) -> None:
        if not self.batch_busy:
            self.batch_items.clear()
            self._render()

    def _start_batch_convert(self, _e: ft.ControlEvent) -> None:
        if self.batch_busy or not self.batch_items:
            return
        for it in self.batch_items:
            if it.info.error:
                continue
            try:
                validate_modbus_slave_address(it.modbus_input)
            except ValueError:
                self._show_snack(f"Invalid Modbus address for {it.info.path.name} (must be 1–254).")
                return
        template = self._selected_template()
        out_dir = Path(self.batch_out_dir.strip() or str(default_output_dir()))

        self.batch_busy = True
        self.batch_progress_text = f"0 / {len(self.batch_items)}"
        for it in self.batch_items:
            if not it.info.error:
                it.status = "queued"
                it.status_detail = "Waiting…"
                it.output_path = None
                it.report_path = None
                it.verification = None
                it.log_text = ""
                it.traceback_text = ""
        self._render()

        self.diagnostics.log(
            "INFO",
            f"Starting isolated batch conversion of {len(self.batch_items)} file(s) -> FW{template.version} into {out_dir}",
        )
        self.page.run_thread(self._run_batch_worker, list(self.batch_items), template, out_dir)

    def _reserve_unique_stem(self, base_stem: str, ext: str, out_dir: Path, reserved: set[str]) -> str:
        """Guarantee every batch conversion gets a distinct non-colliding output + report stem."""
        cand = base_stem
        n = 2
        while (
            cand.lower() in reserved
            or (out_dir / f"{cand}.{ext}").exists()
            or (out_dir / f"{cand}_OR.html").exists()
        ):
            cand = f"{base_stem} ({n})"
            n += 1
        reserved.add(cand.lower())
        return cand

    def _run_batch_worker(self, items: list[BatchItem], template: BaseTemplateInfo, out_dir: Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        reserved_stems: set[str] = set()
        urs_tpl: Path | None = None
        if template.has_urs_pair:
            urs_tpl = resolve_urs_template(template.path, app_base_dir())

        failed_items: list[BatchItem] = []

        for idx, item in enumerate(items, start=1):
            if item.info.error:
                failed_items.append(item)
                continue
            if item.info.fmt == "urs" and urs_tpl is None:
                item.status = "error"
                item.status_detail = f"No .urs base for FW {template.version}"
                failed_items.append(item)
                continue

            item.status = "running"
            item.status_detail = "Converting…"
            self.batch_progress_text = f"Converting {idx} / {len(items)}…"
            self.page.run_task(self._refresh_ui_async)

            buf = io.StringIO()
            base_stem = predict_output_stem(item.info, template)
            unique_stem = self._reserve_unique_stem(base_stem, item.info.fmt, out_dir, reserved_stems)

            try:
                item_modbus = validate_modbus_slave_address(item.modbus_input)
                with redirect_stdout(buf), redirect_stderr(buf):
                    if item.info.fmt == "urs" and urs_tpl is not None:
                        res = convert_urs(
                            item.info.path,
                            urs_tpl,
                            template.path,
                            out_dir,
                            write_report=True,
                            output_stem_override=unique_stem,
                            modbus_slave_address=item_modbus,
                        )
                        item.output_path = res.output_path
                        item.report_path = res.report_path
                        item.verification = res.verification
                    else:
                        ver = convert(
                            item.info.path,
                            template.path,
                            out_dir,
                            output_stem_override=unique_stem,
                            modbus_slave_address=item_modbus,
                        )
                        item.output_path = out_dir / f"{unique_stem}.xml"
                        item.report_path = out_dir / f"{unique_stem}_OR.html"
                        item.verification = ver

                item.log_text = buf.getvalue()
                if item.verification and item.verification.ok:
                    item.status = "ok"
                    item.status_detail = f"Verified ({item.verification.registers_checked:,})"
                else:
                    item.status = "mismatch"
                    mm_n = len(item.verification.mismatches) if item.verification else 0
                    item.status_detail = f"{mm_n} mismatch(es)"
                    if item.verification and item.output_path:
                        try:
                            write_verification_report(
                                item.verification,
                                item.output_path,
                                source_path=item.info.path,
                                template_label=template.label,
                            )
                        except OSError:
                            pass
                    failed_items.append(item)
            except Exception as exc:
                item.log_text = buf.getvalue()
                item.traceback_text = traceback.format_exc()
                item.status = "error"
                item.status_detail = f"{type(exc).__name__}: {exc}"
                failed_items.append(item)

        self.page.run_task(self._on_batch_done, len(items), failed_items, template)

    async def _refresh_ui_async(self) -> None:
        self._render()

    async def _on_batch_done(self, total: int, failed_items: list[BatchItem], template: BaseTemplateInfo) -> None:
        self.batch_busy = False
        self.batch_progress_text = ""
        ok_count = total - len(failed_items)
        self.diagnostics.log("INFO", f"Batch finished: {ok_count}/{total} succeeded, {len(failed_items)} issue(s)")
        self._render()

        if failed_items:
            combined_logs = "\n\n".join(
                f"=== {it.info.path.name} ({it.status}: {it.status_detail}) ===\n{it.log_text}\n{it.traceback_text}"
                for it in failed_items
            )
            combined_ver = "\n\n".join(
                f"=== {it.info.path.name} ===\n{it.verification.format_mismatch_details()}"
                for it in failed_items
                if it.verification and not it.verification.ok
            )
            self._trigger_error_report(
                title=f"Batch Conversion Issues ({len(failed_items)} of {total})",
                summary=f"{len(failed_items)} file(s) had errors or verification mismatches in Batch Queue.",
                context=f"Batch conversion to {template.label}",
                conversion_log=combined_logs,
                verification_details=combined_ver,
                source_file=failed_items[0].info.path if len(failed_items) == 1 else None,
                target_label=template.label,
            )
        else:
            self._show_snackbar(f"Batch complete: all {total} files converted & verified with HTML reports.")

    # ── VIEW 3: BASE TEMPLATES ───────────────────────────────────────────────

    def _build_templates_view(self) -> ft.Control:
        pal = self._pal
        fw_root = firmware_dir()
        cards: list[ft.Control] = []
        for idx, t in enumerate(self.templates):
            g60_csv, _exp, exact = resolve_analogoperand_csv_detailed(fw_root / "g60", preferred_fw=t.version)
            is_default = t.path.name == "G60 Base.xml"
            is_latest = idx == len(self.templates) - 1
            badge = (
                self._pill("Default", pal.accent, pal.chip_bg)
                if is_default
                else self._pill("Latest", pal.ok, pal.ok_bg)
                if is_latest
                else self._pill("Supported", pal.dim, pal.sidebar)
            )
            cards.append(
                self._card(
                    ft.Column(
                        spacing=8,
                        controls=_controls([
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(f"G60 Firmware {t.version}", size=15, weight=ft.FontWeight.W_700),
                                    badge,
                                ],
                            ),
                            ft.Text(t.order_code or "(unknown)", size=11, font_family="Consolas", color=pal.dim),
                            ft.Row(
                                spacing=8,
                                wrap=True,
                                controls=[
                                    self._pill(
                                        f"✓ XML: {t.path.name}",
                                        pal.ok,
                                        pal.ok_bg,
                                    ),
                                    self._pill(
                                        f"✓ URS: {t.urs_path.name}" if t.urs_path else "No paired .urs",
                                        pal.ok if t.has_urs_pair else pal.warn,
                                        pal.ok_bg if t.has_urs_pair else pal.warn_bg,
                                    ),
                                    self._pill(
                                        f"✓ CSV: {g60_csv.name}" if (g60_csv and exact) else "CSV fallback",
                                        pal.ok if (g60_csv and exact) else pal.warn,
                                        pal.ok_bg if (g60_csv and exact) else pal.warn_bg,
                                    ),
                                ],
                            ),
                        ]),
                    ),
                    padding=16,
                )
            )

        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=24, vertical=20),
            content=ft.Column(
                expand=True,
                spacing=14,
                scroll=ft.ScrollMode.AUTO,
                controls=_controls([
                    ft.Column(
                        spacing=2,
                        controls=[
                            ft.Text("Bundled G60 Base Templates", size=20, weight=ft.FontWeight.W_700, color=pal.navy),
                            ft.Text(
                                "Blank G60 firmware templates and paired AnalogoperandTo61850 CSV maps packed inside this converter.",
                                size=12,
                                color=pal.dim,
                            ),
                        ],
                    ),
                    ft.Column(spacing=10, controls=cards),
                ]),
            ),
        )

    # ── TABBED ABOUT DIALOG (About | What's New | Firmware Changes) ──────────

    def _open_about_dialog(self, _e: ft.ControlEvent | None = None) -> None:
        self._refresh_about_dialog()
        self.page.show_dialog(self.about_dialog)

    def _close_about_dialog(self, _e: ft.ControlEvent | None = None) -> None:
        self.page.pop_dialog()

    def _set_about_tab(self, tab: str) -> None:
        self.about_tab = tab
        self._refresh_about_dialog()
        self.page.update()

    def _set_fw_notes_side(self, side: str) -> None:
        self.fw_notes_side = side
        self._refresh_about_dialog()
        self.page.update()

    def _refresh_about_dialog(self) -> None:
        pal = self._pal

        def tab_chip(key: str, label: str) -> ft.Control:
            active = self.about_tab == key
            return ft.Container(
                bgcolor=pal.accent if active else pal.sidebar,
                border=ft.Border.all(1, pal.accent if active else pal.border),
                border_radius=6,
                padding=ft.Padding.symmetric(horizontal=14, vertical=7),
                on_click=lambda _e, k=key: self._set_about_tab(k),
                content=ft.Text(
                    label,
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=pal.on_accent if active else pal.text,
                ),
            )

        if self.about_tab == "about":
            body: ft.Control = ft.Column(
                spacing=12,
                scroll=ft.ScrollMode.AUTO,
                controls=_controls([
                    self._card(
                        ft.Column(
                            spacing=6,
                            controls=[
                                ft.Text(
                                    f"G30 → G60 Relay Settings Converter ({self.version_info.display})",
                                    size=15,
                                    weight=ft.FontWeight.W_700,
                                ),
                                ft.Text(
                                    "Converts GE Multilin UR Series G30 relay settings (.urs and .xml) onto G60 firmware templates (8.4x–8.8x) with full HTML conversion reports and post-write register verification.",
                                    size=12,
                                    color=pal.dim,
                                ),
                            ],
                        ),
                        padding=14,
                    ),
                    self._card(
                        ft.Column(
                            spacing=6,
                            controls=[
                                ft.Text("Maintainer & Support", size=13, weight=ft.FontWeight.W_600),
                                ft.Text("Built by Jacob Hallmark, Product Support", size=12, color=pal.text),
                                ft.Text(f"Support Email: {SUPPORT_EMAIL}", size=12, color=pal.accent, selectable=True),
                                ft.Text(
                                    "GitHub: github.com/Jakehallmark/GE-Multilin-UR-G30-G60-Conversion",
                                    size=12,
                                    color=pal.accent,
                                    selectable=True,
                                ),
                            ],
                        ),
                        padding=14,
                    ),
                ]),
            )
        elif self.about_tab == "changelog":
            entries: list[ft.Control] = []
            for entry in CONVERTER_CHANGELOG:
                hdr_controls: list[ft.Control] = [
                    ft.Text(f"v{entry.version}", size=14, weight=ft.FontWeight.W_700, color=pal.navy),
                    ft.Text(entry.date, size=11, color=pal.dim),
                ]
                if entry.tag:
                    hdr_controls.append(
                        self._pill(
                            entry.tag,
                            pal.ok if entry.tag == "Latest" else pal.accent,
                            pal.ok_bg if entry.tag == "Latest" else pal.chip_bg,
                        )
                    )
                entries.append(
                    self._card(
                        ft.Column(
                            spacing=6,
                            controls=_controls([
                                ft.Row(spacing=8, controls=hdr_controls),
                                *[
                                    ft.Text(f"• {bullet}", size=12, color=pal.text)
                                    for bullet in entry.highlights
                                ],
                            ]),
                        ),
                        padding=12,
                    )
                )
            body = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, controls=entries)
        else:
            # Firmware Changes tab with G60 / G30 sub-toggle
            def sub_btn(side: str, label: str) -> ft.Control:
                active = self.fw_notes_side == side
                return ft.Container(
                    bgcolor=pal.selected_bg if active else pal.background,
                    border=ft.Border.all(1, pal.accent if active else pal.border),
                    border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                    on_click=lambda _e, s=side: self._set_fw_notes_side(s),
                    content=ft.Text(
                        label,
                        size=12,
                        weight=ft.FontWeight.W_600 if active else ft.FontWeight.W_500,
                        color=pal.accent if active else pal.dim,
                    ),
                )

            notes = G60_FIRMWARE_NOTES if self.fw_notes_side == "g60" else G30_FIRMWARE_NOTES
            note_cards: list[ft.Control] = []
            for n in notes:
                badge_fg = pal.ok if n.badge in ("Latest", "URS Recommended") else pal.warn if n.badge == "Legacy" else pal.accent
                badge_bg = pal.ok_bg if n.badge in ("Latest", "URS Recommended") else pal.warn_bg if n.badge == "Legacy" else pal.chip_bg
                note_cards.append(
                    self._card(
                        ft.Column(
                            spacing=5,
                            controls=_controls([
                                ft.Row(
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.Row(
                                            spacing=8,
                                            controls=[
                                                ft.Text(n.line, size=14, weight=ft.FontWeight.W_700),
                                                ft.Text(n.code, size=11, font_family="Consolas", color=pal.dim),
                                            ],
                                        ),
                                        self._pill(n.badge, badge_fg, badge_bg),
                                    ],
                                ),
                                ft.Text(n.summary, size=12, weight=ft.FontWeight.W_500, color=pal.text),
                                *[
                                    ft.Text(f"• {d}", size=12, color=pal.dim)
                                    for d in n.details
                                ],
                            ]),
                        ),
                        padding=12,
                    )
                )

            body = ft.Column(
                spacing=10,
                expand=True,
                controls=_controls([
                    ft.Row(
                        spacing=8,
                        controls=_controls([
                            sub_btn("g60", "G60 Target Firmware (8.4x – 8.8x)"),
                            sub_btn("g30", "G30 Source Firmware (5.7x – 8.4x)"),
                        ]),
                    ),
                    ft.Column(expand=True, spacing=8, scroll=ft.ScrollMode.AUTO, controls=note_cards),
                ]),
            )

        self.about_dialog.title = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Text("About G30 → G60 Converter", size=17, weight=ft.FontWeight.W_700),
                ft.Text(f"v{self.version_info.version}", size=12, color=pal.dim),
            ],
        )
        self.about_dialog.content = ft.Container(
            width=680,
            height=460,
            content=ft.Column(
                spacing=12,
                controls=_controls([
                    ft.Row(
                        spacing=8,
                        controls=_controls([
                            tab_chip("about", "About"),
                            tab_chip("changelog", "What's New (Converter)"),
                            tab_chip("firmware", "G30 & G60 Firmware Changes"),
                        ]),
                    ),
                    ft.Divider(height=1, color=pal.border),
                    ft.Container(expand=True, content=body),
                ]),
            ),
        )
        self.about_dialog.actions = _controls([
            ft.TextButton(content="Close", on_click=_click(self._close_about_dialog)),
        ])
        self.about_dialog.actions_alignment = ft.MainAxisAlignment.END

    # ── DIAGNOSTIC ERROR ZIP & EMAIL POPUP ───────────────────────────────────

    def _trigger_error_report(
        self,
        *,
        title: str,
        summary: str,
        context: str = "",
        traceback_text: str = "",
        conversion_log: str = "",
        verification_details: str = "",
        source_file: Path | None = None,
        target_label: str = "",
    ) -> None:
        self._include_source_in_zip = False
        self._pending_bundle_kwargs = {
            "title": title,
            "summary": summary,
            "context": context,
            "traceback_text": traceback_text,
            "conversion_log": conversion_log,
            "verification_details": verification_details,
            "source_file": source_file,
            "target_label": target_label,
        }
        self._pending_bundle = self.diagnostics.create_error_zip(
            **self._pending_bundle_kwargs,
            include_source_file=False,
        )
        self._open_error_dialog()

    def _manual_export_diagnostics(self, _e: ft.ControlEvent | None = None) -> None:
        self._trigger_error_report(
            title="Manual Diagnostic Report",
            summary="User-requested diagnostic log bundle",
            context=f"Active view: {self.nav_mode}",
            conversion_log=self.single_log,
            verification_details=(
                self.single_verification.format_mismatch_details()
                if self.single_verification and not self.single_verification.ok
                else ""
            ),
            source_file=self.single_info.path if self.single_info else None,
            target_label=self._selected_template().label if self.templates else "",
        )

    def _reopen_last_error_dialog(self, _e: ft.ControlEvent | None = None) -> None:
        if self._pending_bundle is None:
            self._manual_export_diagnostics()
            return
        self._open_error_dialog()

    async def _open_error_dialog_async(self) -> None:
        self._open_error_dialog()

    def _open_error_dialog(self) -> None:
        bundle = self._pending_bundle
        if bundle is None:
            return
        pal = self._pal
        has_source = bool(self._pending_bundle_kwargs.get("source_file"))

        def on_toggle_source(e: ft.ControlEvent) -> None:
            self._include_source_in_zip = bool(e.control.value)
            if self._pending_bundle_kwargs:
                self._pending_bundle = self.diagnostics.create_error_zip(
                    **self._pending_bundle_kwargs,
                    include_source_file=self._include_source_in_zip,
                )
                self._open_error_dialog()

        def on_email(_e: ft.ControlEvent) -> None:
            if self._pending_bundle is not None:
                open_email_with_bundle(
                    self._pending_bundle,
                    app_version=self.version_info.display,
                    recipient=SUPPORT_EMAIL,
                )
            self.page.pop_dialog()

        def on_open_zip(_e: ft.ControlEvent) -> None:
            if self._pending_bundle is not None:
                reveal_in_explorer(self._pending_bundle.zip_path)

        content_controls: list[ft.Control] = [
            ft.Text(bundle.summary, size=13, weight=ft.FontWeight.W_600, color=pal.text),
            ft.Text(
                "Error logs, conversion output, and environment details have been packaged into a diagnostic ZIP file:",
                size=12,
                color=pal.dim,
            ),
            ft.Container(
                bgcolor=pal.log_bg,
                border=ft.Border.all(1, pal.border),
                border_radius=6,
                padding=10,
                content=ft.Text(
                    str(bundle.zip_path),
                    size=11,
                    font_family="Consolas",
                    color=pal.text,
                    selectable=True,
                ),
            ),
            ft.Text(
                f"Click 'Email Error Report' to open a pre-filled email to {SUPPORT_EMAIL} and highlight the ZIP file in Explorer so you can attach it.",
                size=12,
                color=pal.dim,
            ),
        ]
        if has_source:
            content_controls.append(
                ft.Checkbox(
                    label="Include source G30 relay file in ZIP (optional)",
                    value=self._include_source_in_zip,
                    on_change=_click(on_toggle_source),
                )
            )

        self.error_dialog.title = ft.Row(
            spacing=8,
            controls=[
                ft.Icon(ft.Icons.REPORT_PROBLEM_OUTLINED, color=pal.warn),
                ft.Text(bundle.title, size=16, weight=ft.FontWeight.W_700),
            ],
        )
        self.error_dialog.content = ft.Container(
            width=540,
            content=ft.Column(tight=True, spacing=10, controls=content_controls),
        )
        self.error_dialog.actions = _controls([
            ft.TextButton(content="Dismiss", on_click=lambda _e: self.page.pop_dialog()),
            ft.OutlinedButton(content="Open ZIP Folder", icon=ft.Icons.FOLDER_OPEN, on_click=_click(on_open_zip)),
            ft.FilledButton(content="Email Error Report", icon=ft.Icons.EMAIL_OUTLINED, on_click=_click(on_email)),
        ])
        self.error_dialog.actions_alignment = ft.MainAxisAlignment.END
        self.page.show_dialog(self.error_dialog)


async def main(page: ft.Page) -> None:
    ConverterStudio(page)


def main_entry() -> None:
    ft.run(main)  # type: ignore[reportUnknownMemberType]


if __name__ == "__main__":
    main_entry()
