import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_single_prompt as bsp  # noqa: E402


def copy_repo_subset(dest: Path) -> None:
    shutil.copytree(REPO_ROOT / "skills", dest / "skills")
    shutil.copytree(REPO_ROOT / "prompts", dest / "prompts")
    shutil.copy2(REPO_ROOT / "README.md", dest / "README.md")


class TestBuildAndValidation(unittest.TestCase):
    def test_current_repo_passes_check(self) -> None:
        buf_out, buf_err = io.StringIO(), io.StringIO()
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            rc = bsp.run(["--check"], repo_root=REPO_ROOT)
        self.assertEqual(rc, 0, f"Unexpected errors: {buf_err.getvalue()}")
        compact = (REPO_ROOT / "prompts" / "compact-prompt.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(compact), bsp.COMPACT_MAX_CHARS)

    def test_malformed_yaml_brackets_fails_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_repo_subset(root)
            sentinel = "SENTINEL_UNTOUCHED\n"
            (root / "prompts" / "system-prompt.md").write_text(sentinel, encoding="utf-8")

            skill_md = root / "skills" / bsp.SKILL_NAME / "SKILL.md"
            skill_md.write_text(
                "---\nname: medical-imaging-fellow-editor-reviewer\ndescription: [\n---\n\n# Body\n",
                encoding="utf-8",
            )

            buf_out, buf_err = io.StringIO(), io.StringIO()
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                rc = bsp.run([], repo_root=root)

            self.assertEqual(rc, 1)
            self.assertIn("YAML", buf_err.getvalue())
            # Must NOT overwrite output when validation fails.
            self.assertEqual(
                (root / "prompts" / "system-prompt.md").read_text(encoding="utf-8"),
                sentinel,
            )

    def test_fallback_parser_rejects_bad_yaml_variants(self) -> None:
        bad_cases = [
            "---\nname: medical-imaging-fellow-editor-reviewer\ndescription: [\n---\n\n# Body\n",
            "---\nname: medical-imaging-fellow-editor-reviewer\ndescription: \"unclosed quote\n---\n\n# Body\n",
            "---\nname: medical-imaging-fellow-editor-reviewer\nname: medical-imaging-fellow-editor-reviewer\ndescription: valid long enough description text here\n---\n\n# Body\n",
            "---\nname: wrong-name\ndescription: valid long enough description text here\n---\n\n# Body\n",
        ]
        for raw in bad_cases:
            with self.assertRaises(ValueError, msg=f"Should reject: {raw!r}"):
                bsp.parse_and_validate_frontmatter(raw, use_fallback=True)

    def test_broken_relative_link_fails_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_repo_subset(root)
            sentinel = "SENTINEL_LINK_CHECK\n"
            (root / "prompts" / "system-prompt.md").write_text(sentinel, encoding="utf-8")

            mod1 = root / "skills" / bsp.SKILL_NAME / "references" / "01-modes-and-revision.md"
            mod1.write_text(
                mod1.read_text(encoding="utf-8") + "\nSee [missing](./does-not-exist.md).\n",
                encoding="utf-8",
            )

            buf_out, buf_err = io.StringIO(), io.StringIO()
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                rc = bsp.run([], repo_root=root)

            self.assertEqual(rc, 1)
            self.assertIn("Broken relative link", buf_err.getvalue())
            self.assertEqual(
                (root / "prompts" / "system-prompt.md").read_text(encoding="utf-8"),
                sentinel,
            )

    def test_private_local_path_fails_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_repo_subset(root)
            sentinel = "SENTINEL_PRIVACY\n"
            (root / "prompts" / "system-prompt.md").write_text(sentinel, encoding="utf-8")

            readme = root / "README.md"
            readme.write_text(
                readme.read_text(encoding="utf-8") + "\nLeaked path: C:\\Users\\alice\\draft.docx\n",
                encoding="utf-8",
            )

            buf_out, buf_err = io.StringIO(), io.StringIO()
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                rc = bsp.run([], repo_root=root)

            self.assertEqual(rc, 1)
            self.assertIn("Potential private local path", buf_err.getvalue())
            self.assertEqual(
                (root / "prompts" / "system-prompt.md").read_text(encoding="utf-8"),
                sentinel,
            )

    def test_git_commit_email_audit(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("git is not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "-C", str(root), "init"], check=True, capture_output=True)
            (root / "a.txt").write_text("hello\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "a.txt"], check=True, capture_output=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "-c",
                    "user.name=Tester",
                    "-c",
                    "user.email=private@example.com",
                    "commit",
                    "-m",
                    "test personal email",
                ],
                check=True,
                capture_output=True,
            )
            errs = bsp.check_git_commit_emails(root)
            self.assertTrue(any("private@example.com" in e for e in errs))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "-C", str(root), "init"], check=True, capture_output=True)
            (root / "a.txt").write_text("hello\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "a.txt"], check=True, capture_output=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "-c",
                    "user.name=Tester",
                    "-c",
                    "user.email=123456+tester@users.noreply.github.com",
                    "commit",
                    "-m",
                    "test noreply email",
                ],
                check=True,
                capture_output=True,
            )
            errs = bsp.check_git_commit_emails(root)
            self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
