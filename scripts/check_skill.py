"""gijiroku のパッケージ構成を静的に検査する（Python 3.10+ と PyYAML 6）。

リポジトリ直下で実行する。
    python3 scripts/check_skill.py
    python3 tests/test_check_skill.py -v

検査する Markdown は次の範囲に限る。
- 行頭の ## 見出しと、「用途別の選び方」内の連続した 2 列の表を 1 つ。
  見出し行と区切り行を必須とし、表は空行または節末まで。第 2 列は「第N形式」。
  外側のパイプは省略可。リストや引用と紛らわしい行は先頭にパイプを付ける。
- 1 行のインラインリンク。宛先は空白・丸括弧を含まない文字列か <...>。
  任意のタイトルは二重引用符・単一引用符・丸括弧で囲む。画像は対象外。
- トップレベルのバッククォート・チルダのフェンス、同一行のコードスパン、
  HTML コメント内の例は数えない。

参照リンク、入れ子の構文、複雑な見出し ID、Markdown 全般の妥当性は対象外。
議事録の内容やモデルの挙動は評価しない。
"""

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml


ROOT = Path("skills/gijiroku")
SKILL = ROOT / "SKILL.md"
FORMATS = ROOT / "references/formats.md"
GUIDE = "用途別の選び方"


def read_document(path):
    if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
        raise ValueError(f"{path}: expected a regular file in the package")
    return path.read_text(encoding="utf-8")


def check_metadata(text):
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError(f"{SKILL}: missing YAML front matter delimiters")
    end = lines.index("---", 1)
    try:
        # Inspect top-level nodes so duplicate keys cannot silently overwrite values.
        mapping = yaml.compose("\n".join(lines[1:end]), Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        raise ValueError(f"{SKILL}: invalid YAML front matter") from None
    if not isinstance(mapping, yaml.MappingNode):
        raise ValueError(f"{SKILL}: expected a YAML mapping")
    fields = {}
    for key, value in mapping.value:
        if not isinstance(key, yaml.ScalarNode) or key.value in fields:
            raise ValueError(f"{SKILL}: invalid or duplicate front matter key")
        is_text = isinstance(value, yaml.ScalarNode) and value.tag == "tag:yaml.org,2002:str"
        fields[key.value] = value.value if is_text else None

    name = fields.get("name")
    if not name or len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        raise ValueError(f"{SKILL}: invalid name (1–64 lowercase letters, digits or single hyphens)")
    if name != ROOT.name:
        raise ValueError(f"{SKILL}: name must match directory {ROOT.name}")
    description = fields.get("description")
    if not description or not description.strip() or len(description) > 1024:
        raise ValueError(f"{SKILL}: description must be a nonblank string of 1–1024 characters")
    return "\n".join(lines[end + 1:])


INLINE_LINK = re.compile(
    r"\[[^\[\]\n]*\]\([ \t]*"
    r"(?:<(?P<angle>[^<>\n]*)>|(?P<plain>[^<>()\s]*))"
    r"""(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*\)"""
)


def escaped(text, pos):
    # Only an odd number of preceding backslashes escapes a punctuation mark.
    start = pos
    while start and text[start - 1] == "\\":
        start -= 1
    return (pos - start) % 2 == 1


def link_destinations(text):
    for match in INLINE_LINK.finditer(text):
        pos = match.start()
        if escaped(text, pos):
            continue
        if pos and text[pos - 1] == "!" and not escaped(text, pos - 1):
            continue
        yield match["plain"] if match["plain"] is not None else match["angle"]


def check_links(documents):
    # Check inline links and simple heading fragments, without fetching URLs.
    package = ROOT.resolve()
    has_guide = False
    for source, text in documents.items():
        for link in link_destinations(text):
            if not link.strip():
                raise ValueError(f"{source}: empty link")
            url = urlsplit(link.strip())
            if url.scheme or url.netloc:
                continue
            path = Path(unquote(url.path))
            dest = (source.parent / path if url.path else source).resolve()
            if path.is_absolute() or not dest.is_relative_to(package) or not dest.is_file():
                raise ValueError(f"{source}: broken or out-of-package link {link!r}")
            target = ROOT / dest.relative_to(package)
            fragment = unquote(url.fragment)
            if fragment and target in documents:
                headings = re.findall(r"^#{1,6}[ \t]+(.+)$", documents[target], re.M)
                anchors = {
                    re.sub(r"[^\w -]", "", h.strip().lower()).replace(" ", "-") for h in headings
                }
                if fragment not in anchors:
                    raise ValueError(f"{source}: missing heading for {link!r}")
            if source == SKILL and target == FORMATS and fragment == GUIDE:
                has_guide = True
    if not has_guide:
        raise ValueError(f"{SKILL}: missing link to references/formats.md#{GUIDE}")


def table_cells(line):
    if re.match(r"^(?: {4}| {0,3}\t)", line):
        return []
    # Without a leading pipe these markers can start a different block.
    if re.match(r"^ {0,3}(?:>|(?:#{1,6}|[-+*]|[0-9]{1,9}[.)])[ \t])", line):
        return []
    cells = re.split(r"(?<!\\)\|", line.strip(" \t"))
    if len(cells) < 2:
        return []
    if not cells[0]:
        cells.pop(0)
    if not cells[-1]:
        cells.pop()
    return [cell.strip() for cell in cells]


def selection_numbers(guide):
    # Locate the table first. Detached rows elsewhere in the section cannot fill gaps.
    lines = guide.splitlines()[1:]
    separators = []
    for i, line in enumerate(lines):
        cells = table_cells(line)
        if len(cells) == 2 and all(re.fullmatch(r":?-+:?", c) for c in cells):
            separators.append(i)
    if len(separators) != 1 or separators[0] == 0:
        raise ValueError(f"{FORMATS}: expected one selection table with a two-column delimiter")
    sep = separators[0]
    header = table_cells(lines[sep - 1])
    if len(header) != 2 or not all(header):
        raise ValueError(f"{FORMATS}: expected a two-column selection table header")

    numbers = []
    for row, line in enumerate(lines[sep + 1:], 1):
        if not line.strip():
            break
        cells = table_cells(line)
        if len(cells) != 2 or not all(cells):
            raise ValueError(f"{FORMATS}: expected two cells in selection table row {row}")
        match = re.fullmatch(r"第([0-9]+)形式", cells[1])
        if not match:
            raise ValueError(f"{FORMATS}: expected 第N形式 in selection table row {row}")
        numbers.append(match[1])
    return numbers


def check_formats(text):
    sections = re.split(r"^##[ \t]+", text, flags=re.M)[1:]
    guides = [s for s in sections if s.split("\n", 1)[0].strip() == GUIDE]
    if len(guides) != 1:
        raise ValueError(f"{FORMATS}: expected one section named {GUIDE}")
    rows = selection_numbers(guides[0])
    templates = re.findall(r"^##[ \t]+第([0-9]+)形式：[ \t]*\S", text, re.M)
    for label, numbers in (("selection table", rows), ("template headings", templates)):
        if sorted(numbers) != list("123456"):
            raise ValueError(f"{FORMATS}: {label} must contain formats 1–6 once each, got {numbers}")


def without_examples(text):
    lines = []
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            # Same character, at least as long as the opener, then only whitespace.
            if marker and marker[1].startswith(fence) and not marker[2].strip(" \t"):
                fence = None
            continue
        if marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            lines.append("")  # Keep table rows on opposite sides of a block separate.
        else:
            lines.append(line)
    text = re.sub(r"(?s)<!--.*?-->", "", "\n".join(lines))
    # Keep a placeholder so an inline code span cannot expose a heading or erase its title.
    return re.sub(r"(?<!`)(`+)(?!`)[^\n]*?(?<!`)\1(?!`)", "…", text)


def main():
    try:
        skill = without_examples(check_metadata(read_document(SKILL)))
        formats = without_examples(read_document(FORMATS))
        check_links({SKILL: skill, FORMATS: formats})
        check_formats(formats)
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"OK: {ROOT} (metadata, links, 6 formats)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
