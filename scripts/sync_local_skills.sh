#!/usr/bin/env bash
set -euo pipefail

# Transactionally sync or roll back medical-imaging-fellow-editor-reviewer on macOS/Linux.
#
# Usage:
#   ./scripts/sync_local_skills.sh                     # Sync to detected local AI tools
#   ./scripts/sync_local_skills.sh --all               # Sync to all supported tools
#   ./scripts/sync_local_skills.sh --dry-run           # Preview without modifying disk
#   ./scripts/sync_local_skills.sh --force             # Re-sync even if SHA-256 matches
#   ./scripts/sync_local_skills.sh --rollback          # Restore latest backup
#   ./scripts/sync_local_skills.sh --target-dir <dir> [--backup-root <dir>]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SKILL_NAME="medical-imaging-fellow-editor-reviewer"
SOURCE_DIR="${REPO_ROOT}/skills/${SKILL_NAME}"

SYNC_ALL=false
DRY_RUN=false
FORCE=false
ROLLBACK=false
CUSTOM_TARGET_DIR=""
CUSTOM_BACKUP_ROOT=""
TARGETS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --all)         SYNC_ALL=true; shift ;;
    --dry-run)     DRY_RUN=true; shift ;;
    --force)       FORCE=true; shift ;;
    --rollback)    ROLLBACK=true; shift ;;
    --target-dir)  CUSTOM_TARGET_DIR="$2"; shift 2 ;;
    --backup-root) CUSTOM_BACKUP_ROOT="$2"; shift 2 ;;
    --source-dir)  SOURCE_DIR="$2"; shift 2 ;;
    --target)      TARGETS+=("$2"); shift 2 ;;
    -h|--help)
      sed -n '4,12p' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

REQUIRED_FILES=(
  "SKILL.md"
  "references/01-modes-and-revision.md"
  "references/02-algorithms-and-stats.md"
  "references/03-thoracic-lung-cancer.md"
  "references/04-review-articles.md"
  "references/05-figures-and-compliance.md"
)

sha256_file() {
  local file="$1"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$file" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$file" | awk '{print $1}'
  else
    echo "[ERROR] Neither sha256sum nor shasum is available." >&2
    return 1
  fi
}

build_manifest() {
  local dir="$1"
  local rel hash
  (
    cd "$dir"
    find . -type f | LC_ALL=C sort | while IFS= read -r rel; do
      rel="${rel#./}"
      hash="$(sha256_file "$rel")"
      printf '%s  %s\n' "$hash" "$rel"
    done
  )
}

verify_source() {
  if [[ ! -d "${SOURCE_DIR}" ]]; then
    echo "[ERROR] Source Skill directory not found: ${SOURCE_DIR}" >&2
    return 1
  fi
  local rel full
  for rel in "${REQUIRED_FILES[@]}"; do
    full="${SOURCE_DIR}/${rel}"
    if [[ ! -s "${full}" ]]; then
      echo "[ERROR] Source integrity check failed: missing or empty '${rel}' in ${SOURCE_DIR}" >&2
      return 1
    fi
  done
}

rollback_target() {
  local label="$1"
  local dest_dir="$2"
  local backup_root="$3"

  if [[ ! -d "${backup_root}" ]]; then
    echo "[ERROR] No backup directory found for ${label} at ${backup_root}" >&2
    return 1
  fi

  local latest
  latest="$(find "${backup_root}" -mindepth 1 -maxdepth 1 -type d -name 'backup-*' | LC_ALL=C sort -r | head -n 1)"
  if [[ -z "${latest}" || ! -f "${latest}/SKILL.md" ]]; then
    echo "[ERROR] No valid rollback snapshot found for ${label} in ${backup_root}" >&2
    return 1
  fi

  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[DRY-RUN] Would roll back ${label} (${dest_dir}) from ${latest}"
    return 0
  fi

  local backup_manifest stage_manifest final_manifest
  if ! backup_manifest="$(build_manifest "${latest}")"; then
    echo "[ERROR] Failed computing backup manifest for ${label}" >&2
    return 1
  fi
  local stamp
  stamp="$(date +%Y%m%d-%H%M%S)-$$"
  local staging_dir="${backup_root}/.staging-rollback-${stamp}"
  local prev_backup="${backup_root}/pre-rollback-${stamp}"
  local moved_current=false

  if ! mkdir -p "$(dirname "${dest_dir}")" "${backup_root}"; then
    echo "[ERROR] Failed creating directories for rollback of ${label}" >&2
    return 1
  fi

  if ! cp -R "${latest}" "${staging_dir}"; then
    rm -rf "${staging_dir}"
    echo "[ERROR] Failed copying backup snapshot to staging for ${label}" >&2
    return 1
  fi

  stage_manifest="$(build_manifest "${staging_dir}")"
  if [[ "${stage_manifest}" != "${backup_manifest}" ]]; then
    rm -rf "${staging_dir}"
    echo "[ERROR] Rollback staging SHA-256 verification failed for ${label}" >&2
    return 1
  fi

  if [[ -e "${dest_dir}" ]]; then
    if ! mv "${dest_dir}" "${prev_backup}"; then
      rm -rf "${staging_dir}"
      echo "[ERROR] Failed moving current directory before rollback for ${label}" >&2
      return 1
    fi
    moved_current=true
  fi

  if ! mv "${staging_dir}" "${dest_dir}"; then
    echo "[ERROR] Failed moving staged rollback into ${dest_dir}" >&2
    if [[ "${moved_current}" == "true" && -d "${prev_backup}" ]]; then
      rm -rf "${dest_dir}" || true
      mv "${prev_backup}" "${dest_dir}" || true
      echo "[ROLLBACK] Restored previous state of ${dest_dir}" >&2
    fi
    rm -rf "${staging_dir}" || true
    return 1
  fi

  final_manifest="$(build_manifest "${dest_dir}")"
  if [[ "${final_manifest}" != "${backup_manifest}" ]]; then
    echo "[ERROR] Post-rollback SHA-256 verification failed for ${label}" >&2
    if [[ "${moved_current}" == "true" && -d "${prev_backup}" ]]; then
      rm -rf "${dest_dir}" || true
      mv "${prev_backup}" "${dest_dir}" || true
      echo "[ROLLBACK] Restored previous state of ${dest_dir}" >&2
    fi
    return 1
  fi

  local count
  count="$(printf '%s\n' "${final_manifest}" | grep -c .)"
  echo "[OK] Rolled back ${label} (${dest_dir}) from ${latest} [files=${count}, SHA-256 verified]"
  return 0
}

sync_target() {
  local label="$1"
  local dest_dir="$2"
  local backup_root="$3"
  local source_manifest="$4"
  local source_count="$5"

  local dest_exists=false
  if [[ -d "${dest_dir}" ]]; then
    dest_exists=true
    local dest_manifest
    dest_manifest="$(build_manifest "${dest_dir}")"
    if [[ "${dest_manifest}" == "${source_manifest}" && "${FORCE}" != "true" ]]; then
      echo "[SKIP] ${label} already up to date (${dest_dir}, files=${source_count})"
      return 0
    fi
    if [[ "${dest_manifest}" != "${source_manifest}" ]]; then
      echo "[INFO] ${label} local differences detected in ${dest_dir}; existing copy will be backed up."
    fi
  fi

  local stamp
  stamp="$(date +%Y%m%d-%H%M%S)-$$"
  local backup_dir="${backup_root}/backup-${stamp}"
  local staging_dir="${backup_root}/.staging-${stamp}"

  if [[ "${DRY_RUN}" == "true" ]]; then
    if [[ "${dest_exists}" == "true" ]]; then
      echo "[DRY-RUN] Would stage ${source_count} files, back up ${dest_dir} -> ${backup_dir}, and swap into ${dest_dir}"
    else
      echo "[DRY-RUN] Would stage ${source_count} files and install into ${dest_dir}"
    fi
    return 0
  fi

  if ! mkdir -p "$(dirname "${dest_dir}")" "${backup_root}"; then
    echo "[ERROR] Failed creating target/backup directories for ${label}" >&2
    return 1
  fi

  # 1. Copy into staging directory outside skills/
  if ! cp -R "${SOURCE_DIR}" "${staging_dir}"; then
    rm -rf "${staging_dir}" || true
    echo "[ERROR] Copy to staging failed for ${label}; existing destination untouched." >&2
    return 1
  fi

  # 2. Verify staged file count and per-file SHA-256 before touching live destination
  local stage_manifest stage_count
  stage_manifest="$(build_manifest "${staging_dir}")"
  stage_count="$(printf '%s\n' "${stage_manifest}" | grep -c . || true)"
  if [[ "${stage_count}" != "${source_count}" || "${stage_manifest}" != "${source_manifest}" ]]; then
    rm -rf "${staging_dir}" || true
    echo "[ERROR] Staging SHA-256 verification failed for ${label}; existing destination untouched." >&2
    return 1
  fi

  # 3. Back up existing destination (never rm -rf before swap succeeds)
  local moved_old=false
  if [[ "${dest_exists}" == "true" ]]; then
    if ! mv "${dest_dir}" "${backup_dir}"; then
      rm -rf "${staging_dir}" || true
      echo "[ERROR] Failed backing up existing ${dest_dir}; aborted cleanly." >&2
      return 1
    fi
    moved_old=true
  fi

  # 4. Atomic swap staging -> live destination, with rollback on any error
  if ! mv "${staging_dir}" "${dest_dir}"; then
    echo "[ERROR] Swap into ${dest_dir} failed for ${label}." >&2
    if [[ "${moved_old}" == "true" && -d "${backup_dir}" ]]; then
      rm -rf "${dest_dir}" || true
      mv "${backup_dir}" "${dest_dir}" || true
      echo "[ROLLBACK] Restored previous ${label} directory from ${backup_dir}" >&2
    fi
    rm -rf "${staging_dir}" || true
    return 1
  fi

  # 5. Final SHA-256 verification on live destination
  local final_manifest final_count
  final_manifest="$(build_manifest "${dest_dir}")"
  final_count="$(printf '%s\n' "${final_manifest}" | grep -c . || true)"
  if [[ "${final_count}" != "${source_count}" || "${final_manifest}" != "${source_manifest}" ]]; then
    echo "[ERROR] Post-swap SHA-256 verification failed for ${label}." >&2
    if [[ "${moved_old}" == "true" && -d "${backup_dir}" ]]; then
      rm -rf "${dest_dir}" || true
      mv "${backup_dir}" "${dest_dir}" || true
      echo "[ROLLBACK] Restored previous ${label} directory from ${backup_dir}" >&2
    fi
    return 1
  fi

  local backup_note="backup=none"
  if [[ "${moved_old}" == "true" ]]; then
    backup_note="backup=${backup_dir}"
  fi
  echo "[OK] Synced ${SKILL_NAME} -> ${label} (${dest_dir}) [files=${final_count}, SHA-256 verified, ${backup_note}]"
  return 0
}

JOB_LABELS=()
JOB_DESTS=()
JOB_BACKUPS=()

add_tool_job() {
  local tool="$1"
  local parent_dir dest_dir backup_root
  case "${tool}" in
    antigravity)
      parent_dir="${HOME}/.gemini/config"
      dest_dir="${HOME}/.gemini/config/skills/${SKILL_NAME}"
      backup_root="${HOME}/.gemini/config/.skill-backups/${SKILL_NAME}"
      ;;
    claude)
      parent_dir="${HOME}/.claude"
      dest_dir="${HOME}/.claude/skills/${SKILL_NAME}"
      backup_root="${HOME}/.claude/.skill-backups/${SKILL_NAME}"
      ;;
    codex)
      parent_dir="${HOME}/.codex"
      dest_dir="${HOME}/.codex/skills/${SKILL_NAME}"
      backup_root="${HOME}/.codex/.skill-backups/${SKILL_NAME}"
      ;;
    cursor)
      parent_dir="${HOME}/.cursor"
      dest_dir="${HOME}/.cursor/skills/${SKILL_NAME}"
      backup_root="${HOME}/.cursor/.skill-backups/${SKILL_NAME}"
      ;;
    *)
      echo "[ERROR] Unsupported target tool: ${tool}" >&2
      exit 2
      ;;
  esac

  if [[ -n "${CUSTOM_BACKUP_ROOT}" ]]; then
    backup_root="${CUSTOM_BACKUP_ROOT}/${tool}"
  fi

  if [[ "${SYNC_ALL}" == "true" || ${#TARGETS[@]} -gt 0 || -d "${parent_dir}" ]]; then
    JOB_LABELS+=("${tool}")
    JOB_DESTS+=("${dest_dir}")
    JOB_BACKUPS+=("${backup_root}")
  fi
}

if [[ -n "${CUSTOM_TARGET_DIR}" ]]; then
  JOB_LABELS+=("custom")
  JOB_DESTS+=("${CUSTOM_TARGET_DIR}")
  if [[ -n "${CUSTOM_BACKUP_ROOT}" ]]; then
    JOB_BACKUPS+=("${CUSTOM_BACKUP_ROOT}")
  else
    JOB_BACKUPS+=("$(dirname "${CUSTOM_TARGET_DIR}")/.skill-backups/${SKILL_NAME}")
  fi
elif [[ ${#TARGETS[@]} -gt 0 ]]; then
  for t in "${TARGETS[@]}"; do
    add_tool_job "$t"
  done
else
  for t in antigravity claude codex cursor; do
    add_tool_job "$t"
  done
fi

if [[ ${#JOB_LABELS[@]} -eq 0 ]]; then
  echo "No existing local AI config directories detected. Re-run with --all or --target <tool>."
  exit 0
fi

SOURCE_MANIFEST=""
SOURCE_COUNT=0
if [[ "${ROLLBACK}" != "true" ]]; then
  verify_source
  SOURCE_MANIFEST="$(build_manifest "${SOURCE_DIR}")"
  SOURCE_COUNT="$(printf '%s\n' "${SOURCE_MANIFEST}" | grep -c .)"
fi

FAILURES=0
for idx in "${!JOB_LABELS[@]}"; do
  if [[ "${ROLLBACK}" == "true" ]]; then
    if rollback_target "${JOB_LABELS[$idx]}" "${JOB_DESTS[$idx]}" "${JOB_BACKUPS[$idx]}"; then
      :
    else
      FAILURES=$((FAILURES + 1))
    fi
  else
    if sync_target "${JOB_LABELS[$idx]}" "${JOB_DESTS[$idx]}" "${JOB_BACKUPS[$idx]}" "${SOURCE_MANIFEST}" "${SOURCE_COUNT}"; then
      :
    else
      FAILURES=$((FAILURES + 1))
    fi
  fi
done

if [[ "${FAILURES}" -gt 0 ]]; then
  exit 1
fi
exit 0
