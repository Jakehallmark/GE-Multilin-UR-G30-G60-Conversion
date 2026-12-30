"""
Structured changelog and G30 / G60 firmware reference notes displayed in the
tabbed About window.

Firmware dates, ECOs, and platform highlights are cross-checked against GE
Vernova's official G30/G60 Instruction Manuals (G30-1601-0166-88x-1,
G60-1601-0110-88x-1), GE GER release notes (GER-4940, GER-4955, GER-5026),
and direct register diffs of the bundled G60 base templates.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChangelogEntry:
    version: str
    date: str
    tag: str
    highlights: tuple[str, ...]


@dataclass(frozen=True)
class FirmwareNote:
    line: str
    code: str
    badge: str
    summary: str
    details: tuple[str, ...]


CONVERTER_CHANGELOG: tuple[ChangelogEntry, ...] = (
    ChangelogEntry(
        version="1.2.0",
        date="2026-12",
        tag="Latest",
        highlights=(
            "Automatic 9E CPU (G30-E...) rear RS485 COM1 → COM2 serial port relocation (Baud Rate, Parity, Min Response Time) across both URS and XML pipelines, plus DNP Channel 1/2 COM1 - RS485 → COM2 - RS485 remapping and COM2 RS485/Enabled safeguards.",
            "Added manual Modbus Slave Address (1–254) entry step in the GUI (inline banner + pre-convert prompt dialog when missing in source, plus per-file Modbus column in Batch Queue) and --modbus-address CLI flag for both XML and URS converters.",
            "Relocated COM1 registers and manual Modbus overrides are logged under Automatic Adjustments in _OR.html (with relocated COM1 rows excluded from Dropped Settings).",
        ),
    ),
    ChangelogEntry(
        version="1.1.0",
        date="2026-12",
        tag="Stable",
        highlights=(
            "Redesigned desktop UI with Split-Rail Studio layout and instant .urs / .xml auto-detection.",
            "Added G60 Firmware 8.8x (v880) paired base templates and AnalogoperandTo61850_880.csv.",
            "Added isolated Batch Queue to convert multiple G30 files to one target G60 firmware with a dedicated output folder picker.",
            "Added full searchable HTML conversion report (_OR.html) beside every converted file — for both URS and XML workflows.",
            "Added automatic error capture, diagnostic ZIP packager, and one-click email report prompt.",
            "Expanded About dialog with Converter Changelog and verified G30 / G60 Firmware Changes tabs.",
        ),
    ),
    ChangelogEntry(
        version="1.0.9",
        date="2026-08",
        tag="",
        highlights=(
            "Fixed UTF-8 BOM handling when reading and writing aio/version.json.",
            "Added release notes automation with CI SHA256 hashes and stress test summaries.",
            "Repository cleanup and CSV pairing verification updates.",
        ),
    ),
    ChangelogEntry(
        version="1.0.8",
        date="2026-08",
        tag="",
        highlights=(
            "Parsed bare integer Flex and Enum URS values directly as firmware codes.",
            "Remapped Assign-VO FlexLogic writes by numeric range (legacy 12800+n and wide 3276800+n) and applied site VO names.",
        ),
    ),
    ChangelogEntry(
        version="1.0.7",
        date="2026-07",
        tag="",
        highlights=(
            "Expanded post-write verification checks and verification mismatch report (_VR.txt) export.",
            "Refined IPv4 packed-uint32 vs dotted-quad handling across URS and XML pipelines.",
        ),
    ),
    ChangelogEntry(
        version="1.0.6",
        date="2026-07",
        tag="",
        highlights=(
            "Completed 500-run alternating URS + XML stress test (500/500 passed) on production G30 site files.",
            "Bundled AnalogoperandTo61850 CSV maps for companionless URS user-display signal remapping.",
        ),
    ),
    ChangelogEntry(
        version="1.0.5",
        date="2026-07",
        tag="",
        highlights=(
            "Added system/manual light & dark mode, About dialog, and unified semver release tooling.",
            "Fixed FlexLogic dual-format syntax opcode widening (guarding > 0xFFFF wide codes against double-shifting).",
        ),
    ),
    ChangelogEntry(
        version="1.0.0",
        date="2026-06",
        tag="",
        highlights=(
            "Initial standalone Windows GUI and XML/URS G30 → G60 conversion engines for G60 FW 8.4x–8.7x.",
        ),
    ),
)


G30_FIRMWARE_NOTES: tuple[FirmwareNote, ...] = (
    FirmwareNote(
        line="G30 Firmware 5.7x",
        code="v570 · May–Sep 2009",
        badge="Legacy",
        summary="Early UR 5.x generation (ECO 09-0938 / 09-1165; ~7,230 registers) with 16-bit packed FlexLogic codes.",
        details=(
            "Published manual P/N 1601-0166-U1/U2 (May/Sep 2009). Early UR platform prior to modern IEC 61850 configurable GOOSE and Graphical Front Panel.",
            "Converter impact: FlexLogic syntax tokens use legacy 16-bit packed opcodes ((opcode << 8) | count), automatically widened to G60's 24-bit form.",
            "Modern URPC 7.30+ does not ship AnalogoperandTo61850_570.csv; URS conversions fall back to CSV 740 + URS annotations — spot-check User Display Pages in EnerVista.",
        ),
    ),
    FirmwareNote(
        line="G30 Firmware 5.9x",
        code="v590 · Jan 2011",
        badge="Legacy",
        summary="Late 5.x maintenance release (ECO 11-2227; ~7,250–7,480 registers) with Test Mode & latching output fixes.",
        details=(
            "Published manual P/N 1601-0166-W1 (Jan 2011): fixed latching-type contact output exit from Test Mode and fault reporting / transducer accuracy.",
            "Converter impact: Uses legacy packed FlexLogic codes and pre-7.30 signal enum tables; UR_DATA_IEC_POWER_FACTOR_DEFAULT_THRESHOLD is preserved at the G60 template default.",
            "AnalogoperandTo61850_590.csv is absent from modern URPC — prefer XML export when exact User Display Page remapping is needed without fallback.",
        ),
    ),
    FirmwareNote(
        line="G30 Firmware 6.0x",
        code="v600 / 6.06 · Dec 2011 – Apr 2012",
        badge="Legacy",
        summary="Major 6.x UR feature release (ECO 11-2840 / 12-3254; ~7,280–7,485 registers).",
        details=(
            "Published manual P/N 1601-0166-X1/X2 (Dec 2011 / Apr 2012): expanded FlexLogic capacity, voltage-dependent thermal overload security, open-neutral VTFF detection, and IEC 61850/disturbance recording hardening.",
            "Converter impact: A09ma606 firmware archives report version='600' in .urs/.xml headers; companion XML or EnerVista Offline TargetSettingFile.xml overrides CSV 740 fallback automatically when present.",
        ),
    ),
    FirmwareNote(
        line="G30 Firmware 7.3x – 7.7x",
        code="v730 – v770 · Nov 2014 – May 2018",
        badge="URS Recommended",
        summary="Modern UR 7.x generation (ECO 14-1408 through 18-4517; ~8,500+ registers) with 7\" Graphical HMI & CyberSentry.",
        details=(
            "7.3x (Nov 2014): Foundational IEC 61850 Ed.2 / configurable GOOSE (TxGOOSE datasets) and multi-port Ethernet architecture; first revision with modern URPC Analogoperand CSVs.",
            "7.6x (Jun 2017, ECO 17-3779/3935): Added 7-inch graphical color front panel, integrated USB port, CyberSentry RADIUS PAP authentication, and streamlined protection instantiation.",
            "Converter impact: Exact AnalogoperandTo61850 CSVs (730, 740, 760, 770) are bundled — zero CSV fallback warnings; wide FlexLogic syntax codes (> 0xFFFF) pass through without double-shifting.",
        ),
    ),
    FirmwareNote(
        line="G30 Firmware 8.4x",
        code="v840 · Dec 2022 – Jun 2023",
        badge="Modern",
        summary="UR 8.x generation (GER-4940, ECO 22-7333 / 23-7692) aligned with G60 8.x IEC 61850 & Synchrocheck.",
        details=(
            "Published under GER-4940 (manual 1601-0166-AN1/AN2): re-introduced legacy fixed GOOSE compatibility with v7.2x relays alongside configurable GOOSE, added Synchrocheck dV/dAngle/dFreq FlexLogic operands, and RTOS/CVE security patches.",
            "Converter impact: Bundled AnalogoperandTo61850_840.csv gives exact IEC 61850 path joins against all G60 8.4x–8.8x targets.",
        ),
    ),
)


G60_FIRMWARE_NOTES: tuple[FirmwareNote, ...] = (
    FirmwareNote(
        line="G60 Firmware 8.8x",
        code="v880 · Jul 2026 (GER-5026)",
        badge="Latest",
        summary="11,151 XML / 11,536 URS registers · ECO 26-0254 (G60-1601-0110-88x-1) · Harmonic Detection & Ground Distance updates.",
        details=(
            "Published under GER-5026 (Jul 2026): SDLC cybersecurity hardening, Load Change analog operands in AnalogoperandTo61850_880.csv, and [BANNER] section in the post-END .urs device tail.",
            "Template delta vs 8.7x (+32 / -16 settings): Harmonic Detection overhauled (Max/Min Gnd PKP, Max/Min Phs PKP, OP Qty replacing Max/Min Op Current) and 20 Harmonic Det operands renamed (IA/IB/IC/IAVG/IG → A/B/C/AVG/G).",
            "Added Ground Distance supervision settings (Gnd Dir Supv Custom, Gnd Dist Zero-seq Dir Supv).",
        ),
    ),
    FirmwareNote(
        line="G60 Firmware 8.7x",
        code="v870 / 8.71 · Oct 2025 – Feb 2026",
        badge="Supported",
        summary="11,135 XML / 11,519 URS registers · ECO 25-0484 / 26-0057 · RTOS security & Loss of Excitation expansion.",
        details=(
            "Published in G60-1601-0110-87x-1/2 (Oct 2025 / Feb 2026): VxWorks RTOS cybersecurity vulnerability patches, communication stability fixes, and tighter memory-map verification.",
            "Template delta vs 8.6x (+18 settings): added Loss of Excitation Angle 1, Angle 2, and Pickup Delay 3 across Setting Groups 1–6.",
            "Bundled refreshed AnalogoperandTo61850_870.csv (includes GE's comma formatting fix for SRC 1–6 Frequency).",
        ),
    ),
    FirmwareNote(
        line="G60 Firmware 8.6x",
        code="v860 · Oct 2024 – Jul 2025",
        badge="Default",
        summary="11,117 XML / 11,500 URS registers · ECO 24-0338 / 25-0291 · Two-source Split-Phase, RxGOOSE Quality & signed FW.",
        details=(
            "Published in G60-1601-0110-86x (Oct 2024 – Jul 2025): added two winding sources for Split-Phase protection (replacing single Split Phase Source), optional G60 Transformer Differential + 3-DSP support, 70 Hz frequency pickup limit, 80° Load Encroachment angle, RxGOOSE Quality Check, and signed firmware authentication.",
            "Template delta vs 8.5x (+43 / -6 settings): added IRIG-B UTC Offset, Breaker/Switch Phase A/3-Pole/B/C DPS Inputs, and dual Source 1 / Source 2.",
            "Default target template (G60 Base.xml / .urs) when no explicit firmware is selected.",
        ),
    ),
    FirmwareNote(
        line="G60 Firmware 8.5x",
        code="v850 · Nov 2023 (GER-4955)",
        badge="Supported",
        summary="11,080 XML / 11,467 URS registers · ECO 23-7922 · Station Name, Test Mode security & UR Setup Flex/SCD fixes.",
        details=(
            "Published under GER-4955 (manual 1601-0110-AP1, Nov 2023): paired with EnerVista UR Setup 8.50/8.51 fixes for custom FlexElement rendering in graphical FlexLogic Editor and OpenSCD EnumType definitions.",
            "Template delta vs 8.4x (+2 settings): added Station Name and Test Mode Trip Security.",
        ),
    ),
    FirmwareNote(
        line="G60 Firmware 8.4x",
        code="v840 · Dec 2022 – Jun 2023 (GER-4940)",
        badge="Supported",
        summary="11,078 XML / 11,465 URS registers · ECO 22-7333 / 23-7692 · Earliest bundled G60 8.x baseline.",
        details=(
            "Published under GER-4940 (manual 1601-0110-AN1/AN2): re-introduced legacy fixed GOOSE support alongside configurable IEC 61850 GOOSE, added Synchrocheck dV/dAngle/dFreq operands, and applied RTOS/CVE cybersecurity patches.",
            "Baseline G60 8.x template with full paired XML + URS bases and AnalogoperandTo61850_840.csv.",
        ),
    ),
)
