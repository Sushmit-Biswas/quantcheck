#!/usr/bin/env python3
"""Validate the QuantCheck Second Brain vault (`brain/`) and ADRs (`docs/adr/`).

Checks:
  1. `brain/index.md` and `brain/log.md` exist with required `type`.
  2. Every Markdown note in `brain/` (excluding `.obsidian`, `.trash`, `_templates`)
     has valid YAML frontmatter with required fields:
     `title`, `type`, `author`, `created` (YYYY-MM-DD), and `tags` (list).
  3. Every `[[wikilink]]` and local relative Markdown link in `brain/` notes and
     non-template ADRs resolves to an existing file (ignoring code blocks / inline code).
  4. Every ADR in `docs/adr/` (except `0000-template.md`) cites at least one existing
     note under `brain/`.
"""

from __future__ import annotations

import datetime as _dt
import re
import sys
from pathlib import Path
from urllib.parse import unquote

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - stdlib fallback if PyYAML is absent
    yaml = None

REPO_ROOT = Path(__file__).resolve().parent.parent
BRAIN_DIR = REPO_ROOT / "brain"
ADR_DIR = REPO_ROOT / "docs" / "adr"

SKIP_DIRS = {".obsidian", ".trash", "_templates"}
NOTE_TYPES = {
    "index",
    "log",
    "project",
    "area",
    "resource",
    "research",
    "ai-session",
    "review",
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
FENCED_CODE_RE = re.compile(r"^(```|~~~).*?^\1[^\n]*", re.MULTILINE | re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
WIKILINK_RE = re.compile(r"!?\[\[([^\]]+)\]\]")
MD_LINK_RE = re.compile(r'!?\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
URI_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _strip_quotes(val: str) -> str:
    val = val.strip()
    if (len(val) >= 2) and (
        (val.startswith('"') and val.endswith('"'))
        or (val.startswith("'") and val.endswith("'"))
    ):
        return val[1:-1]
    return val


def _fallback_parse_yaml_mapping(raw: str) -> dict[str, object]:
    """Minimal YAML mapping parser for simple frontmatter when PyYAML is unavailable."""
    data: dict[str, object] = {}
    lines = raw.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if ":" not in line or line.startswith((" ", "\t", "-")):
            i += 1
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        rest_no_comment = rest.split(" #", 1)[0].strip()
        if rest_no_comment.startswith("[") and rest_no_comment.endswith("]"):
            inner = rest_no_comment[1:-1].strip()
            items = [_strip_quotes(x) for x in inner.split(",") if x.strip()] if inner else []
            data[key] = items
        elif rest_no_comment == "":
            items_list: list[str] = []
            j = i + 1
            while j < len(lines) and (lines[j].startswith("  ") or lines[j].startswith("- ")):
                sub = lines[j].strip()
                if sub.startswith("- "):
                    items_list.append(_strip_quotes(sub[2:]))
                j += 1
            data[key] = items_list if items_list else ""
            i = j - 1
        else:
            data[key] = _strip_quotes(rest_no_comment)
        i += 1
    return data


def read_frontmatter(file_path: Path) -> tuple[dict[str, object] | None, str, str | None]:
    text = file_path.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(text)
    if not match:
        return None, text, "missing YAML frontmatter"

    raw_yaml = match.group(1)
    body = text[match.end() :]
    try:
        if yaml is not None:
            parsed = yaml.safe_load(raw_yaml)
            if parsed is None:
                parsed = {}
            if not isinstance(parsed, dict):
                return None, text, "frontmatter is not a YAML mapping"
            return parsed, body, None
        parsed = _fallback_parse_yaml_mapping(raw_yaml)
        return parsed, body, None
    except Exception as exc:
        return None, text, f"invalid YAML frontmatter: {exc}"


def strip_code(markdown: str) -> str:
    without_fences = FENCED_CODE_RE.sub("", markdown)
    return INLINE_CODE_RE.sub("", without_fences)


def extract_wikilinks(markdown: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for m in WIKILINK_RE.finditer(strip_code(markdown)):
        raw = m.group(0)
        target = m.group(1).split("|", 1)[0].split("#", 1)[0].strip()
        out.append((raw, target))
    return out


def extract_local_markdown_links(markdown: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for m in MD_LINK_RE.finditer(strip_code(markdown)):
        raw = m.group(0)
        target = m.group(1)
        if URI_SCHEME_RE.match(target) or target.startswith("#"):
            continue
        clean_target = unquote(target.split("#", 1)[0])
        if clean_target:
            out.append((raw, clean_target))
    return out


def walk_brain_files(*, skip_templates: bool) -> list[Path]:
    if not BRAIN_DIR.exists():
        return []
    skip = SKIP_DIRS if skip_templates else {".obsidian", ".trash"}
    results: list[Path] = []
    for path in sorted(BRAIN_DIR.rglob("*")):
        rel_parts = path.relative_to(BRAIN_DIR).parts
        if any(part in skip for part in rel_parts):
            continue
        if path.is_file():
            results.append(path)
    return results


def build_brain_resolver():
    by_name: dict[str, list[Path]] = {}
    for file_path in walk_brain_files(skip_templates=False):
        rel = file_path.relative_to(BRAIN_DIR)
        names = [rel.name]
        if rel.suffix == ".md":
            names.append(rel.stem)
        for name in names:
            by_name.setdefault(name, []).append(rel)

    def resolve(target: str) -> tuple[bool, str]:
        if target == "":
            return True, ""
        if "/" in target:
            for candidate in (target, f"{target}.md"):
                if (BRAIN_DIR / candidate).exists():
                    return True, candidate
            return False, "no such note"
        hits = by_name.get(target, [])
        if len(hits) == 1:
            return True, hits[0].as_posix()
        if len(hits) == 0:
            return False, "no such note"
        return False, f"ambiguous, matches: {', '.join(h.as_posix() for h in hits)}"

    return resolve


def cites_brain_note(markdown: str, from_file: Path, resolve) -> bool:
    for _, target in extract_local_markdown_links(markdown):
        resolved = (from_file.parent / target).resolve()
        try:
            resolved.relative_to(BRAIN_DIR.resolve())
        except ValueError:
            continue
        if resolved.suffix == ".md" and resolved.exists():
            return True
    return any(target != "" and resolve(target)[0] for _, target in extract_wikilinks(markdown))


def main() -> int:
    errors: list[str] = []
    checked = 0
    resolve = build_brain_resolver()

    def add_error(file_path: Path, message: str) -> None:
        try:
            rel = file_path.relative_to(REPO_ROOT).as_posix()
        except ValueError:
            rel = str(file_path)
        errors.append(f"{rel}: {message}")

    def check_links(file_path: Path, body: str) -> None:
        for raw, target in extract_wikilinks(body):
            ok, reason = resolve(target)
            if not ok:
                add_error(file_path, f"broken wikilink {raw} ({reason})")
        for raw, target in extract_local_markdown_links(body):
            resolved = (file_path.parent / target).resolve()
            if not resolved.exists():
                add_error(file_path, f"broken link {raw}")

    # 1. Check required root vault files
    for required in ("index.md", "log.md"):
        req_path = BRAIN_DIR / required
        if not req_path.exists():
            add_error(req_path, "required vault file is missing")

    # 2. Validate every Markdown note under brain/
    notes = [p for p in walk_brain_files(skip_templates=True) if p.suffix == ".md"]
    for note in notes:
        checked += 1
        data, body, err = read_frontmatter(note)
        if err or data is None:
            add_error(note, err or "missing YAML frontmatter")
            check_links(note, body)
            continue

        for field in ("title", "author"):
            val = data.get(field)
            if not isinstance(val, str) or val.strip() == "":
                add_error(note, f'frontmatter "{field}" is required')

        note_type = data.get("type")
        if note_type not in NOTE_TYPES:
            add_error(
                note,
                f'frontmatter "type" must be one of: {", ".join(sorted(NOTE_TYPES))}',
            )

        created = data.get("created")
        if isinstance(created, (_dt.date, _dt.datetime)):
            created_str = created.strftime("%Y-%m-%d")
        elif isinstance(created, str):
            created_str = created.strip()
        else:
            created_str = ""
        if not DATE_RE.match(created_str):
            add_error(note, 'frontmatter "created" must be a YYYY-MM-DD date')

        tags = data.get("tags")
        if not isinstance(tags, list):
            add_error(note, 'frontmatter "tags" must be a list')

        rel_brain = note.relative_to(BRAIN_DIR).as_posix()
        if rel_brain == "index.md" and note_type != "index":
            add_error(note, 'index.md must have type "index"')
        if rel_brain == "log.md" and note_type != "log":
            add_error(note, 'log.md must have type "log"')

        check_links(note, body)

    # 3. Validate ADRs in docs/adr/
    if ADR_DIR.exists():
        for adr in sorted(ADR_DIR.glob("*.md")):
            if adr.name.startswith("0000-"):
                continue
            checked += 1
            text = adr.read_text(encoding="utf-8")
            check_links(adr, text)
            if not cites_brain_note(text, adr, resolve):
                add_error(adr, "ADR must cite at least one existing brain note")

    if errors:
        print(f"FAIL validate_brain: {len(errors)} problem(s)\n", file=sys.stderr)
        for err_msg in errors:
            print(f"  - {err_msg}", file=sys.stderr)
        return 1

    print(f"OK validate_brain: {checked} file(s) validated with 0 errors")
    return 0


if __name__ == "__main__":
    sys.exit(main())
