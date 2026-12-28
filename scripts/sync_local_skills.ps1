<#
.SYNOPSIS
    Transactionally sync or roll back the medical-imaging-fellow-editor-reviewer Skill on Windows.
.DESCRIPTION
    Safely synchronizes the modular Skill directory to local AI agent global skill folders
    (Antigravity, Claude Code, Codex, Cursor) or a custom -TargetDir.
    Safety workflow:
      1. Validate source files and compute SHA-256 manifest.
      2. Inspect destination and report local differences.
      3. Stage copy outside skills/ and verify file count + per-file SHA-256.
      4. Back up existing destination outside skills/ (prevents duplicate skill discovery).
      5. Atomically swap staging -> destination and verify; automatically roll back on failure.
#>
param(
    [switch]$All,
    [switch]$DryRun,
    [switch]$Force,
    [switch]$Rollback,
    [ValidateSet('antigravity', 'claude', 'codex', 'cursor')]
    [string[]]$Targets,
    [string]$TargetDir,
    [string]$BackupRoot,
    [string]$SourceDir
)

$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
$SkillName = 'medical-imaging-fellow-editor-reviewer'
if (-not $SourceDir) {
    $SourceDir = Join-Path $RepoRoot "skills\$SkillName"
}
$SourceDir = $SourceDir.TrimEnd('\', '/')
if ($TargetDir) { $TargetDir = $TargetDir.TrimEnd('\', '/') }
if ($BackupRoot) { $BackupRoot = $BackupRoot.TrimEnd('\', '/') }

$ExpectedFiles = @(
    'SKILL.md',
    'references/01-modes-and-revision.md',
    'references/02-algorithms-and-stats.md',
    'references/03-thoracic-lung-cancer.md',
    'references/04-review-articles.md',
    'references/05-figures-and-compliance.md'
)

function Get-Sha256Hex {
    param([string]$FilePath)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $stream = $null
    try {
        $stream = [System.IO.File]::OpenRead($FilePath)
        $hashBytes = $sha.ComputeHash($stream)
        return ([System.BitConverter]::ToString($hashBytes)).Replace('-', '').ToLowerInvariant()
    } finally {
        if ($null -ne $stream) {
            $stream.Dispose()
        }
        $sha.Dispose()
    }
}

function Assert-NotReparsePoint {
    param(
        $Item,
        [string]$RelPath
    )
    if (($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Refusing to traverse reparse point (symlink/junction): $RelPath"
    }
}

function Add-DirManifestEntries {
    param(
        [System.IO.DirectoryInfo]$Directory,
        [string]$Prefix,
        $Manifest
    )
    $files = @($Directory.GetFiles() | Sort-Object Name)
    foreach ($file in $files) {
        $rel = "$Prefix$($file.Name)"
        Assert-NotReparsePoint -Item $file -RelPath $rel
        $Manifest[$rel] = Get-Sha256Hex -FilePath $file.FullName
    }
    $subdirs = @($Directory.GetDirectories() | Sort-Object Name)
    foreach ($sub in $subdirs) {
        $subRel = "$Prefix$($sub.Name)"
        Assert-NotReparsePoint -Item $sub -RelPath $subRel
        Add-DirManifestEntries -Directory $sub -Prefix "$subRel/" -Manifest $Manifest
    }
}

function Get-DirManifest {
    param([string]$RootPath)
    $resolvedRoot = (Resolve-Path -LiteralPath $RootPath).Path
    $rootInfo = New-Object System.IO.DirectoryInfo($resolvedRoot)
    if (-not $rootInfo.Exists) {
        throw "Directory not found for manifest scan: $RootPath"
    }
    $entries = [ordered]@{}
    Add-DirManifestEntries -Directory $rootInfo -Prefix '' -Manifest $entries
    $sorted = [ordered]@{}
    $keys = @($entries.Keys)
    [Array]::Sort($keys, [System.StringComparer]::Ordinal)
    foreach ($key in $keys) {
        $sorted[$key] = $entries[$key]
    }
    return $sorted
}

function Compare-Manifests {
    param($Expected, $Actual)
    $diffs = @()
    foreach ($k in $Expected.Keys) {
        if (-not $Actual.Contains($k)) {
            $diffs += "missing:$k"
        } elseif ($Actual[$k] -ne $Expected[$k]) {
            $diffs += "modified:$k"
        }
    }
    foreach ($k in $Actual.Keys) {
        if (-not $Expected.Contains($k)) {
            $diffs += "extra:$k"
        }
    }
    return $diffs
}

function Assert-ValidSource {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        throw "Source Skill directory not found: $Path"
    }
    foreach ($rel in $ExpectedFiles) {
        $full = Join-Path $Path ($rel.Replace('/', '\'))
        if (-not (Test-Path -LiteralPath $full -PathType Leaf)) {
            throw "Source integrity check failed: missing required file '$rel' in $Path"
        }
        if ((Get-Item -LiteralPath $full).Length -eq 0) {
            throw "Source integrity check failed: empty file '$rel' in $Path"
        }
    }
}

function Invoke-RollbackTarget {
    param(
        [string]$Label,
        [string]$DestDir,
        [string]$TargetBackupRoot
    )
    if (-not (Test-Path -LiteralPath $TargetBackupRoot -PathType Container)) {
        throw "No backup directory found for $Label at $TargetBackupRoot"
    }
    $backups = Get-ChildItem -LiteralPath $TargetBackupRoot -Directory |
        Where-Object { $_.Name -like 'backup-*' } |
        Sort-Object Name -Descending
    if (-not $backups -or $backups.Count -eq 0) {
        throw "No rollback snapshots available for $Label in $TargetBackupRoot"
    }
    $latest = $backups[0].FullName
    if (-not (Test-Path -LiteralPath (Join-Path $latest 'SKILL.md') -PathType Leaf)) {
        throw "Latest backup is invalid (missing SKILL.md): $latest"
    }

    if ($DryRun) {
        Write-Host "[DRY-RUN] Would roll back $Label ($DestDir) from $latest"
        return
    }

    $backupManifest = Get-DirManifest -RootPath $latest
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    $stagingDir = Join-Path $TargetBackupRoot ".staging-rollback-$stamp-$PID"
    $prevBackup = Join-Path $TargetBackupRoot "pre-rollback-$stamp-$PID"
    $movedCurrent = $false

    try {
        Copy-Item -Recurse -Force -LiteralPath $latest -Destination $stagingDir
        $stageManifest = Get-DirManifest -RootPath $stagingDir
        $stageDiffs = Compare-Manifests -Expected $backupManifest -Actual $stageManifest
        if ($stageDiffs.Count -gt 0) {
            throw "Rollback staging verification failed: $($stageDiffs -join ', ')"
        }

        $destParent = Split-Path -Parent $DestDir
        New-Item -ItemType Directory -Force -Path $destParent | Out-Null

        if (Test-Path -LiteralPath $DestDir) {
            Move-Item -LiteralPath $DestDir -Destination $prevBackup
            $movedCurrent = $true
        }

        Move-Item -LiteralPath $stagingDir -Destination $DestDir

        $finalManifest = Get-DirManifest -RootPath $DestDir
        $finalDiffs = Compare-Manifests -Expected $backupManifest -Actual $finalManifest
        if ($finalDiffs.Count -gt 0) {
            throw "Post-rollback verification failed: $($finalDiffs -join ', ')"
        }

        Write-Host "[OK] Rolled back $Label ($DestDir) from $latest (files=$($finalManifest.Count), verified SHA-256)"
    } catch {
        if ($movedCurrent -and (Test-Path -LiteralPath $prevBackup)) {
            if (Test-Path -LiteralPath $DestDir) {
                Remove-Item -Recurse -Force -LiteralPath $DestDir -ErrorAction SilentlyContinue
            }
            Move-Item -LiteralPath $prevBackup -Destination $DestDir -ErrorAction SilentlyContinue
            Write-Warning "[ROLLBACK] Restored previous state of $DestDir after failed rollback."
        }
        if (Test-Path -LiteralPath $stagingDir) {
            Remove-Item -Recurse -Force -LiteralPath $stagingDir -ErrorAction SilentlyContinue
        }
        throw
    }
}

function Invoke-SyncTarget {
    param(
        [string]$Label,
        [string]$DestDir,
        [string]$TargetBackupRoot,
        $SourceManifest
    )
    $destExists = Test-Path -LiteralPath $DestDir
    if ($destExists) {
        $destManifest = Get-DirManifest -RootPath $DestDir
        $diffs = Compare-Manifests -Expected $SourceManifest -Actual $destManifest
        if ($diffs.Count -eq 0 -and -not $Force) {
            Write-Host "[SKIP] $Label already up to date ($DestDir, files=$($SourceManifest.Count))"
            return
        }
        if ($diffs.Count -gt 0) {
            Write-Host "[INFO] $Label differences detected ($($diffs.Count)): $($diffs -join ', ')"
        }
    }

    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    $backupDir = Join-Path $TargetBackupRoot "backup-$stamp-$PID"
    $stagingDir = Join-Path $TargetBackupRoot ".staging-$stamp-$PID"

    if ($DryRun) {
        if ($destExists) {
            Write-Host "[DRY-RUN] Would stage $($SourceManifest.Count) files, back up $DestDir -> $backupDir, and swap into $DestDir"
        } else {
            Write-Host "[DRY-RUN] Would stage $($SourceManifest.Count) files and install into $DestDir"
        }
        return
    }

    $destParent = Split-Path -Parent $DestDir
    New-Item -ItemType Directory -Force -Path $destParent | Out-Null
    New-Item -ItemType Directory -Force -Path $TargetBackupRoot | Out-Null

    $movedOld = $false
    try {
        # 1. Copy to staging directory outside skills/
        Copy-Item -Recurse -Force -LiteralPath $SourceDir -Destination $stagingDir

        # 2. Verify file count and SHA-256 of every staged file before touching live destination
        $stageManifest = Get-DirManifest -RootPath $stagingDir
        $stageDiffs = Compare-Manifests -Expected $SourceManifest -Actual $stageManifest
        if ($stageManifest.Count -ne $SourceManifest.Count -or $stageDiffs.Count -gt 0) {
            throw "Staging SHA-256 verification failed for $Label ($($stageDiffs -join ', '))"
        }

        # 3. Move existing destination to backup (never delete before swap succeeds)
        if ($destExists) {
            Move-Item -LiteralPath $DestDir -Destination $backupDir
            $movedOld = $true
        }

        # 4. Atomic swap into destination
        Move-Item -LiteralPath $stagingDir -Destination $DestDir

        # 5. Final verification on live destination
        $finalManifest = Get-DirManifest -RootPath $DestDir
        $finalDiffs = Compare-Manifests -Expected $SourceManifest -Actual $finalManifest
        if ($finalManifest.Count -ne $SourceManifest.Count -or $finalDiffs.Count -gt 0) {
            throw "Post-swap SHA-256 verification failed for $Label ($($finalDiffs -join ', '))"
        }

        $backupNote = if ($movedOld) { "backup=$backupDir" } else { 'backup=none' }
        Write-Host "[OK] Synced $SkillName -> $Label ($DestDir) [files=$($finalManifest.Count), SHA-256 verified, $backupNote]"
    } catch {
        if ($movedOld -and (Test-Path -LiteralPath $backupDir)) {
            if (Test-Path -LiteralPath $DestDir) {
                Remove-Item -Recurse -Force -LiteralPath $DestDir -ErrorAction SilentlyContinue
            }
            Move-Item -LiteralPath $backupDir -Destination $DestDir -ErrorAction SilentlyContinue
            Write-Warning "[ROLLBACK] Restored previous $Label directory from $backupDir"
        }
        if (Test-Path -LiteralPath $stagingDir) {
            Remove-Item -Recurse -Force -LiteralPath $stagingDir -ErrorAction SilentlyContinue
        }
        throw
    }
}

$Jobs = @()
if ($TargetDir) {
    $resolvedBackupRoot = if ($BackupRoot) {
        $BackupRoot
    } else {
        Join-Path (Split-Path -Parent $TargetDir) ".skill-backups\$SkillName"
    }
    $Jobs += [pscustomobject]@{
        Label      = 'custom'
        DestDir    = $TargetDir
        BackupRoot = $resolvedBackupRoot
    }
} else {
    $TargetMap = @{
        antigravity = @{
            Parent     = (Join-Path $HOME '.gemini\config')
            DestDir    = (Join-Path $HOME ".gemini\config\skills\$SkillName")
            BackupRoot = (Join-Path $HOME ".gemini\config\.skill-backups\$SkillName")
        }
        claude = @{
            Parent     = (Join-Path $HOME '.claude')
            DestDir    = (Join-Path $HOME ".claude\skills\$SkillName")
            BackupRoot = (Join-Path $HOME ".claude\.skill-backups\$SkillName")
        }
        codex = @{
            Parent     = (Join-Path $HOME '.codex')
            DestDir    = (Join-Path $HOME ".codex\skills\$SkillName")
            BackupRoot = (Join-Path $HOME ".codex\.skill-backups\$SkillName")
        }
        cursor = @{
            Parent     = (Join-Path $HOME '.cursor')
            DestDir    = (Join-Path $HOME ".cursor\skills\$SkillName")
            BackupRoot = (Join-Path $HOME ".cursor\.skill-backups\$SkillName")
        }
    }

    if ($Targets -and $Targets.Count -gt 0) {
        $Selected = $Targets
    } elseif ($All) {
        $Selected = @('antigravity', 'claude', 'codex', 'cursor')
    } else {
        $Selected = @()
        foreach ($key in @('antigravity', 'claude', 'codex', 'cursor')) {
            if (Test-Path -LiteralPath $TargetMap[$key].Parent) {
                $Selected += $key
            }
        }
    }

    foreach ($tool in $Selected) {
        $Jobs += [pscustomobject]@{
            Label      = $tool
            DestDir    = $TargetMap[$tool].DestDir
            BackupRoot = if ($BackupRoot) { Join-Path $BackupRoot $tool } else { $TargetMap[$tool].BackupRoot }
        }
    }
}

if ($Jobs.Count -eq 0) {
    Write-Host "No existing local AI config directories detected. Re-run with -All or -Targets antigravity,claude,codex,cursor."
    exit 0
}

if (-not $Rollback) {
    Assert-ValidSource -Path $SourceDir
    $SourceManifest = Get-DirManifest -RootPath $SourceDir
}

$Failures = 0
foreach ($job in $Jobs) {
    try {
        if ($Rollback) {
            Invoke-RollbackTarget -Label $job.Label -DestDir $job.DestDir -TargetBackupRoot $job.BackupRoot
        } else {
            Invoke-SyncTarget -Label $job.Label -DestDir $job.DestDir -TargetBackupRoot $job.BackupRoot -SourceManifest $SourceManifest
        }
    } catch {
        Write-Error "[ERROR] $($job.Label) failed: $($_.Exception.Message)" -ErrorAction Continue
        $Failures++
    }
}

if ($Failures -gt 0) {
    exit 1
}
exit 0
