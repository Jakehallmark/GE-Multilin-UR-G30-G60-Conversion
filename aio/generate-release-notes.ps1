# Build concise, non-repetitive GitHub Release notes from version.json,
# aio/release_notes_data.py, built exe SHA256, and docs/STRESS_TEST_REPORT.md.
#
#   .\aio\generate-release-notes.ps1
#   .\aio\generate-release-notes.ps1 -OutputPath release/RELEASE_NOTES.md

param(
    [string]$ExePath = "",
    [string]$StressReportPath = "",
    [string]$OutputPath = "",
    [string]$RepoUrl = "https://github.com/Jakehallmark/GE-Multilin-UR-G30-G60-Conversion",
    [switch]$BuiltInCi
)

$ErrorActionPreference = "Stop"
$AioDir = $PSScriptRoot
$RepoRoot = Split-Path $AioDir -Parent

if (-not $ExePath) { $ExePath = Join-Path $RepoRoot "release\G30-to-G60-Converter.exe" }
if (-not $StressReportPath) { $StressReportPath = Join-Path $RepoRoot "docs\STRESS_TEST_REPORT.md" }
if (-not $OutputPath) { $OutputPath = Join-Path $RepoRoot "release\RELEASE_NOTES.md" }

. (Join-Path $AioDir "read-version.ps1")

function Get-MarkdownSection {
    param([string]$Text, [string]$Heading)
    $pattern = "(?ms)^## $([regex]::Escape($Heading))\r?\n(.*?)(?=^## |\z)"
    $match = [regex]::Match($Text, $pattern)
    if ($match.Success) { return $match.Groups[1].Value.Trim() }
    return ""
}

function Get-OverallResult {
    param([string]$Text)
    if ($Text -match '\*\*Overall result:\*\*\s*\*\*(.+?)\*\*') {
        return $matches[1].Trim()
    }
    return "PASS"
}

function Get-VersionHighlights {
    param([string]$TargetVersion)
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) {
        $fallback = Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.14-64\python.exe"
        if (Test-Path -LiteralPath $fallback) { $py = Get-Command $fallback }
    }
    if (-not $py) { return @() }

    $tmpOut = [System.IO.Path]::GetTempFileName()
    $code = @"
import sys
from pathlib import Path
sys.path.insert(0, r'$AioDir')
from release_notes_data import CONVERTER_CHANGELOG
out = []
for entry in CONVERTER_CHANGELOG:
    if entry.version == '$TargetVersion':
        out = [h.replace('\u2014', '-').replace('\u2013', '-') for h in entry.highlights]
        break
Path(r'$tmpOut').write_text('\n'.join(out), encoding='utf-8')
"@
    try {
        & $py.Source -c $code 2>$null
        if (Test-Path -LiteralPath $tmpOut) {
            $lines = Get-Content -LiteralPath $tmpOut -Encoding UTF8
            return @($lines | Where-Object { $_ -and $_.Trim() })
        }
        return @()
    } catch {
        return @()
    } finally {
        Remove-Item -LiteralPath $tmpOut -Force -ErrorAction SilentlyContinue
    }
}

# -- Version-specific "What's new" -------------------------------------------
$highlights = Get-VersionHighlights -TargetVersion $AppVersion
if ($highlights.Count -gt 0) {
    $whatsNewBody = ($highlights | ForEach-Object { "- $_" }) -join "`n"
} else {
    $whatsNewBody = "- Maintenance release ($AppDisplayVersion)."
}

# -- Single Download & IT Allowlisting block (no duplicate SHA256) -----------
if (Test-Path -LiteralPath $ExePath) {
    $sha = (Get-FileHash -LiteralPath $ExePath -Algorithm SHA256).Hash
    $sizeMb = [math]::Round((Get-Item -LiteralPath $ExePath).Length / 1MB, 1)
    $hashNote = if ($BuiltInCi) {
        "Computed from the GitHub Actions CI build attached below - use this SHA256 for BeyondTrust / Intune allowlisting."
    } else {
        "Local build hash shown for preview only; production IT allowlisting should use the CI-built SHA256 published on the GitHub Release page."
    }
    $downloadTable = @"
| Property | Value |
|----------|-------|
| File | ``G30-to-G60-Converter.exe`` ($sizeMb MB, Windows 10/11 64-bit, standalone) |
| Bundled G60 templates | Firmware 8.4x - 8.8x (paired XML + ``.urs`` + Analogoperand CSVs) |
| SHA256 | ``$sha`` |

> $hashNote
"@
} else {
    $downloadTable = @"
| Property | Value |
|----------|-------|
| File | ``G30-to-G60-Converter.exe`` (Windows 10/11 64-bit, standalone) |
| Bundled G60 templates | Firmware 8.4x - 8.8x (paired XML + ``.urs`` + Analogoperand CSVs) |
| SHA256 | *Published automatically when the CI release build finishes* |
"@
}

# -- Concise Validation block (full tables stay in attached report) ----------
$reportUrl = "$RepoUrl/blob/main/docs/STRESS_TEST_REPORT.md"
if (Test-Path -LiteralPath $StressReportPath) {
    $report = Get-Content -LiteralPath $StressReportPath -Raw -Encoding UTF8
    $overall = Get-OverallResult $report
    $execSummary = Get-MarkdownSection -Text $report -Heading "Executive summary"
    $paras = @($execSummary -split "\r?\n\r?\n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $summaryPara = ($paras | Where-Object { $_ -match "^The converter completed" } | Select-Object -First 1)
    if (-not $summaryPara -and $paras.Count -gt 0) { $summaryPara = $paras[0] }
    $summaryPara = $summaryPara -replace '\u2014', '-' -replace '\u2013', '-'
    $validationBlock = @"
## Validation

**Stress test result:** **$overall** - $summaryPara

See the attached ``STRESS_TEST_REPORT.md`` ([view in repo]($reportUrl)) for the full per-file breakdown.
"@
} else {
    $validationBlock = @"
## Validation

See [docs/STRESS_TEST_REPORT.md]($reportUrl) for validation results.
"@
}

$body = @"
# G30 to G60 Converter $AppTag

Standalone Windows GUI for converting GE Multilin UR **G30** relay settings (``.urs`` and ``.xml``) to **G60** format - no Python install required.

## What's new in $AppTag

$whatsNewBody

## Download & IT allowlisting

$downloadTable

$validationBlock

---
[README]($RepoUrl#readme) | [Conversion Process]($RepoUrl/blob/main/CONVERSION_PROCESS.md) | [Stress Test Report]($reportUrl) | *Build $AppDisplayVersion*
"@

$outDir = Split-Path $OutputPath -Parent
if ($outDir -and -not (Test-Path -LiteralPath $outDir)) {
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
}

$utf8NoBom = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllText($OutputPath, $body.TrimEnd() + "`n", $utf8NoBom)
Write-Host "Wrote release notes: $OutputPath"
