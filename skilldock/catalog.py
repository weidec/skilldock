"""Load, validate, search and package Agent Skills.

SkillDock deliberately uses only the Python standard library. A skill is a
directory containing ``SKILL.md`` with YAML-style frontmatter plus optional
supporting files, following the open Agent Skills convention.
"""

from __future__ import annotations

import io
import json
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .markdown import render_markdown

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_SKILL_FILE_BYTES = 512 * 1024
ZIP_DATE = (2026, 1, 1, 0, 0, 0)


class SkillError(ValueError):
    """A skill is missing, invalid, or unsafe to access."""


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    for ch in text:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf or text.endswith(","):
        parts.append("".join(buf).strip())
    return parts


def _parse_scalar(value: str) -> Any:
    """Parse the small YAML scalar subset skills actually use."""
    v = value.strip()
    if not v:
        return ""
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(p) for p in _split_top_level_commas(inner)]
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        try:
            return json.loads(v)
        except Exception:
            return v[1:-1]
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def _fold_block(lines: list[str]) -> str:
    out: list[str] = []
    previous_text = False
    for line in lines:
        if line == "":
            out.append("\n")
            previous_text = False
        else:
            if previous_text:
                out.append(" ")
            out.append(line)
            previous_text = True
    return "".join(out)


def _parse_yaml_subset(text: str) -> dict[str, Any]:
    """Parse the mapping subset used by SKILL.md frontmatter.

    Supported: ``key: value``, quoted strings, inline lists, block lists,
    nested mappings, and literal/folded block scalars. Anything fancier is
    reported as an invalid skill instead of silently misread.
    """
    lines = text.splitlines()
    result: dict[str, Any] = {}
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if raw[0] in " \t":
            raise SkillError(f"unexpected indentation near: {stripped[:60]}")
        if ":" not in stripped:
            raise SkillError(f"expected 'key: value', got: {stripped[:60]}")
        key, _, rest = stripped.partition(":")
        key = key.strip()
        rest = rest.strip()
        if not key:
            raise SkillError("empty frontmatter key")
        if rest in ("|", "|-", "|+", ">", ">-", ">+"):
            style = rest[0]
            i += 1
            block: list[str] = []
            while i < len(lines):
                line = lines[i]
                if line.strip() == "":
                    block.append("")
                    i += 1
                    continue
                if line[0] not in " \t":
                    break
                block.append(line)
                i += 1
            nonempty = [l for l in block if l.strip()]
            indent = min(len(l) - len(l.lstrip(" ")) for l in nonempty) if nonempty else 0
            content = [l[indent:] if len(l) >= indent else "" for l in block]
            while content and content[-1] == "":
                content.pop()
            value = "\n".join(content) if style == "|" else _fold_block(content)
            if not rest.endswith("-"):
                value += "\n"
            result[key] = value
            continue
        if rest == "":
            i += 1
            sub: list[str] = []
            while i < len(lines):
                line = lines[i]
                if line.strip() == "":
                    i += 1
                    continue
                if line[0] not in " \t":
                    break
                sub.append(line)
                i += 1
            if not sub:
                result[key] = {}
                continue
            if sub[0].lstrip().startswith("-"):
                items: list[Any] = []
                for sl in sub:
                    s = sl.strip()
                    if s.startswith("-"):
                        items.append(_parse_scalar(s[1:].strip()))
                    elif s:
                        # Continuation of a list item: fold into the last one.
                        if items and isinstance(items[-1], str):
                            items[-1] = (items[-1] + " " + s).strip()
                result[key] = items
            else:
                indent = min(len(l) - len(l.lstrip(" ")) for l in sub if l.strip())
                dedented = "\n".join(l[indent:] if len(l) >= indent else "" for l in sub)
                result[key] = _parse_yaml_subset(dedented)
            continue
        result[key] = _parse_scalar(rest)
        i += 1
    return result


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Return (frontmatter, body) or raise SkillError."""
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SkillError("SKILL.md must start with '---' frontmatter")
    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        raise SkillError("SKILL.md frontmatter has no closing '---'")
    front = _parse_yaml_subset("\n".join(lines[1:end]))
    body = "\n".join(lines[end + 1 :]).lstrip("\n")
    return front, body


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value).strip()


def _as_tags(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        raw = [str(v) for v in value]
    else:
        raw = re.split(r"[,，]", str(value))
    tags: list[str] = []
    for item in raw:
        tag = item.strip().lstrip("#").strip()
        if tag and tag not in tags:
            tags.append(tag)
    return tags[:12]


@dataclass
class Skill:
    name: str
    description: str
    title: str
    category: str
    tags: list[str] = field(default_factory=list)
    version: str = "1.0.0"
    license: str = "未声明"
    icon: str = "◆"
    order: int = 999
    body: str = ""
    raw: str = ""
    path: Path | None = None
    files: list[dict[str, Any]] = field(default_factory=list)
    frontmatter: dict[str, Any] = field(default_factory=dict)
    source: str = "bundled"

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "tags": list(self.tags),
            "version": self.version,
            "license": self.license,
            "icon": self.icon,
            "file_count": len(self.files),
            "char_count": len(self.body),
            "source": self.source,
        }

    def detail(self) -> dict[str, Any]:
        data = self.summary()
        data.update(
            {
                "raw": self.raw,
                "html": render_markdown(self.body),
                "files": list(self.files),
                "frontmatter": self.frontmatter,
            }
        )
        return data


def _list_files(skill_dir: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    root = skill_dir.resolve()
    for current, dirs, names in os.walk(root, followlinks=False):
        cur = Path(current)
        dirs[:] = sorted(
            d for d in dirs if not (cur / d).is_symlink() and not d.startswith(".")
        )
        for name in sorted(names):
            fp = cur / name
            if fp.is_symlink() or not fp.is_file():
                continue
            rel = fp.relative_to(root).as_posix()
            if rel == "SKILL.md" or rel.startswith("."):
                continue
            files.append({"path": rel, "size": fp.stat().st_size})
    files.sort(key=lambda item: item["path"])
    return files


def load_skill(skill_dir: Path, source: str = "bundled") -> Skill:
    skill_dir = Path(skill_dir)
    skill_file = skill_dir / "SKILL.md"
    if not skill_file.is_file():
        raise SkillError(f"{skill_dir}: missing SKILL.md")
    if skill_file.is_symlink():
        raise SkillError(f"{skill_dir}: SKILL.md must not be a symlink")
    if skill_file.stat().st_size > MAX_SKILL_FILE_BYTES:
        raise SkillError(f"{skill_dir}: SKILL.md is larger than {MAX_SKILL_FILE_BYTES} bytes")
    try:
        raw = skill_file.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise SkillError(f"{skill_dir}: SKILL.md is not valid UTF-8") from exc
    front, body = split_frontmatter(raw)
    name = _as_text(front.get("name"))
    if not name:
        raise SkillError(f"{skill_dir}: frontmatter is missing 'name'")
    if len(name) > MAX_NAME or not NAME_RE.match(name):
        raise SkillError(
            f"{skill_dir}: name must be lowercase letters, digits and single hyphens (max {MAX_NAME})"
        )
    if skill_dir.name != name:
        raise SkillError(f"{skill_dir}: folder name must match skill name '{name}'")
    description = _as_text(front.get("description"))
    if not description:
        raise SkillError(f"{skill_dir}: frontmatter is missing 'description'")
    if len(description) > MAX_DESCRIPTION:
        raise SkillError(f"{skill_dir}: description exceeds {MAX_DESCRIPTION} characters")
    if not body.strip():
        raise SkillError(f"{skill_dir}: SKILL.md has no instructions")

    metadata = front.get("metadata")
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        raise SkillError(f"{skill_dir}: 'metadata' must be a mapping")

    def meta(key: str, default: str = "") -> str:
        if key in metadata:
            return _as_text(metadata[key])
        return _as_text(front.get(key)) or default

    try:
        order = int(str(meta("order", "999")).strip() or "999")
    except ValueError:
        order = 999

    description = " ".join(description.split())
    title = " ".join(meta("title", name).split()) or name
    return Skill(
        name=name,
        description=description,
        title=title,
        category=meta("category", "未分类") or "未分类",
        tags=_as_tags(metadata.get("tags", front.get("tags"))),
        version=meta("version", "1.0.0") or "1.0.0",
        license=_as_text(front.get("license")) or meta("license", "未声明"),
        icon=meta("icon", "◆") or "◆",
        order=order,
        body=body,
        raw=raw,
        path=skill_dir.resolve(),
        files=_list_files(skill_dir),
        frontmatter=front,
        source=source,
    )


class Catalog:
    """An immutable-by-convention collection of loaded skills."""

    def __init__(self, dirs: Iterable[Path | str] | None = None):
        if dirs is None:
            dirs = default_skill_dirs()
        self.dirs = [Path(d) for d in dirs]
        self.skills: dict[str, Skill] = {}
        self.warnings: list[str] = []
        self.reload()

    def reload(self) -> None:
        skills: dict[str, Skill] = {}
        warnings: list[str] = []
        for index, directory in enumerate(self.dirs):
            if not directory.exists():
                if index > 0:
                    warnings.append(f"skills directory does not exist: {directory}")
                continue
            if not directory.is_dir():
                warnings.append(f"skills path is not a directory: {directory}")
                continue
            for entry in sorted(directory.iterdir(), key=lambda p: p.name):
                if not entry.is_dir():
                    continue
                if entry.name.startswith(".") or entry.name.startswith("_"):
                    continue
                if entry.is_symlink():
                    warnings.append(f"skipped symlinked skill directory: {entry}")
                    continue
                if not (entry / "SKILL.md").is_file():
                    continue
                source = "bundled" if index == 0 else "custom"
                try:
                    skill = load_skill(entry, source=source)
                except SkillError as exc:
                    warnings.append(str(exc))
                    continue
                if skill.name in skills:
                    warnings.append(
                        f"skill '{skill.name}' from {entry} overrides the earlier version"
                    )
                skills[skill.name] = skill
        self.skills = skills
        self.warnings = warnings

    def __len__(self) -> int:
        return len(self.skills)

    def all(self) -> list[Skill]:
        return sorted(self.skills.values(), key=lambda s: (s.order, s.name))

    def get(self, name: str) -> Skill | None:
        return self.skills.get(name)

    def categories(self) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        first_order: dict[str, int] = {}
        for skill in self.all():
            counts[skill.category] = counts.get(skill.category, 0) + 1
            first_order.setdefault(skill.category, skill.order)
        return [
            {"name": name, "count": counts[name]}
            for name in sorted(counts, key=lambda c: (first_order[c], c))
        ]

    def search(self, query: str = "", category: str = "", tag: str = "") -> list[Skill]:
        terms = [t for t in query.lower().split() if t]
        category = category.strip()
        tag = tag.strip().lower()
        ranked: list[tuple[int, Skill]] = []
        for skill in self.skills.values():
            if category and skill.category != category:
                continue
            if tag and tag not in [t.lower() for t in skill.tags]:
                continue
            if not terms:
                ranked.append((0, skill))
                continue
            name = skill.name.lower()
            title = skill.title.lower()
            description = skill.description.lower()
            tags = [t.lower() for t in skill.tags]
            category_text = skill.category.lower()
            body = skill.body.lower()
            score = 0
            matched_all = True
            for term in terms:
                hit = False
                if term in name:
                    score += 12
                    hit = True
                if term in title:
                    score += 10
                    hit = True
                if term in description:
                    score += 6
                    hit = True
                if any(term in t for t in tags):
                    score += 5
                    hit = True
                if term in category_text:
                    score += 4
                    hit = True
                if term in body:
                    score += 2
                    hit = True
                if not hit:
                    matched_all = False
                    break
            if matched_all:
                ranked.append((score, skill))
        if terms:
            ranked.sort(key=lambda pair: (-pair[0], pair[1].order, pair[1].name))
        else:
            ranked.sort(key=lambda pair: (pair[1].order, pair[1].name))
        return [skill for _, skill in ranked]

    # ----- packaging -----------------------------------------------------
    def _skill_entries(self, skill: Skill) -> list[tuple[str, bytes]]:
        assert skill.path is not None
        entries: list[tuple[str, bytes]] = [(f"{skill.name}/SKILL.md", skill.raw.encode("utf-8"))]
        for item in skill.files:
            fp = self.file_path(skill.name, item["path"])
            entries.append((f"{skill.name}/{item['path']}", fp.read_bytes()))
        return entries

    @staticmethod
    def _zip(entries: list[tuple[str, bytes]]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for arcname, data in entries:
                info = zipfile.ZipInfo(arcname, date_time=ZIP_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                info.create_system = 3
                zf.writestr(info, data)
        return buffer.getvalue()

    def zip_skill(self, name: str) -> bytes:
        skill = self.get(name)
        if skill is None:
            raise SkillError(f"skill not found: {name}")
        return self._zip(self._skill_entries(skill))

    def zip_all(self, manifest_extra: dict[str, Any] | None = None) -> bytes:
        entries: list[tuple[str, bytes]] = []
        manifest: dict[str, Any] = {
            "name": "skilldock-bundle",
            "format": "agent-skills",
            "skills": [
                {
                    "name": s.name,
                    "title": s.title,
                    "description": s.description,
                    "category": s.category,
                    "tags": s.tags,
                    "version": s.version,
                }
                for s in self.all()
            ],
        }
        if manifest_extra:
            manifest.update(manifest_extra)
        entries.append(("skilldock-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")))
        for skill in self.all():
            entries.extend(self._skill_entries(skill))
        return self._zip(entries)

    # ----- safe file access ---------------------------------------------
    def file_path(self, name: str, rel: str) -> Path:
        skill = self.get(name)
        if skill is None:
            raise SkillError(f"skill not found: {name}")
        assert skill.path is not None
        if not rel or "\x00" in rel or "\\" in rel or rel.startswith("/") or ":" in rel:
            raise SkillError("unsafe file path")
        parts = rel.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise SkillError("unsafe file path")
        root = skill.path.resolve()
        candidate = skill.path.joinpath(*parts)
        try:
            resolved = candidate.resolve(strict=True)
        except (FileNotFoundError, OSError) as exc:
            raise SkillError(f"file not found: {rel}") from exc
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise SkillError("file is outside the skill directory") from exc
        if resolved.is_symlink() or not resolved.is_file():
            raise SkillError(f"not a regular file: {rel}")
        return resolved


def default_skill_dirs() -> list[Path]:
    """Bundled skills first, then any user-supplied directories from the env."""
    built_in = Path(__file__).resolve().parent / "skills"
    dirs: list[Path] = []
    env_main = os.environ.get("SKILLDOCK_SKILLS_DIR", "").strip()
    if env_main:
        dirs.extend(Path(p).expanduser() for p in env_main.split(os.pathsep) if p)
    else:
        dirs.append(built_in)
    env_extra = os.environ.get("SKILLDOCK_EXTRA_SKILLS_DIR", "").strip()
    if env_extra:
        dirs.extend(Path(p).expanduser() for p in env_extra.split(os.pathsep) if p)
    return dirs
