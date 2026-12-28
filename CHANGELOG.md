# Changelog

All notable changes to this Skill repository will be documented in this file.

## [2.1.2] - 2026-12-28

### Added
- **Publication-Grade Figure Audit & Medical Imaging Figure Standards (`05-figures-and-compliance.md`)**: Integrated figure-contract & anti-redundancy checks (3-second core claim, orthogonal multi-panel progression, hero-panel hierarchy), print-first physical sizing & vector-master export rules, anti-pattern audit (banning default palettes and `jet`/`rainbow` on Grad-CAM/heatmaps/deformation fields, enforcing sans-serif ≥5pt floor and small-n scatter overlays), medical imaging plate/overlay comparability checks (matched window/level, slice, grayscale baseline), and quantitative figure statistical traceability.
- **Negative Trigger Boundaries & Data Integrity Guard (`SKILL.md`)**: Added explicit `DO NOT trigger` boundaries in YAML frontmatter to avoid colliding with standalone figure-making skills or non-medical debugging, and added an explicit no-silent-downsampling/no-silent-filtering rule for local data inspection.

### Fixed
- **Windows CI Robustness (`sync_local_skills.ps1`)**: Replaced external `Get-FileHash` function with core .NET `SHA256`, replaced fragile `Substring` relative-path slicing with recursive `DirectoryInfo` traversal (fixing 8.3 short-path mismatches on `windows-latest`), and added `Assert-NotReparsePoint` guard against nested symlinks/cyclic junctions with full regression tests.
- **GitHub Web-Flow Committer Compatibility (`build_single_prompt.py`)**: Allowed exact `noreply@github.com` for committers only while still enforcing `@users.noreply.github.com` for authors.

## [2.1.1] - 2026-12-28

### Fixed
- **Transactional Sync Safety (`sync_local_skills.ps1` / `sync_local_skills.sh`)**: Replaced destructive delete-before-copy logic with staging outside `skills/`, file-count and per-file SHA-256 verification, out-of-skills backup, atomic swap, automatic rollback on failure, `--dry-run` / `-DryRun`, and explicit `--rollback` / `-Rollback`. Fixed Bash `set -e` suppression bug that previously swallowed copy failures and exited `0`.
- **Strict YAML Validation & Fail-Before-Write (`build_single_prompt.py`)**: Replaced regex-only YAML check with `yaml.safe_load` (enforced via `--require-pyyaml` in CI) plus a strict zero-dependency fallback parser that rejects malformed YAML (e.g., `description: [`, unclosed quotes, duplicate keys). Moved all validations strictly before atomic file writes so errors never overwrite generated prompts.
- **Git Commit Email Privacy Audit**: Added `--check-git-emails` to detect exposed non-noreply personal emails in Git commit history before public push.
- **Accurate Sync Scope in `README.md`**: Clarified that CI guarantees repository-internal consistency between `skills/` and `prompts/`, while local AI tools and web chat platforms require user-triggered updates.

### Added
- Auto-generated compact single-file prompt (`prompts/compact-prompt.md`, ≤ 7,500 chars) for platforms with 8,000-character instruction limits (e.g., ChatGPT Custom GPTs).
- Automated unit and fault-injection test suite (`tests/test_build.py` and `tests/test_sync.py`) executed on both Linux and Windows in GitHub Actions CI.

## [2.1.0] - 2026-12-28

### Added
- Established `1 + 5` high-cohesion modular Skill architecture (`SKILL.md` + 5 specialized reference modules).
- Added competing hypotheses (反方论证), internal `L1–L5` claim-evidence calibration, thoracic/lung cancer module, review-article module, multimodal visual capability boundary, three-stage long-manuscript audit protocol, and revision convergence rule.

## [2.0.0]

### Changed
- Replaced rigid missing-item penalization and forced four-way verdict with five-state evidence classification and evidence-sufficiency gating.
- Updated reporting and statistical standards (`TRIPOD+AI`, `PROBAST+AI`, `STARD-AI`, `CLAIM 2024` vs `CLEAR`, clustered ROC, calibration isolation, registration `det(Dφ)` caveats, ICMJE confidentiality) and added multi-round revision tracking.

## [1.0.0]

### Added
- Initial unified persona-based Skill covering medical imaging algorithm design, 8-dimension top-venue peer review, and SCI manuscript editing.
