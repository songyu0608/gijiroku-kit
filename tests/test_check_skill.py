"""Run the checker as a CLI against synthetic packages only."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_skill.py"
LINK = "[選択](references/formats.md#用途別の選び方)"
SKILL = f"---\nname: gijiroku\ndescription: テスト用\n---\n{LINK}\n"
FORMATS = (
    "## 用途別の選び方\n\n| 用途 | 形式 |\n| --- | --- |\n"
    + "".join(f"| 例{i} | 第{i}形式 |\n" for i in range(1, 7))
    + "".join(f"\n## 第{i}形式：例{i}\n\n項目\n" for i in range(1, 7))
)


class PackageTest(unittest.TestCase):
    def check(self, skill=SKILL, formats=FORMATS, error=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "skills/gijiroku"
            (root / "references").mkdir(parents=True)
            if skill is not None:
                (root / "SKILL.md").write_text(skill, encoding="utf-8")
            if formats is not None:
                (root / "references/formats.md").write_text(formats, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(CHECKER)], cwd=directory,
                capture_output=True, text=True, timeout=10,
            )
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("OK: skills/gijiroku", result.stdout)
            self.assertEqual(result.stderr, "")
        else:
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.startswith("error: skills/gijiroku/"), result.stderr)
            self.assertIn(error, result.stderr)

    def test_valid(self):
        self.check()
        self.check(
            SKILL.replace("テスト用", "例" * 1024) + "[例](references/formats.md#第1形式例1)\n",
            FORMATS + "[戻る](../SKILL.md)\n~~~\n## 第7形式：例\n~~~\n",
        )

    def test_required_files(self):
        self.check(skill=None, error="SKILL.md")
        self.check(formats=None, error="references/formats.md")

    def test_metadata(self):
        for old, new, message in (
            ("---", "", "delimiters"),
            ("テスト用", "[", "invalid YAML"),
            ("name: gijiroku", "", "invalid name"),
            ("gijiroku", "other", "match directory"),
            ("gijiroku", "Bad_Name", "invalid name"),
            ("gijiroku", "a--b", "invalid name"),
            ("gijiroku", "a" * 65, "invalid name"),
            ("gijiroku", "old\nname: gijiroku", "duplicate"),
            ("description: テスト用", "", "description"),
            ("テスト用", "'   '", "description"),
            ("テスト用", "42", "description"),
            ("テスト用", "例" * 1025, "description"),
        ):
            with self.subTest(message=message, replacement=new[:15]):
                self.check(SKILL.replace(old, new), error=message)

    def test_links(self):
        for absent in ("", f"<!-- {LINK} -->", f"`{LINK}`", f"~~~\n{LINK}\n~~~"):
            with self.subTest(absent=absent):
                self.check(SKILL.replace(LINK, absent), error="missing link")
        self.check(SKILL + "[空]()\n", error="empty link")
        self.check(SKILL.replace("formats.md", "missing.md"), error="missing.md")
        self.check(SKILL.replace("用途別の選び方", "不存在"), error="missing heading")
        self.check(SKILL + "[別](../other.md)\n", error="out-of-package")
        self.check(formats=FORMATS + "[別](bad.md)\n", error="bad.md")

    def test_link_syntax(self):
        for example in ("!" + LINK, "\\" + LINK, f"``{LINK}``"):
            with self.subTest(example=example):
                self.check(SKILL.replace(LINK, example), error="missing link")
        for title in ('"使い方 (例)"', "'選び方'", "(例)"):
            with self.subTest(title=title):
                self.check(SKILL.replace(LINK, LINK[:-1] + " " + title + ")"))
        for valid in (
            SKILL.replace(LINK, "[選択](<references/formats.md#用途別の選び方>)"),
            SKILL + "![例](missing.png) \\[例](missing.md)\n",
            SKILL.replace(LINK, "\\!" + LINK),
            SKILL.replace(LINK, "\\\\" + LINK),
        ):
            with self.subTest(valid=valid):
                self.check(valid)
        self.check(SKILL + '[別](bad.md "タイトル")\n', error="bad.md")

    def test_fences(self):
        prefix = FORMATS.split("## 第6形式")[0]
        for marker, other in (("`", "~"), ("~", "`")):
            start = marker * 4 + "markdown\n"
            end = marker * 5 + "  \n"
            hidden = start + marker * 3 + "\n" + other * 4 + "\n" + marker * 4 + " text\n"
            with self.subTest(marker=marker, case="hidden link"):
                self.check(SKILL.replace(LINK, hidden + LINK + "\n" + end), error="missing link")
            with self.subTest(marker=marker, case="longer close"):
                self.check(SKILL.replace(LINK, start + "[例](missing.md)\n" + end + LINK))
            example = start + "## 第6形式：例6\n"
            with self.subTest(marker=marker, case="hidden heading"):
                self.check(formats=prefix + example + end, error="template headings")
            with self.subTest(marker=marker, case="unclosed"):
                self.check(formats=prefix + example, error="template headings")

    def test_selection_table_structure(self):
        for old, new in (
            ("| 用途 | 形式 |\n", ""),
            ("| --- | --- |\n", ""),
            ("| --- | --- |", "| --- | x |"),
            ("| --- | --- |", "- | -"),
            ("| 用途 | 形式 |", "> 用途 | 形式 |"),
            ("| 例6 |", "    | 例6 |"),
            ("| --- | --- |", "| --- | --- | --- |"),
            ("| 例6 |", "\n| 例6 |"),
            ("| 例6 |", "本文\n| 例6 |"),
            ("第6形式 |", "第6形式 |\n| 追加 | 第5形式"),
            ("第6形式 |", "第6形式 |\n| 追加 | 第7形式 | 余分 |"),
        ):
            with self.subTest(old=old, new=new):
                self.check(formats=FORMATS.replace(old, new), error="selection table")
        aligned = FORMATS.replace("| --- | --- |", "| :--- | ---: |")
        with self.subTest(case="alignment and escaped pipe"):
            self.check(formats=aligned.replace("| 例6 | 第6形式 |", r"例6\|補足 | 第6形式"))
        with self.subTest(case="trailing spaces"):
            self.check(formats=FORMATS.replace("選び方\n", "選び方  \n"))

    def test_six_formats(self):
        with self.subTest(case="inline code in heading"):
            self.check(formats=FORMATS.replace("第6形式：例6", "第6形式：`例6`"))
        self.check(formats=FORMATS.replace("第6形式 |", "第5形式 |"), error="selection table")
        self.check(formats=FORMATS.replace("第6形式：", "第5形式："), error="template headings")
        self.check(formats=FORMATS + "## 第7形式：例\n", error="template headings")
        self.check(
            formats=FORMATS.split("## 第6形式")[0] + "~~~\n## 第6形式：例\n~~~\n",
            error="template headings",
        )


if __name__ == "__main__":
    unittest.main()
