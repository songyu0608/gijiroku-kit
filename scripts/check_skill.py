"""gijiroku のパッケージ構成を静的に検査する（Python 3.10+ と PyYAML 6）。

リポジトリ直下で実行する。
    python3 scripts/check_skill.py
    python3 tests/test_check_skill.py -v

対象は必須メタデータと現行の Markdown 記法。議事録の内容やモデルの挙動は評価しない。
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


def check_links(documents):
    # Check inline links and simple heading fragments, without fetching URLs.
    package = ROOT.resolve()
    has_guide = False
    for source, text in documents.items():
        for link in re.findall(r"\[[^\]\n]*\]\(([^)\n]*)\)", text):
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


def check_formats(text):
    sections = re.split(r"^##[ \t]+", text, flags=re.M)[1:]
    guides = [s for s in sections if s.split("\n", 1)[0] == GUIDE]
    if len(guides) != 1:
        raise ValueError(f"{FORMATS}: expected one section named {GUIDE}")
    rows = re.findall(r"^\|[^|\n]+\|[ \t]*第([0-9]+)形式[ \t]*\|[ \t]*$", guides[0], re.M)
    templates = re.findall(r"^##[ \t]+第([0-9]+)形式：[ \t]*\S", text, re.M)
    for label, numbers in (("selection table", rows), ("template headings", templates)):
        if sorted(numbers) != list("123456"):
            raise ValueError(f"{FORMATS}: {label} must contain formats 1–6 once each, got {numbers}")


def without_examples(text):
    # Links and headings in fenced examples, comments or inline code do not count.
    text = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$", "", text)
    return re.sub(r"(?s)<!--.*?-->|`[^`\n]*`", "", text)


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
