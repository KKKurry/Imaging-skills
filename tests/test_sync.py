import ctypes
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict

REPO_ROOT = Path(__file__).resolve().parent.parent
PS1_SCRIPT = REPO_ROOT / "scripts" / "sync_local_skills.ps1"
SH_SCRIPT = REPO_ROOT / "scripts" / "sync_local_skills.sh"
SOURCE_SKILL = REPO_ROOT / "skills" / "medical-imaging-fellow-editor-reviewer"


def dir_manifest(root: Path) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            result[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result


@unittest.skipUnless(sys.platform == "win32", "PowerShell sync tests run on Windows")
class TestPowerShellSync(unittest.TestCase):
    def _run_ps1(self, args) -> subprocess.CompletedProcess:
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1_SCRIPT), *args]
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_fresh_install_skip_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"

            # Dry run on fresh target should not create destination
            r_dry = self._run_ps1(["-DryRun", "-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r_dry.returncode, 0, r_dry.stderr)
            self.assertIn("[DRY-RUN]", r_dry.stdout)
            self.assertFalse(dest.exists())

            # Fresh install
            r1 = self._run_ps1(["-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("[OK] Synced", r1.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            # Second run should skip as up-to-date
            r2 = self._run_ps1(["-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("[SKIP]", r2.stdout)

    def test_local_modification_backup_and_explicit_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"

            r0 = self._run_ps1(["-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r0.returncode, 0, r0.stderr)

            # Simulate user local edits
            (dest / "SKILL.md").write_text("LOCAL_CUSTOM_EDIT\n", encoding="utf-8")
            (dest / "local-note.md").write_text("KEEP_IN_BACKUP\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)

            # Sync should back up outside skills/ and replace live copy cleanly
            r_sync = self._run_ps1(["-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r_sync.returncode, 0, r_sync.stderr)
            self.assertIn("differences detected", r_sync.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            # Ensure skills/ contains ONLY the single live skill directory (no duplicate backup inside skills/)
            self.assertEqual(len(list((base / "skills").iterdir())), 1)

            # Explicit rollback restores exact pre-sync local edits
            r_rb = self._run_ps1(["-Rollback", "-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r_rb.returncode, 0, r_rb.stderr)
            self.assertIn("[OK] Rolled back", r_rb.stdout)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_copy_failure_keeps_existing_intact_and_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"

            r0 = self._run_ps1(["-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r0.returncode, 0, r0.stderr)
            (dest / "SKILL.md").write_text("EXISTING_LIVE_CONTENT\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)

            # Inject Copy-Item failure without modifying production script
            ps_cmd = (
                "function Copy-Item { throw 'Simulated copy failure' }; "
                f"& '{PS1_SCRIPT}' -TargetDir '{dest}' -BackupRoot '{backups}'"
            )
            r = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("[OK] Synced", r.stdout)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_swap_failure_rolls_back_automatically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"

            r0 = self._run_ps1(["-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r0.returncode, 0, r0.stderr)
            (dest / "SKILL.md").write_text("MUST_SURVIVE_SWAP_FAILURE\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)

            # Allow 1st Move-Item (dest -> backup), fail 2nd Move-Item (staging -> dest),
            # allow 3rd Move-Item (automatic rollback backup -> dest).
            ps_cmd = (
                "$script:moveCalls = 0; "
                "function Move-Item { "
                "  $script:moveCalls++; "
                "  if ($script:moveCalls -eq 2) { throw 'Simulated swap failure' } "
                "  Microsoft.PowerShell.Management\\Move-Item @args "
                "}; "
                f"& '{PS1_SCRIPT}' -TargetDir '{dest}' -BackupRoot '{backups}'"
            )
            r = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("[OK] Synced", r.stdout)
            self.assertIn("[ROLLBACK]", r.stdout + r.stderr)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_sha256_helper_matches_known_vectors(self) -> None:
        script_text = PS1_SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("Get-FileHash", script_text)

        # Extract Get-Sha256Hex definition from the production script and verify against known SHA-256 vectors.
        start = script_text.index("function Get-Sha256Hex {")
        end = script_text.index("function Get-DirManifest {")
        helper_def = script_text[start:end]

        vectors = [
            ("empty.bin", b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
            ("abc.txt", b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
            (
                "utf8-[v2.1].txt",
                "Medical imaging SHA-256 vector\n".encode("utf-8"),
                hashlib.sha256("Medical imaging SHA-256 vector\n".encode("utf-8")).hexdigest(),
            ),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            harness = base / "check_hash.ps1"
            lines = [
                "Import-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility",
                "if (Test-Path Function:\\Get-FileHash) { Remove-Item Function:\\Get-FileHash -Force }",
                "$PSModuleAutoLoadingPreference = 'None'",
                helper_def,
            ]
            for name, payload, _ in vectors:
                fpath = base / name
                fpath.write_bytes(payload)
                lines.append(f"Write-Output ('{name}=' + (Get-Sha256Hex -FilePath '{fpath}'))")
            harness.write_text("\n".join(lines) + "\n", encoding="utf-8")

            r = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            got = dict(line.split("=", 1) for line in r.stdout.strip().splitlines() if "=" in line)
            for name, _, expected in vectors:
                self.assertEqual(got.get(name), expected, f"SHA-256 mismatch for {name}")

    def test_sync_and_rollback_succeed_without_get_filehash(self) -> None:
        prefix = (
            "Import-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility; "
            "if (Test-Path Function:\\Get-FileHash) { Remove-Item Function:\\Get-FileHash -Force }; "
            "$PSModuleAutoLoadingPreference = 'None'; "
            "if (Get-Command Get-FileHash -ErrorAction SilentlyContinue) { throw 'Get-FileHash still present' }; "
        )

        def run_without_get_filehash(args_str: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-Command",
                    f"{prefix}& '{PS1_SCRIPT}' {args_str}",
                ],
                capture_output=True,
                text=True,
            )

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"
            common = f"-TargetDir '{dest}' -BackupRoot '{backups}'"

            # 1. Fresh install succeeds without Get-FileHash
            r1 = run_without_get_filehash(common)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("[OK] Synced", r1.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            # 2. Second run detects identical SHA-256 and skips
            r2 = run_without_get_filehash(common)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("[SKIP]", r2.stdout)

            # 3. Local modification triggers backup + swap without Get-FileHash
            (dest / "SKILL.md").write_text("LOCAL_EDIT_NO_GET_FILEHASH\n", encoding="utf-8")
            (dest / "extra-local.md").write_text("EXTRA_LOCAL\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)

            r3 = run_without_get_filehash(common)
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertIn("differences detected", r3.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            # 4. Explicit rollback also succeeds without Get-FileHash
            r4 = run_without_get_filehash(f"-Rollback {common}")
            self.assertEqual(r4.returncode, 0, r4.stderr)
            self.assertIn("[OK] Rolled back", r4.stdout)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_sync_and_rollback_with_8dot3_short_and_disparate_roots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Create long/space/bracketed target root and obtain its Windows 8.3 short path.
            long_root = base / "runneradmin_long_workspace" / "dir with spaces [v2.1]"
            long_root.mkdir(parents=True)

            buf = ctypes.create_unicode_buffer(1024)
            short_len = ctypes.windll.kernel32.GetShortPathNameW(str(long_root), buf, 1024)
            self.assertGreater(short_len, 0)
            short_root = Path(buf.value)

            # Hybrid short-parent + long-leaf path mirrors GitHub Actions C:\Users\RUNNER~1\...\tmp...
            dest = short_root / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = short_root / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"

            # Also copy source Skill into a separate long root (different from repo checkout root)
            alt_source_parent = base / "alt_source_long_root"
            alt_source = alt_source_parent / "medical-imaging-fellow-editor-reviewer"
            shutil.copytree(SOURCE_SKILL, alt_source)
            buf2 = ctypes.create_unicode_buffer(1024)
            self.assertGreater(ctypes.windll.kernel32.GetShortPathNameW(str(alt_source), buf2, 1024), 0)
            alt_source_short = buf2.value

            # Pass mixed forward slashes & trailing slash on target to exercise root normalization too.
            dest_arg = str(dest).replace("\\", "/") + "/"
            backups_arg = str(backups).replace("\\", "/")

            # 1. Fresh install across disparate 8.3 short source and target roots
            r1 = self._run_ps1(
                ["-SourceDir", alt_source_short, "-TargetDir", dest_arg, "-BackupRoot", backups_arg]
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("[OK] Synced", r1.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            # 2. Second run detects identical manifest and skips
            r2 = self._run_ps1(
                ["-SourceDir", str(alt_source), "-TargetDir", str(dest), "-BackupRoot", str(backups)]
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("[SKIP]", r2.stdout)

            # 3. Local edit under 8.3 short root -> backup + swap + explicit rollback
            (dest / "SKILL.md").write_text("SHORT_PATH_LOCAL_EDIT\n", encoding="utf-8")
            (dest / "references" / "extra-local.md").write_text("EXTRA_SUBDIR_FILE\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)

            r3 = self._run_ps1(
                ["-SourceDir", alt_source_short, "-TargetDir", dest_arg, "-BackupRoot", backups_arg]
            )
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertIn("differences detected", r3.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            r4 = self._run_ps1(["-Rollback", "-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r4.returncode, 0, r4.stderr)
            self.assertIn("[OK] Rolled back", r4.stdout)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_hidden_files_consistent_between_manifest_copy_and_rollback(self) -> None:
        FILE_ATTRIBUTE_HIDDEN = 0x02
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "src_with_hidden"
            shutil.copytree(SOURCE_SKILL, src)
            hidden_file = src / "hidden-note.txt"
            hidden_dir = src / ".hidden_meta"
            hidden_dir.mkdir()
            hidden_nested = hidden_dir / "nested.txt"
            hidden_file.write_text("HIDDEN_V1\n", encoding="utf-8")
            hidden_nested.write_text("HIDDEN_NESTED_V1\n", encoding="utf-8")
            self.assertNotEqual(ctypes.windll.kernel32.SetFileAttributesW(str(hidden_file), FILE_ATTRIBUTE_HIDDEN), 0)
            self.assertNotEqual(ctypes.windll.kernel32.SetFileAttributesW(str(hidden_dir), FILE_ATTRIBUTE_HIDDEN), 0)

            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"

            # 1. Sync copies and verifies both normal and Hidden files (no verification omission)
            r1 = self._run_ps1(["-SourceDir", str(src), "-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("files=8", r1.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(src))

            # 2. Modifying ONLY the hidden file in dest must be detected, backed up, and rollback-restorable
            dest_hidden = dest / "hidden-note.txt"
            # Clear Hidden attribute briefly to overwrite on Windows, then re-apply Hidden attribute
            ctypes.windll.kernel32.SetFileAttributesW(str(dest_hidden), 0x80)
            dest_hidden.write_text("HIDDEN_LOCAL_MODIFIED\n", encoding="utf-8")
            ctypes.windll.kernel32.SetFileAttributesW(str(dest_hidden), FILE_ATTRIBUTE_HIDDEN)
            before_manifest = dir_manifest(dest)

            r2 = self._run_ps1(["-SourceDir", str(src), "-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("modified:hidden-note.txt", r2.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(src))

            r3 = self._run_ps1(["-Rollback", "-TargetDir", str(dest), "-BackupRoot", str(backups)])
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_reparse_point_guard_rejects_symlinks_and_cyclic_junctions(self) -> None:
        script_text = PS1_SCRIPT.read_text(encoding="utf-8")
        start = script_text.index("function Assert-NotReparsePoint {")
        end = script_text.index("function Add-DirManifestEntries {")
        guard_def = script_text[start:end]

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1. Direct unit check of Assert-NotReparsePoint (always executes, even in restricted sandboxes)
            harness = base / "test_reparse_guard.ps1"
            harness.write_text(
                guard_def
                + "\n"
                + "$ok = [pscustomobject]@{ Attributes = ([System.IO.FileAttributes]::Hidden -bor [System.IO.FileAttributes]::System) }\n"
                + "Assert-NotReparsePoint -Item $ok -RelPath 'hidden.txt'\n"
                + "$junc = [pscustomobject]@{ Attributes = ([System.IO.FileAttributes]::Directory -bor [System.IO.FileAttributes]::ReparsePoint) }\n"
                + "$caughtDir = $false\n"
                + "try { Assert-NotReparsePoint -Item $junc -RelPath 'loop_dir' } catch { if ($_.Exception.Message -like '*Refusing to traverse reparse point*loop_dir*') { $caughtDir = $true } }\n"
                + "if (-not $caughtDir) { throw 'Failed to reject directory reparse point' }\n"
                + "$sym = [pscustomobject]@{ Attributes = ([System.IO.FileAttributes]::Archive -bor [System.IO.FileAttributes]::ReparsePoint) }\n"
                + "$caughtFile = $false\n"
                + "try { Assert-NotReparsePoint -Item $sym -RelPath 'link.md' } catch { if ($_.Exception.Message -like '*Refusing to traverse reparse point*link.md*') { $caughtFile = $true } }\n"
                + "if (-not $caughtFile) { throw 'Failed to reject file reparse point' }\n"
                + "Write-Output 'GUARD_OK'\n",
                encoding="utf-8",
            )
            r_guard = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_guard.returncode, 0, r_guard.stderr)
            self.assertIn("GUARD_OK", r_guard.stdout)

            # 2. Real OS cyclic directory junction end-to-end test (runs on full Windows / GitHub Actions CI)
            src = base / "src_cyclic"
            shutil.copytree(SOURCE_SKILL, src)
            loop = src / "loop_to_self"
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"
            mk = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"New-Item -ItemType Junction -Path '{loop}' -Target '{src}' | Out-Null",
                ],
                capture_output=True,
                text=True,
            )
            if mk.returncode == 0:
                try:
                    r_cyc = self._run_ps1(
                        ["-SourceDir", str(src), "-TargetDir", str(dest), "-BackupRoot", str(backups)]
                    )
                    self.assertNotEqual(r_cyc.returncode, 0)
                    self.assertIn("Refusing to traverse reparse point", r_cyc.stderr)
                    self.assertIn("loop_to_self", r_cyc.stderr)
                    self.assertFalse(dest.exists())
                finally:
                    subprocess.run(["cmd", "/c", "rmdir", str(loop)], capture_output=True, text=True)


@unittest.skipUnless(sys.platform != "win32", "Bash sync tests run on POSIX (macOS/Linux CI)")
class TestBashSync(unittest.TestCase):
    def _run_sh(self, args, env=None) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(SH_SCRIPT), *args], capture_output=True, text=True, env=env)

    def test_fresh_install_dry_run_backup_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"

            r_dry = self._run_sh(["--dry-run", "--target-dir", str(dest), "--backup-root", str(backups)])
            self.assertEqual(r_dry.returncode, 0, r_dry.stderr)
            self.assertIn("[DRY-RUN]", r_dry.stdout)
            self.assertFalse(dest.exists())

            r1 = self._run_sh(["--target-dir", str(dest), "--backup-root", str(backups)])
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("[OK] Synced", r1.stdout)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            r2 = self._run_sh(["--target-dir", str(dest), "--backup-root", str(backups)])
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("[SKIP]", r2.stdout)

            # Local edit -> sync -> rollback
            (dest / "SKILL.md").write_text("POSIX_LOCAL_EDIT\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)
            r3 = self._run_sh(["--target-dir", str(dest), "--backup-root", str(backups)])
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertEqual(dir_manifest(dest), dir_manifest(SOURCE_SKILL))

            r_rb = self._run_sh(["--rollback", "--target-dir", str(dest), "--backup-root", str(backups)])
            self.assertEqual(r_rb.returncode, 0, r_rb.stderr)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_copy_failure_returns_nonzero_and_preserves_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"
            fake_bin = base / "fakebin"
            fake_bin.mkdir()

            self.assertEqual(self._run_sh(["--target-dir", str(dest), "--backup-root", str(backups)]).returncode, 0)
            (dest / "SKILL.md").write_text("MUST_NOT_BE_DELETED\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)

            fake_cp = fake_bin / "cp"
            fake_cp.write_text("#!/usr/bin/env bash\necho 'simulated cp error' >&2\nexit 1\n", encoding="utf-8")
            fake_cp.chmod(fake_cp.stat().st_mode | stat.S_IXUSR)

            env = os.environ.copy()
            env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"

            r = self._run_sh(["--target-dir", str(dest), "--backup-root", str(backups)], env=env)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("[OK] Synced", r.stdout)
            self.assertEqual(dir_manifest(dest), before_manifest)

    def test_swap_failure_rolls_back_automatically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest = base / "skills" / "medical-imaging-fellow-editor-reviewer"
            backups = base / ".skill-backups" / "medical-imaging-fellow-editor-reviewer"
            fake_bin = base / "fakebin"
            fake_bin.mkdir()
            counter_file = base / "mv_count"
            real_mv = shutil.which("mv")
            assert real_mv is not None

            self.assertEqual(self._run_sh(["--target-dir", str(dest), "--backup-root", str(backups)]).returncode, 0)
            (dest / "SKILL.md").write_text("SURVIVE_BASH_SWAP_FAIL\n", encoding="utf-8")
            before_manifest = dir_manifest(dest)

            fake_mv = fake_bin / "mv"
            fake_mv.write_text(
                f"#!/usr/bin/env bash\n"
                f"c=0\n"
                f"if [[ -f '{counter_file}' ]]; then c=$(cat '{counter_file}'); fi\n"
                f"c=$((c + 1))\n"
                f"echo $c > '{counter_file}'\n"
                f"if [[ $c -eq 2 ]]; then echo 'simulated swap fail' >&2; exit 1; fi\n"
                f"exec '{real_mv}' \"$@\"\n",
                encoding="utf-8",
            )
            fake_mv.chmod(fake_mv.stat().st_mode | stat.S_IXUSR)

            env = os.environ.copy()
            env["PATH"] = f"{fake_bin}{os.pathsep}{env.get('PATH', '')}"

            r = self._run_sh(["--target-dir", str(dest), "--backup-root", str(backups)], env=env)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("[OK] Synced", r.stdout)
            self.assertIn("[ROLLBACK]", r.stderr)
            self.assertEqual(dir_manifest(dest), before_manifest)


if __name__ == "__main__":
    unittest.main()
