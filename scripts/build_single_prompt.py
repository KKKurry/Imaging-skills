#!/usr/bin/env python3
"""Build prompts/system-prompt.md and prompts/compact-prompt.md from the modular Skill
and validate frontmatter, relative links, privacy, and optional git commit emails.

Single Source of Truth:
  skills/medical-imaging-fellow-editor-reviewer/SKILL.md
  skills/medical-imaging-fellow-editor-reviewer/references/*.md

Usage:
  python3 scripts/build_single_prompt.py
  python3 scripts/build_single_prompt.py --check
  python3 scripts/build_single_prompt.py --check --require-pyyaml --check-git-emails
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - fallback tested explicitly
    yaml = None

ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "medical-imaging-fellow-editor-reviewer"
SKILL_DIR = ROOT / "skills" / SKILL_NAME
SKILL_MD = SKILL_DIR / "SKILL.md"
REF_DIR = SKILL_DIR / "references"
OUTPUT_FULL = ROOT / "prompts" / "system-prompt.md"
OUTPUT_COMPACT = ROOT / "prompts" / "compact-prompt.md"
COMPACT_MAX_CHARS = 7500

ORDERED_MODULES = [
    ("01-modes-and-revision.md", "01 模式、长稿与返修"),
    ("02-algorithms-and-stats.md", "02 算法与统计"),
    ("03-thoracic-lung-cancer.md", "03 胸部影像与肺癌"),
    ("04-review-articles.md", "04 综述"),
    ("05-figures-and-compliance.md", "05 图表与合规"),
]

PRIVATE_PATH_PATTERNS = [
    re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+"),
    re.compile(r"(?<![A-Za-z0-9_])/Users/[^/\s]+"),
    re.compile(r"(?<![A-Za-z0-9_])/home/[^/\s]+"),
]


def read_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def atomic_write_utf8(path: Path, content: str) -> None:
    """Write UTF-8 LF text atomically via a temporary file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".md", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(str(tmp_path), str(path))
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def _parse_yaml_frontmatter_fallback(fm_text: str) -> Dict[str, str]:
    """Strict zero-dependency YAML frontmatter parser for simple Skill metadata.

    Supports top-level `key: scalar`, quoted scalars, and block scalars (`>`, `>-`, `|`, `|-`).
    Rejects malformed syntax such as unclosed brackets/braces/quotes, tabs, or duplicate keys.
    """
    lines = fm_text.splitlines()
    data: Dict[str, str] = {}
    i = 0
    n = len(lines)

    while i < n:
        raw = lines[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        if "\t" in raw:
            raise ValueError(f"Tab character is not allowed in YAML frontmatter (line {i + 1}).")
        if raw.startswith(" "):
            raise ValueError(f"Unexpected indentation in YAML frontmatter (line {i + 1}): {raw!r}")

        kv = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s+(.*)|\s*)$", raw)
        if not kv:
            raise ValueError(f"Invalid YAML mapping line {i + 1}: {raw!r}")

        key = kv.group(1)
        val = (kv.group(2) or "").strip()
        if key in data:
            raise ValueError(f"Duplicate YAML key '{key}' in frontmatter.")

        if val in {">", ">-", ">+", "|", "|-", "|+"}:
            i += 1
            block_lines: List[str] = []
            block_indent: Optional[int] = None
            while i < n:
                nxt = lines[i]
                if not nxt.strip():
                    block_lines.append("")
                    i += 1
                    continue
                if "\t" in nxt:
                    raise ValueError(f"Tab character inside YAML block scalar (line {i + 1}).")
                indent = len(nxt) - len(nxt.lstrip(" "))
                if indent == 0:
                    break
                if block_indent is None:
                    block_indent = indent
                if indent < block_indent:
                    raise ValueError(
                        f"Inconsistent indentation inside YAML block scalar for '{key}' (line {i + 1})."
                    )
                block_lines.append(nxt[block_indent:])
                i += 1

            while block_lines and block_lines[-1] == "":
                block_lines.pop()
            if not block_lines:
                raise ValueError(f"Empty YAML block scalar for key '{key}'.")
            if val.startswith(">"):
                data[key] = " ".join(line.strip() for line in block_lines if line.strip())
            else:
                data[key] = "\n".join(block_lines)
            continue

        if not val:
            raise ValueError(f"Empty YAML value for key '{key}' (line {i + 1}).")

        # Reject flow collections / YAML syntax indicators in plain scalar values.
        if val[0] in {"[", "{", "]", "}", "*", "&", "!", "%", "@", "`"}:
            raise ValueError(f"Unsupported or malformed YAML value for '{key}': {val!r}")

        if val[0] in {'"', "'"}:
            quote = val[0]
            if len(val) < 2 or val[-1] != quote:
                raise ValueError(f"Unclosed {quote}-quoted YAML string for '{key}': {val!r}")
            data[key] = val[1:-1]
        else:
            if ": " in val or val.endswith(":"):
                raise ValueError(
                    f"Unquoted colon in YAML plain scalar for '{key}'; wrap in quotes or block scalar: {val!r}"
                )
            data[key] = val

        i += 1

    return data


def parse_and_validate_frontmatter(
    text: str, *, require_pyyaml: bool = False, use_fallback: bool = False
) -> Tuple[Dict[str, object], str]:
    match = re.match(r"\A---\n(.*?)\n---\n+", text, flags=re.DOTALL)
    if not match:
        raise ValueError("SKILL.md is missing valid YAML frontmatter delimited by '---'.")

    fm_text = match.group(1)
    if require_pyyaml and yaml is None:
        raise RuntimeError("--require-pyyaml was set, but PyYAML is not installed.")

    if yaml is not None and not use_fallback:
        try:
            parsed = yaml.safe_load(fm_text)
        except Exception as exc:
            raise ValueError(f"Invalid YAML frontmatter: {exc}") from exc
    else:
        parsed = _parse_yaml_frontmatter_fallback(fm_text)

    if not isinstance(parsed, dict):
        raise ValueError("YAML frontmatter must parse to a key-value mapping.")

    name = parsed.get("name")
    description = parsed.get("description")

    if not isinstance(name, str) or not re.match(r"^[a-z0-9-]+$", name):
        raise ValueError(f"Frontmatter 'name' must be a lowercase hyphenated string, got: {name!r}")
    if name != SKILL_NAME:
        raise ValueError(f"Frontmatter name '{name}' does not match directory '{SKILL_NAME}'.")
    if not isinstance(description, str) or len(description.strip()) < 20:
        raise ValueError("Frontmatter 'description' must be a descriptive string (>= 20 chars).")

    return parsed, text[match.end():]


def validate_relative_links(md_path: Path, text: str, repo_root: Path) -> List[str]:
    errors: List[str] = []
    for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
        target = match.group(1).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        resolved = (md_path.parent / target.split("#")[0]).resolve()
        if not resolved.exists():
            errors.append(f"Broken relative link in {md_path.relative_to(repo_root)}: {target}")
    return errors


def demote_headings(markdown_text: str, delta: int = 1) -> str:
    out_lines: List[str] = []
    in_fence = False
    fence_marker = ""
    for line in markdown_text.splitlines():
        fence_match = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker:
                in_fence = False
                fence_marker = ""
            out_lines.append(line)
            continue

        if not in_fence:
            heading_match = re.match(r"^(#{1,6})(\s+.*)$", line)
            if heading_match:
                hashes, rest = heading_match.groups()
                new_level = min(6, len(hashes) + delta)
                out_lines.append("#" * new_level + rest)
                continue
        out_lines.append(line)
    return "\n".join(out_lines)


def rewrite_module_links_for_single_file(text: str) -> str:
    label_map = {filename: title for filename, title in ORDERED_MODULES}

    def repl(match: re.Match) -> str:
        target = match.group(1).strip()
        basename = Path(target).name
        if basename in label_map:
            return f"《{label_map[basename]}》"
        return match.group(0)

    return re.sub(r"\[[^\]]+\]\((\./(?:references/)?[0-9]{2}-[a-z-]+\.md)\)", repl, text)


def _first_clause(text: str, *, max_sentences: int = 1) -> str:
    """Return concise leading sentence(s) cleanly without empty colons or broken enumerations."""
    cleaned = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", text).strip()
    cleaned = re.sub(r"（(?:参见|例如|如)[^）]*）", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)

    if max_sentences == 2:
        parts = [p for p in cleaned.split("。") if p.strip()]
        if len(parts) >= 2:
            return parts[0] + "。" + parts[1] + "。"

    period_idx = cleaned.find("。")
    semi_idx = cleaned.find("；")
    if period_idx != -1 and (
        semi_idx == -1 or period_idx < semi_idx or "①" in cleaned[:period_idx]
    ):
        return cleaned[: period_idx + 1]
    if semi_idx != -1:
        return cleaned[:semi_idx] + "。"
    return cleaned


def extract_compact_module_summary(title: str, mod_clean: str) -> str:
    """Derive a concise, complete-sentence digest of a reference module from its source."""
    lines_out = [f"### {title}"]
    for raw in mod_clean.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("|") or line.startswith("---"):
            continue
        bullet = re.match(r"^(?:-\s+|\d+\.\s+)(.+)$", line)
        if bullet:
            item = bullet.group(1).strip()
            # Keep high-signal labeled bullets (`**Label**：body`) with non-empty bodies.
            if item.startswith("**") and ("：" in item or ":" in item) and not item.endswith(("：", ":")):
                lines_out.append(f"- {_first_clause(item)}")
        elif line.startswith("> **配准形变公式"):
            lines_out.append(f"- {_first_clause(line[2:].strip(), max_sentences=2)}")
    return "\n".join(lines_out)


def scan_private_paths(repo_root: Path) -> List[str]:
    errors: List[str] = []
    self_path = Path(__file__).resolve()
    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue
        if ".git" in path.parts or "tests" in path.parts or path.resolve() == self_path:
            continue
        if path.suffix.lower() not in {".md", ".yml", ".yaml", ".ps1", ".sh", ".py", ".txt"}:
            continue
        content = read_utf8(path)
        for pat in PRIVATE_PATH_PATTERNS:
            for hit in pat.finditer(content):
                errors.append(
                    f"Potential private local path in {path.relative_to(repo_root)}: {hit.group(0)}"
                )
    return errors


GITHUB_WEB_FLOW_COMMITTER_EMAIL = "noreply@github.com"


def check_git_commit_emails(repo_root: Path, allowed_emails: Sequence[str] = ()) -> List[str]:
    """Ensure git commit history does not expose non-noreply personal email addresses.

    - Authors must use `@users.noreply.github.com` (unless explicitly allowlisted).
    - Committers may use `@users.noreply.github.com` or GitHub's official web-flow
      committer address `noreply@github.com` (exact match).
    """
    if not (repo_root / ".git").exists():
        return []
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "log", "--format=%H\t%ae\t%ce"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        # Empty repo with no commits yet is fine.
        if "does not have any commits yet" in proc.stderr:
            return []
        return [f"Unable to inspect git history emails: {proc.stderr.strip()}"]

    allowed = {e.lower() for e in allowed_emails}
    errors: List[str] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        commit_sha, author_email, committer_email = parts
        for role, email in (("author", author_email), ("committer", committer_email)):
            low = email.strip().lower()
            if low in allowed:
                continue
            if low.endswith("@users.noreply.github.com"):
                continue
            if role == "committer" and low == GITHUB_WEB_FLOW_COMMITTER_EMAIL:
                continue
            errors.append(
                f"Non-noreply {role} email in commit {commit_sha[:7]}: {email} "
                "(use GitHub noreply email before publishing)"
            )
    return errors


def compile_prompts(
    repo_root: Path = ROOT,
    *,
    require_pyyaml: bool = False,
    use_fallback: bool = False,
) -> Tuple[str, str, List[str]]:
    errors: List[str] = []
    skill_dir = repo_root / "skills" / SKILL_NAME
    skill_md = skill_dir / "SKILL.md"
    ref_dir = skill_dir / "references"

    if not skill_md.exists():
        return "", "", [f"Missing {skill_md}"]

    skill_raw = read_utf8(skill_md)
    errors.extend(validate_relative_links(skill_md, skill_raw, repo_root))

    try:
        _, skill_body_raw = parse_and_validate_frontmatter(
            skill_raw, require_pyyaml=require_pyyaml, use_fallback=use_fallback
        )
    except (ValueError, RuntimeError) as exc:
        errors.append(str(exc))
        skill_body_raw = ""

    skill_body = rewrite_module_links_for_single_file(skill_body_raw.strip())
    skill_body_full = skill_body.replace(
        "执行前按以下触发条件读取对应参考文件（多条件同时命中时并行读取，避免漏读）：",
        "执行前按以下触发条件对照下文对应章节（多条件同时命中时组合执行，避免漏项）：",
    )

    full_sections = [
        "<!-- AUTO-GENERATED FILE. DO NOT EDIT DIRECTLY. -->",
        "<!-- Edit skills/medical-imaging-fellow-editor-reviewer/ and run: python3 scripts/build_single_prompt.py -->",
        "",
        skill_body_full,
    ]

    compact_skill_body = re.sub(
        r"\n### 按任务条件加载对应子模块\n.*?\n---\n",
        "\n---\n",
        skill_body,
        flags=re.DOTALL,
    )
    compact_sections = [
        "<!-- AUTO-GENERATED COMPACT PROMPT (<= 7,500 chars). DO NOT EDIT DIRECTLY. -->",
        "<!-- Source: skills/medical-imaging-fellow-editor-reviewer/ -->",
        "",
        compact_skill_body,
        "",
        "---",
        "",
        "## 专业模块速查摘要（源自 01–05 模块）",
    ]

    for filename, expected_title in ORDERED_MODULES:
        mod_path = ref_dir / filename
        if not mod_path.exists():
            errors.append(f"Missing expected reference module: {mod_path.relative_to(repo_root)}")
            continue
        mod_raw = read_utf8(mod_path).strip()
        if not mod_raw:
            errors.append(f"Empty reference module: {mod_path.relative_to(repo_root)}")
            continue
        errors.extend(validate_relative_links(mod_path, mod_raw, repo_root))
        mod_clean = rewrite_module_links_for_single_file(mod_raw)
        mod_demoted = demote_headings(mod_clean, delta=1)
        if not mod_demoted.startswith(f"## {expected_title}"):
            errors.append(f"Module {filename} first heading should be '# {expected_title}'.")

        full_sections.extend(["", "---", "", mod_demoted])
        compact_sections.extend(["", extract_compact_module_summary(expected_title, mod_clean)])

    full_compiled = "\n".join(full_sections).rstrip() + "\n"
    compact_compiled = "\n".join(compact_sections).rstrip() + "\n"

    if len(compact_compiled) > COMPACT_MAX_CHARS:
        errors.append(
            f"Generated compact prompt exceeds {COMPACT_MAX_CHARS} chars ({len(compact_compiled)} chars)."
        )

    return full_compiled, compact_compiled, errors


def run(argv: Optional[Sequence[str]] = None, repo_root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(
        description="Build and validate full/compact system prompts from the modular Skill."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate without writing files; verify prompts/*.md are in sync.",
    )
    parser.add_argument(
        "--require-pyyaml",
        action="store_true",
        help="Fail if PyYAML is not available (recommended in CI).",
    )
    parser.add_argument(
        "--check-git-emails",
        action="store_true",
        help="Verify git commit history only uses GitHub noreply emails.",
    )
    parser.add_argument(
        "--allow-email",
        action="append",
        default=[],
        help="Explicitly allow a public commit email when using --check-git-emails.",
    )
    args = parser.parse_args(argv)

    full_compiled, compact_compiled, errors = compile_prompts(
        repo_root=repo_root, require_pyyaml=args.require_pyyaml
    )
    errors.extend(scan_private_paths(repo_root))

    if args.check_git_emails:
        errors.extend(check_git_commit_emails(repo_root, allowed_emails=args.allow_email))

    output_full = repo_root / "prompts" / "system-prompt.md"
    output_compact = repo_root / "prompts" / "compact-prompt.md"

    if args.check:
        for out_path, expected in ((output_full, full_compiled), (output_compact, compact_compiled)):
            if not out_path.exists():
                errors.append(f"Missing generated file: {out_path.relative_to(repo_root)}")
            elif not errors:
                existing = read_utf8(out_path)
                if existing != expected:
                    errors.append(
                        f"{out_path.relative_to(repo_root)} is out of sync with modular Skill. "
                        "Run: python3 scripts/build_single_prompt.py"
                    )

    # Strictly fail BEFORE writing any output files.
    if errors:
        print("Validation failed (no files were written):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if not args.check:
        atomic_write_utf8(output_full, full_compiled)
        atomic_write_utf8(output_compact, compact_compiled)
        print(
            f"Wrote {output_full.relative_to(repo_root)} "
            f"({len(full_compiled.splitlines())} lines, {len(full_compiled)} chars)"
        )
        print(
            f"Wrote {output_compact.relative_to(repo_root)} "
            f"({len(compact_compiled.splitlines())} lines, {len(compact_compiled)} chars)"
        )

    parser_mode = "PyYAML" if yaml is not None else "strict-fallback"
    print(f"All validations passed (YAML={parser_mode}, links, modules, privacy, sync).")
    return 0


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
