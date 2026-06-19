#!/usr/bin/env python3
"""Generate per-entry glossary pages with automatic cross-references.

Input files:
- data/glossary-volume-1.md
- data/glossary-volume-2.md

Output:
- docs/entries/volume-*/<letter>/<entry>.md
- docs/assets/search-index.json
"""

from __future__ import annotations

import json
import os
import re
import shutil
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DOCS_DIR = ROOT / "docs"
ENTRIES_DIR = DOCS_DIR / "entries"
SEARCH_INDEX_PATH = DOCS_DIR / "assets" / "search-index.json"

SOURCES = [
    ("volume-1", DATA_DIR / "glossary-volume-1.md"),
    ("volume-2", DATA_DIR / "glossary-volume-2.md"),
]

HEADING_RE = re.compile(r"^##\s+([A-Za-z])\b")
LATIN_ENTRY_RE = re.compile(r"^([A-Za-zÀ-ÖØ-öø-ÿĀ-ž'\-./]+)")
CJK_RE = re.compile(r"[\u3400-\u9FFF]")

STOPWORD_TITLES = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "not",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}


@dataclass
class Entry:
    volume: str
    letter: str
    title: str
    slug: str
    body: str
    path: Path


def normalize_ascii(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text


def slugify(text: str) -> str:
    ascii_text = normalize_ascii(text).lower()
    ascii_text = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return ascii_text or "entry"


def extract_title(line: str) -> str:
    line = line.splitlines()[0].strip()
    if line.startswith("《"):
        closing = line.find("》")
        if closing > 1:
            return line[: closing + 1]
    m = LATIN_ENTRY_RE.match(line)
    if m:
        return m.group(1).strip()
    token = line.split()[0].strip() if line.split() else "entry"
    return token[:60]


def infer_letter(title: str, fallback: str) -> str:
    normalized = normalize_ascii(title)
    for ch in normalized:
        if ch.isalpha():
            return ch.lower()
    return fallback


def should_keep_block(text: str, first_line: str) -> bool:
    first = first_line.strip()
    if not first:
        return False
    starter = first[0]
    if not (starter.isalpha() or starter == "《"):
        return False

    if CJK_RE.search(text):
        return True
    if "《" in text or "》" in text:
        return True
    if re.search(r"[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]", text, re.IGNORECASE):
        return True
    return False


def parse_volume(path: Path) -> list[tuple[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    current_letter: str | None = None
    rows: list[tuple[str, str]] = []
    block: list[str] = []

    def flush_block() -> None:
        if not block or current_letter is None:
            block.clear()
            return
        merged = "\n".join(block).strip()
        first_line = block[0]
        block.clear()
        if not merged:
            return
        if should_keep_block(merged, first_line):
            rows.append((current_letter, merged))

    for raw in lines:
        line = raw.strip()
        if not line:
            flush_block()
            continue
        if line.startswith("#"):
            flush_block()
            m = HEADING_RE.match(line)
            if m:
                current_letter = m.group(1).lower()
            continue
        if current_letter is None:
            continue
        if line.startswith("[") and line.endswith("]"):
            continue
        if line.startswith("【") and "】" in line:
            continue

        block.append(line)

    flush_block()

    return rows


def build_entries() -> list[Entry]:
    if ENTRIES_DIR.exists():
        shutil.rmtree(ENTRIES_DIR)
    ENTRIES_DIR.mkdir(parents=True, exist_ok=True)

    entries: list[Entry] = []
    seen_paths: dict[Path, int] = defaultdict(int)

    for volume_name, source in SOURCES:
        if not source.exists():
            raise FileNotFoundError(f"Missing source file: {source}")

        parsed_rows = parse_volume(source)
        for declared_letter, line in parsed_rows:
            title = extract_title(line)
            letter = infer_letter(title, declared_letter)
            base_slug = slugify(title)

            rel_dir = Path("entries") / volume_name / letter
            rel_path = rel_dir / f"{base_slug}.md"
            seen_paths[rel_path] += 1
            if seen_paths[rel_path] > 1:
                rel_path = rel_dir / f"{base_slug}-{seen_paths[rel_path]}.md"

            entry = Entry(
                volume=volume_name,
                letter=letter,
                title=title,
                slug=base_slug,
                body=line,
                path=rel_path,
            )
            entries.append(entry)

        if not parsed_rows:
            print(f"Warning: {source} produced no entries")

    return entries


def build_cross_refs(entries: list[Entry]) -> None:
    preferred_by_title: dict[str, Entry] = {}
    for entry in entries:
        key = entry.title.lower()
        preferred_by_title.setdefault(key, entry)

    link_terms = []
    for title, target in preferred_by_title.items():
        if len(title) < 2:
            continue
        if title in STOPWORD_TITLES:
            continue
        if not re.search(r"[A-Za-zÀ-ÖØ-öø-ÿĀ-ž]", title):
            continue
        if title.isascii() and len(title) < 5:
            continue
        link_terms.append((title, target.path.as_posix()))

    link_terms.sort(key=lambda item: len(item[0]), reverse=True)

    for entry in entries:
        text = entry.body
        for raw_title, rel_target in link_terms:
            if raw_title == entry.title.lower():
                continue

            escaped = re.escape(raw_title)
            pattern = re.compile(rf"(?<![A-Za-zÀ-ÖØ-öø-ÿĀ-ž0-9])({escaped})(?![A-Za-zÀ-ÖØ-öø-ÿĀ-ž0-9])", re.IGNORECASE)

            def replacer(match: re.Match[str]) -> str:
                matched = match.group(1)
                target_rel = Path(rel_target)
                from_dir = entry.path.parent
                url = os.path.relpath(target_rel, start=from_dir).replace(os.sep, "/")
                return f"[{matched}]({url})"

            text = pattern.sub(replacer, text, count=1)

        entry.body = text


def write_entries(entries: list[Entry]) -> None:
    grouped: dict[str, dict[str, list[Entry]]] = defaultdict(lambda: defaultdict(list))

    for entry in entries:
        out_path = DOCS_DIR / entry.path
        out_path.parent.mkdir(parents=True, exist_ok=True)

        content = f"# {entry.title}\n\n{entry.body}\n"
        out_path.write_text(content, encoding="utf-8")
        grouped[entry.volume][entry.letter].append(entry)

    root_index_lines = ["# Glossary", "", "- [Volume 1](volume-1/index.md)", "- [Volume 2](volume-2/index.md)", ""]
    (ENTRIES_DIR / "index.md").write_text("\n".join(root_index_lines), encoding="utf-8")

    for volume, letters in grouped.items():
        volume_dir = ENTRIES_DIR / volume
        volume_dir.mkdir(parents=True, exist_ok=True)
        letter_links = []

        for letter in sorted(letters.keys()):
            letter_dir = volume_dir / letter
            letter_dir.mkdir(parents=True, exist_ok=True)
            items = sorted(letters[letter], key=lambda e: normalize_ascii(e.title).lower())

            lines = [f"# {volume.replace('-', ' ').title()} / {letter.upper()}", ""]
            for item in items:
                lines.append(f"- [{item.title}]({item.path.name})")
            lines.append("")
            (letter_dir / "index.md").write_text("\n".join(lines), encoding="utf-8")
            letter_links.append(f"- [{letter.upper()}]({letter}/index.md)")

        volume_title = volume.replace("-", " ").title()
        volume_lines = [f"# {volume_title}", "", *letter_links, ""]
        (volume_dir / "index.md").write_text("\n".join(volume_lines), encoding="utf-8")


def write_search_index(entries: list[Entry]) -> None:
    payload = []
    for e in entries:
        payload.append(
            {
                "title": e.title,
                "body": e.body,
                "volume": e.volume,
                "letter": e.letter,
                "url": f"/{e.path.with_suffix('.html').as_posix()}",
            }
        )

    SEARCH_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEARCH_INDEX_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    entries = build_entries()
    build_cross_refs(entries)
    write_entries(entries)
    write_search_index(entries)
    print(f"Generated {len(entries)} entries")


if __name__ == "__main__":
    main()
