# Changelog

All notable changes to this Skill repository will be documented in this file.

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
