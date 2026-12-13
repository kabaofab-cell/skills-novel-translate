#!/usr/bin/env python3
"""CLI utility for Korean-to-Thai novel translation, OCR preparation, and QC."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

# Ensure UTF-8 console output on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

INVISIBLE_CHARS_RE = re.compile(r"[\u2060\u2063\u200b\u200c\u200d\ufeff\u200e\u200f]")
HANGUL_RE = re.compile(r"[\uAC00-\uD7A3\u1100-\u11FF\u3130-\u318F]")
JAPANESE_KANA_RE = re.compile(r"[\u3040-\u309F\u30A0-\u30FF]")
PAGE_NUMBER_RE = re.compile(r"^\*{0,2}\s*\d+(?:\s*/\s*\d+)?\s*\*{0,2}$")
TERMINAL_PUNCT = (".", "?", "!", '"', "'", ">", ")", "]", "}", "~", "…", "*", "”", "’", "』", "》", "—")
DIALOGUE_STARTS = ("“", '"', "‘", "『", "《", "[")

HEADING_PATTERNS = [
    re.compile(r"^\s*#{1,3}\s+\S+"),
    re.compile(r"^\s*\d+\s*화\b"),
    re.compile(r"^\s*제\s*\d+\s*[장화편부]\b"),
    re.compile(r"^\s*\*{2}[^*]+\*{2}\s*$"),
    re.compile(r"^\s*\*{0,2}\d+\*{0,2}\.\s*$"),
    re.compile(r"^\s*(?:Chapter|Ch\.?|Episode|Ep\.?)\s*\d+\b", re.IGNORECASE),
    re.compile(r"^\s*ตอนที่\s*\d+\b"),
]

FORMAT_HEADING_PATTERNS = [
    re.compile(r"^#{1,3}\s+\S+"),
    re.compile(r"^(?:บทนำ|โปรล็อก|บทส่งท้าย|คำนำ|อารัมภบท|Prologue|Epilogue)(?:\s*[:\-–—]\s*.*)?$", re.IGNORECASE),
    re.compile(r"^(?:ตอนที่|บทที่)\s*\d+(?:\s*[:\-–—.]\s*.*)?$"),
    re.compile(r"^ตอนพิเศษ(?:\s+\d+|\s*[:\-–—]\s*.*)?$"),
    re.compile(r"^(?:Chapter|Ch\.?|Episode|Ep\.?)\s*\d+(?:\s*[:\-–—.]\s*.*)?$", re.IGNORECASE),
]

SCENE_BREAK_PATTERNS = [
    re.compile(r"^\*{3,}$"),
    re.compile(r"^\*(?:\s+\*){2,}$"),
    re.compile(r"^-{3,}$"),
    re.compile(r"^={3,}$"),
    re.compile(r"^~{3,}$"),
    re.compile(r"^[■□◆◇★☆•·※]+(?:\s+[■□◆◇★☆•·※]+)*$"),
]

FORMAT_HEADING_PATTERNS = [
    *HEADING_PATTERNS,
    re.compile(r"^\s*(?:บทนำ|บทส่งท้าย|คำนำ|อารัมภบท)(?:\s+\d+|\s*[:\-—–(].*)?$"),
    re.compile(r"^\s*ตอนพิเศษ(?:\s+\d+|\s*[:\-—–(].*)?$"),
    re.compile(r"^\s*บทที่\s*\d+\b"),
    re.compile(r"^\s*(?:Prologue|Epilogue)(?:\s+\d+|\s*[:\-—–(].*)?$", re.IGNORECASE),
]

DIVIDER_PATTERNS = [
    re.compile(r"^[*\-=~•·◆◇❖✦✧—─━═⸻]+(?:\s+[*\-=~•·◆◇❖✦✧—─━═⸻]+)*$"),
    re.compile(r"^■+$"),
]

BOX_DRAWING_RE = re.compile(r"[┌┐└┘├┤┬┴┼─│╔╗╚╝╠╣╦╩╬═║]")
PIPE_TABLE_RE = re.compile(r"^\|.*\|$")

AI_ARTIFACT_PATTERNS = [
    ("code_fence", re.compile(r"```")),
    ("translator_note", re.compile(r"หมายเหตุ(?:ผู้แปล)?\s*:")),
    ("ai_gloss", re.compile(r"\((?:หมายถึง|คำอธิบาย|แปลว่า|จากคำว่า)[^)]{0,80}\)")),
    ("citation_tag", re.compile(r"\[cite(?:_start|_end)?[^\]]*\]|<citation[^>]*>")),
]


def strip_invisible(text: str) -> str:
    """Strip zero-width/invisible watermark characters and normalize line endings."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = INVISIBLE_CHARS_RE.sub("", text)
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines)


def natural_sort_key(text: str) -> list[Any]:
    """Sort key that orders embedded numbers numerically."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def extract_chapter_num(filename: str) -> int | None:
    """Extract chapter integer from common raw and translated filenames."""
    stem = Path(filename).stem
    patterns = [
        re.compile(r"^(\d{1,5})(?:[_\-\s.]|$)"),
        re.compile(r"ตอนที่\s*(\d{1,5})"),
        re.compile(r"(\d{1,5})\s*화"),
        re.compile(r"(?:ch(?:apter)?|ep(?:isode)?)[_\-\s]*(\d{1,5})", re.IGNORECASE),
    ]
    for pat in patterns:
        m = pat.search(stem)
        if m:
            return int(m.group(1))
    nums = re.findall(r"\d+", stem)
    if len(nums) == 1:
        return int(nums[0])
    return None


def parse_chapter_spec(spec: str) -> set[int]:
    """Parse specs like '1-10,15,20-22' into a set of chapter integers."""
    result: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            start = int(bounds[0].strip())
            end = int(bounds[1].strip())
            if end < start:
                start, end = end, start
            result.update(range(start, end + 1))
        else:
            result.add(int(part))
    return result


def infer_output_pattern(output_dir: Path | None) -> str:
    """Infer translated filename pattern from existing translated files."""
    default = "ตอนที่ {N}.txt"
    if not output_dir or not output_dir.is_dir():
        return default
    candidates = sorted(
        [
            p for p in output_dir.iterdir()
            if p.is_file() and p.suffix.lower() in (".txt", ".md") and extract_chapter_num(p.name) is not None
        ],
        key=lambda p: natural_sort_key(p.name),
    )
    if not candidates:
        return default

    # Detect zero-padding width from smallest-numbered file (e.g., 001_... -> 3)
    pad = 0
    first_m = re.match(r"^(0\d+)(?:[_\-\s.]|$)", candidates[0].stem)
    if first_m:
        pad = len(first_m.group(1))
    num_token = f"{{N:0{pad}d}}" if pad else "{N}"

    # Check the 10 most recently modified files for the active naming convention
    recent = sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[:10]
    latest = recent[0]
    name = latest.name
    num = extract_chapter_num(name)
    if num is None:
        return default

    m_ep = re.match(r"^ตอนที่\s*(\d+)(.*)$", name)
    if m_ep:
        return f"ตอนที่ {{N}}{m_ep.group(2)}"

    m_prefix_thai = re.match(r"^(\d+)_แปล (.+)(\.[^.]+)$", name)
    if m_prefix_thai:
        return f"{num_token}_แปล {m_prefix_thai.group(2)}{m_prefix_thai.group(3)}"

    # Check if recent files share a constant suffix (e.g. `{N}_translated.txt`) vs varying chapter titles
    prefix_suffixes = []
    for p in recent:
        m_pre = re.match(r"^\d+_(.+)(\.[^.]+)$", p.name)
        if m_pre:
            prefix_suffixes.append((m_pre.group(1), m_pre.group(2)))
    if len(prefix_suffixes) >= 2 and len(prefix_suffixes) >= len(recent) // 2:
        unique_literals = set(prefix_suffixes)
        ext = prefix_suffixes[0][1]
        if len(unique_literals) == 1 and not re.search(r"\d", prefix_suffixes[0][0]):
            return f"{num_token}_{prefix_suffixes[0][0]}{ext}"
        if all(re.match(r"^ตอนที่\s*\d+$", s) for s, _ in prefix_suffixes):
            return f"{num_token}_ตอนที่ {{N}}{ext}"
        return f"{num_token}_{{RAW_TITLE}}{ext}"

    m_num_only = re.match(r"^(\d+)(\.[^.]+)$", name)
    if m_num_only:
        return f"{num_token}{m_num_only.group(2)}"

    num_str = str(num)
    if num_str in name:
        return name.replace(num_str, "{N}", 1)
    return default


def format_output_name(pattern: str, chapter: int, raw_stem: str = "") -> str:
    """Format an output filename pattern with chapter integer and optional raw title."""
    raw_title = re.sub(r"^\d+_raw_?", "", raw_stem, flags=re.IGNORECASE).strip() or f"ตอนที่ {chapter}"
    return pattern.format(N=chapter, RAW_TITLE=raw_title)


def detect_markers(files: list[Path]) -> dict[str, int]:
    """Count punctuation and special marker occurrences across sample files."""
    counts = {
        "“...”": 0,
        "‘...’": 0,
        "『...』": 0,
        "《...》": 0,
        "[...]": 0,
        "—": 0,
        "……": 0,
        '"..."': 0,
    }
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        counts["“...”"] += text.count("“")
        counts["‘...’"] += text.count("‘")
        counts["『...』"] += text.count("『")
        counts["《...》"] += text.count("《")
        counts["[...]"] += text.count("[")
        counts["—"] += text.count("—")
        counts["……"] += text.count("……")
        counts['"..."'] += text.count('"') // 2
    return {k: v for k, v in counts.items() if v > 0}


def find_project_dirs(project_dir: Path) -> dict[str, Any]:
    """Auto-detect raw_dir, output_dir, glossary, note, and instruction files."""
    subdirs = [d for d in project_dir.iterdir() if d.is_dir()]
    ignored = {"backup", "scratch", ".git", "__pycache__", ".venv", "venv"}

    raw_candidates: list[tuple[int, int, Path]] = []
    out_candidates: list[tuple[int, int, Path]] = []

    for d in subdirs:
        low = d.name.lower()
        if low in ignored or "ocr" in low:
            continue
        file_count = sum(1 for f in d.rglob("*") if f.is_file() and f.suffix.lower() in (".md", ".txt"))
        if low == "raw":
            raw_candidates.append((3, file_count, d))
        elif low.startswith("raw"):
            raw_candidates.append((2, file_count, d))
        elif "raw" in low:
            raw_candidates.append((1, file_count, d))

        if d.name == "แปล":
            out_candidates.append((4, file_count, d))
        elif d.name in ("แปลไทย", "ไฟล์แปล"):
            out_candidates.append((3, file_count, d))
        elif d.name.startswith("แปล") or "translated" in low:
            out_candidates.append((2, file_count, d))

    # Prefer directories that actually have files; if tie, higher priority score wins
    raw_dir = None
    if raw_candidates:
        non_empty = [c for c in raw_candidates if c[1] > 0]
        pool = non_empty if non_empty else raw_candidates
        raw_dir = max(pool, key=lambda x: (x[0], x[1]))[2]

    output_dir = None
    if out_candidates:
        non_empty = [c for c in out_candidates if c[1] > 0]
        pool = non_empty if non_empty else out_candidates
        output_dir = max(pool, key=lambda x: (x[0], x[1]))[2]

    root_files = [f for f in project_dir.iterdir() if f.is_file()]
    glossary_path = None
    note_path = None
    instruction_path = None
    readme_path = None

    for f in root_files:
        low = f.name.lower()
        if low == "glossary.md":
            glossary_path = f
            break
    if glossary_path is None:
        for f in root_files:
            low = f.name.lower()
            if "glossary" in low and f.suffix.lower() in (".md", ".txt"):
                glossary_path = f
                break

    for target_name in ("โน๊ต.md", "โน้ต.md", "note.md"):
        for f in root_files:
            if f.name.lower() == target_name.lower():
                note_path = f
                break
        if note_path:
            break

    for f in root_files:
        if f.name.lower() == "readme.md":
            readme_path = f
            break
    if note_path is None:
        note_path = readme_path

    for f in root_files:
        if "instruction" in f.name.lower() and f.suffix.lower() in (".md", ".txt"):
            instruction_path = f
            break

    return {
        "raw_dir": raw_dir,
        "output_dir": output_dir,
        "glossary_path": glossary_path,
        "note_path": note_path,
        "readme_path": readme_path,
        "instruction_path": instruction_path,
    }


def index_chapters(directory: Path | None) -> dict[int, Path]:
    """Map chapter numbers to files in a directory."""
    mapping: dict[int, Path] = {}
    if not directory or not directory.is_dir():
        return mapping
    files = sorted(
        [f for f in directory.iterdir() if f.is_file() and f.suffix.lower() in (".md", ".txt")],
        key=lambda p: natural_sort_key(p.name),
    )
    for f in files:
        num = extract_chapter_num(f.name)
        if num is not None and num not in mapping:
            mapping[num] = f
    return mapping


def _format_chapter_ranges(nums: list[int]) -> str:
    """Compress sorted chapter numbers into compact range string like '1-30, 35-40'."""
    if not nums:
        return ""
    sorted_nums = sorted(set(nums))
    ranges: list[str] = []
    start = prev = sorted_nums[0]
    for n in sorted_nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = n
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ", ".join(ranges)


def _count_glossary_entries(glossary_path: Path | None) -> int:
    """Count non-empty data rows in Glossary.md tables."""
    if not glossary_path or not glossary_path.is_file():
        return 0
    count = 0
    for line in glossary_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s.startswith("|") or s.startswith("|---") or s.startswith("| ---"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if cells[0] in ("ต้นฉบับ", "") or cells[1] in ("ไทย", "ไทย (คำที่ตรึง)", ""):
            continue
        count += 1
    return count


def cmd_status(args: argparse.Namespace) -> int:
    """Zero-token project status check with smart next-step recommendations."""
    project_dir = Path(args.dir).resolve()
    if not project_dir.is_dir():
        print(f"Error: directory not found: {project_dir}", file=sys.stderr)
        return 1

    detected = find_project_dirs(project_dir)
    raw_dir: Path | None = detected["raw_dir"]
    output_dir: Path | None = detected["output_dir"]
    ocr_dir = project_dir / "raw_ocr"
    ocr_count = len([p for p in ocr_dir.iterdir() if p.is_file()]) if ocr_dir.is_dir() else 0

    raw_map = index_chapters(raw_dir)
    out_map = index_chapters(output_dir)
    missing = sorted(set(raw_map.keys()) - set(out_map.keys()))
    wave_size = max(1, int(args.wave_size))
    next_wave_nums = missing[:wave_size]
    next_wave_spec = _format_chapter_ranges(next_wave_nums)
    all_missing_spec = _format_chapter_ranges(missing)
    glossary_path: Path | None = detected["glossary_path"]
    glossary_entries = _count_glossary_entries(glossary_path)

    actions: list[dict[str, str]] = []
    if len(raw_map) == 0 and ocr_count > 0:
        actions.append({"command": "เตรียม", "label": f"เตรียม OCR ({ocr_count} ไฟล์) + สร้าง Glossary ตั้งต้น"})
    elif len(raw_map) == 0:
        actions.append({"command": "เตรียม", "label": "เตรียมโครงสร้างโฟลเดอร์ (รอนำไฟล์ raw เข้าโฟลเดอร์)"})
    else:
        if glossary_entries == 0:
            actions.append({"command": "เตรียม", "label": "สแกน raw สร้าง Glossary.md ตั้งต้น + ตรวจสไตล์ก่อนแปล"})
        if missing:
            actions.append({"command": f"แปล {next_wave_spec}", "label": f"แปล Wave ถัดไป ({len(next_wave_nums)} ตอน: {next_wave_spec})"})
            if len(missing) > wave_size:
                actions.append({"command": f"/goal แปล {all_missing_spec}", "label": f"แปลรวดเดียวทั้งหมดที่เหลือ ({len(missing)} ตอน)"})
        if out_map:
            actions.append({"command": "ซิงค์", "label": "ซิงค์ Glossary ทั้งเรื่อง (สแกน + ตรวจคำสะกดเพี้ยน)"})
            actions.append({"command": "พร้อมขาย", "label": "Deep QC + จัดหน้า 8 เคาะ + QC รอบสุดท้าย"})

    info = {
        "project_dir": str(project_dir),
        "raw_ocr_count": ocr_count,
        "raw_count": len(raw_map),
        "raw_range": [min(raw_map), max(raw_map)] if raw_map else [],
        "translated_count": len(out_map),
        "translated_range": [min(out_map), max(out_map)] if out_map else [],
        "missing_count": len(missing),
        "next_wave": next_wave_spec,
        "all_missing": all_missing_spec,
        "glossary_entries": glossary_entries,
        "recommended_actions": actions,
    }

    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    print(f"Project:    {info['project_dir']}")
    print(f"Raw OCR:    {ocr_count} files")
    print(f"Raw:        {info['raw_count']} chapters ({info['raw_range']})")
    print(f"Translated: {info['translated_count']} chapters ({info['translated_range']})")
    print(f"Remaining:  {info['missing_count']} chapters (next wave: {next_wave_spec or '-'})")
    print(f"Glossary:   {glossary_entries} entries")
    print("Recommended Next:")
    for act in actions:
        print(f"  - [{act['command']}] {act['label']}")
    return 0


def cmd_append_glossary(args: argparse.Namespace) -> int:
    """Safely append new terms to Glossary.md without duplicating existing entries."""
    glossary_path = Path(args.glossary).resolve()
    if not glossary_path.is_file():
        print(f"Error: Glossary not found: {glossary_path}", file=sys.stderr)
        return 1

    raw_arg = args.terms_json.strip()
    if Path(raw_arg).is_file():
        payload = json.loads(Path(raw_arg).read_text(encoding="utf-8", errors="replace"))
    else:
        payload = json.loads(raw_arg)

    items = payload.get("new_terms", payload) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        print("Error: terms JSON must be a list or {\"new_terms\": [...]}", file=sys.stderr)
        return 1

    text = glossary_path.read_text(encoding="utf-8", errors="replace")
    existing_ko: set[str] = set()
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|") and not s.startswith("|---") and not s.startswith("| ---"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if cells and cells[0] and cells[0] != "ต้นฉบับ":
                existing_ko.add(cells[0].lower())

    section_headers = {
        "character": "## 1. ตัวละคร",
        "org": "## 2. องค์กร / สถานที่ / ระบบในเรื่อง",
        "place": "## 2. องค์กร / สถานที่ / ระบบในเรื่อง",
        "title": "## 3. ยศ / ตำแหน่ง / คำเรียก (ตรึงคำแปล)",
        "term": "## 4. ศัพท์เฉพาะ / ไอเทม / แนวคิดที่ซ้ำบ่อย",
    }

    by_section: dict[str, list[str]] = {h: [] for h in set(section_headers.values())}
    added: list[str] = []
    skipped: list[str] = []

    for entry in items:
        if not isinstance(entry, dict):
            continue
        ko = str(entry.get("ko") or entry.get("raw") or entry.get("source") or "").strip()
        th = str(entry.get("th") or entry.get("thai") or entry.get("target") or "").strip()
        note = str(entry.get("note") or entry.get("desc") or "").strip().replace("|", "/")
        pronoun = str(entry.get("pronoun") or "-").strip().replace("|", "/")
        cat = str(entry.get("category") or entry.get("type") or "term").strip().lower()
        if not ko or not th:
            continue
        if ko.lower() in existing_ko:
            skipped.append(ko)
            continue
        existing_ko.add(ko.lower())
        added.append(f"{ko} → {th}")

        sec = section_headers.get(cat, section_headers["term"])
        ko_clean = ko.replace("|", "/")
        th_clean = th.replace("|", "/")
        if sec == section_headers["character"]:
            row = f"| {ko_clean} | {th_clean} | {pronoun} | {note} |"
        else:
            row = f"| {ko_clean} | {th_clean} | {note} |"
        by_section[sec].append(row)

    if added:
        lines = text.splitlines()
        out_lines: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if line.strip().startswith("> อัปเดตล่าสุด:"):
                line = f"> อัปเดตล่าสุด: {date.today().isoformat()}"
            out_lines.append(line)

            matched_sec = next((h for h in by_section if line.strip().startswith(h) and by_section[h]), None)
            if matched_sec:
                # Copy table header and separator, skip empty placeholder rows, insert new rows at end of table
                j = i + 1
                while j < len(lines) and not lines[j].strip().startswith("---"):
                    stripped = lines[j].strip()
                    is_empty_row = stripped.startswith("|") and all(c.strip() == "" for c in stripped.strip("|").split("|"))
                    if not is_empty_row:
                        out_lines.append(lines[j])
                    j += 1
                out_lines.extend(by_section[matched_sec])
                by_section[matched_sec] = []
                i = j
                continue
            i += 1

        glossary_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    result = {"added_count": len(added), "added": added, "skipped_count": len(skipped), "skipped": skipped}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    project_dir = Path(args.dir).resolve()
    if not project_dir.is_dir():
        print(f"Error: directory not found: {project_dir}", file=sys.stderr)
        return 1

    detected = find_project_dirs(project_dir)
    raw_dir: Path | None = detected["raw_dir"]
    output_dir: Path | None = detected["output_dir"]

    raw_map = index_chapters(raw_dir)
    out_map = index_chapters(output_dir)
    output_pattern = infer_output_pattern(output_dir)

    raw_samples = sorted(raw_map.values(), key=lambda p: natural_sort_key(p.name))[-3:]
    out_samples = sorted(out_map.values(), key=lambda p: natural_sort_key(p.name))[-3:]

    missing_chapters = sorted(set(raw_map.keys()) - set(out_map.keys()))

    info = {
        "project_dir": str(project_dir),
        "raw_dir": str(raw_dir) if raw_dir else None,
        "output_dir": str(output_dir) if output_dir else None,
        "output_pattern": output_pattern,
        "glossary_path": str(detected["glossary_path"]) if detected["glossary_path"] else None,
        "note_path": str(detected["note_path"]) if detected["note_path"] else None,
        "readme_path": str(detected["readme_path"]) if detected["readme_path"] else None,
        "instruction_path": str(detected["instruction_path"]) if detected["instruction_path"] else None,
        "raw_count": len(raw_map),
        "raw_range": [min(raw_map), max(raw_map)] if raw_map else [],
        "translated_count": len(out_map),
        "translated_range": [min(out_map), max(out_map)] if out_map else [],
        "missing_chapters_count": len(missing_chapters),
        "next_untranslated": missing_chapters[:10],
        "raw_markers": detect_markers(raw_samples),
        "translated_markers": detect_markers(out_samples),
    }

    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    print(f"Project:      {info['project_dir']}")
    print(f"Raw Dir:      {info['raw_dir']} ({info['raw_count']} chapters, range {info['raw_range']})")
    print(f"Output Dir:   {info['output_dir']} ({info['translated_count']} chapters, range {info['translated_range']})")
    print(f"Name Pattern: {info['output_pattern']}")
    print(f"Glossary:     {info['glossary_path']}")
    print(f"Note:         {info['note_path']}")
    print(f"Instruction:  {info['instruction_path']}")
    print(f"Raw Markers:  {info['raw_markers']}")
    print(f"Thai Markers: {info['translated_markers']}")
    if info["next_untranslated"]:
        print(f"Next Untranslated: {info['next_untranslated']}")
    return 0


GENERIC_KO_TITLES = {"검사", "의원", "회장", "사장", "부장", "대표", "할머니", "어머니", "형사", "차장", "수사관"}


def parse_glossary_terms(glossary_path: Path | None) -> list[tuple[str, list[str]]]:
    """Extract (korean_term, [thai_variants]) pairs from markdown glossary tables."""
    if not glossary_path or not glossary_path.is_file():
        return []
    text = glossary_path.read_text(encoding="utf-8", errors="replace")
    terms: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|") or s.startswith("|---") or s.startswith("| ---"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        raw_col, thai_col = cells[0], cells[1]
        if raw_col in ("ต้นฉบับ", "") or thai_col in ("ไทย", "ไทย (คำที่ตรึง)", ""):
            continue

        # Strip parenthetical explanations before extracting primary Korean terms
        raw_primary = re.sub(r"\([^)]*\)", "", raw_col)
        ko_parts: list[str] = []
        for seg in raw_primary.split("/"):
            ko_matches = re.findall(r"[\uAC00-\uD7A3]{2,}(?:\s+[\uAC00-\uD7A3]{2,})*", seg)
            for km in ko_matches:
                km = km.strip()
                if km not in GENERIC_KO_TITLES:
                    ko_parts.append(km)
        if not ko_parts:
            continue

        # Clean markdown bold and split Thai alternatives
        clean_thai = re.sub(r"\*\*|__|~~|`|★", "", thai_col)
        clean_thai = re.sub(r"—.*$", "", clean_thai).strip()
        variants: list[str] = []
        for chunk in re.split(r"[/,()]", clean_thai):
            c = chunk.strip().rstrip(".…")
            if len(c) >= 3 and re.search(r"[ก-๙]", c) and not c.startswith("เช่น"):
                variants.append(c)
        if variants:
            for ko in ko_parts:
                terms.append((ko, variants))
    return terms


def split_paragraphs(text: str) -> list[str]:
    """Split text into non-empty paragraphs, dropping standalone chapter title/end marks."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    if blocks and re.match(r"^(?:\d+화|ตอนที่\s*\d+|Chapter\s*\d+)$", blocks[0], re.IGNORECASE):
        blocks = blocks[1:]
    if blocks and blocks[-1] == "■":
        blocks = blocks[:-1]
    return blocks


def qc_single_file(
    tr_path: Path,
    raw_path: Path | None,
    glossary_terms: list[tuple[str, list[str]]],
) -> dict[str, Any]:
    """Run read-only quality checks on one translated chapter."""
    text = tr_path.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    warnings: list[str] = []
    error_types: set[str] = set()
    error_lines: set[int] = set()
    lines_all = text.splitlines()

    # 1. Invisible chars
    inv_matches = INVISIBLE_CHARS_RE.findall(text)
    if inv_matches:
        errors.append(f"Found {len(inv_matches)} invisible zero-width character(s)")
        error_types.add("invisible")

    # 2. Hangul leaks
    hangul_lines: list[str] = []
    kana_lines: list[str] = []
    for idx, line in enumerate(text.splitlines(), 1):
        if HANGUL_RE.search(line):
            hangul_lines.append(f"L{idx}: {line.strip()[:60]}")
        if JAPANESE_KANA_RE.search(line):
            kana_lines.append(f"L{idx}: {line.strip()[:60]}")
    if hangul_lines:
        errors.append(f"Residual Hangul on {len(hangul_lines)} line(s): {hangul_lines[:3]}")
        error_types.add("hangul")
        error_lines.update(int(h.split(":", 1)[0][1:]) for h in hangul_lines)
    if kana_lines:
        warnings.append(f"Japanese kana on {len(kana_lines)} line(s) (verify if intentional): {kana_lines[:2]}")

    # 3. AI artifacts
    for label, pat in AI_ARTIFACT_PATTERNS:
        m = pat.search(text)
        if m:
            errors.append(f"Suspected AI artifact ({label}): {m.group(0)!r}")
            error_types.add("artifact")
            for idx, line in enumerate(lines_all, 1):
                if pat.search(line):
                    error_lines.add(idx)
    if text.rstrip().endswith("■"):
        warnings.append("Trailing '■' marker at end of file")

    # 4. Quote & bracket balance
    for open_q, close_q in [("“", "”"), ("『", "』"), ("《", "》"), ("[", "]")]:
        c_open = text.count(open_q)
        c_close = text.count(close_q)
        if c_open != c_close:
            bad = [i for i, ln in enumerate(lines_all, 1) if ln.count(open_q) != ln.count(close_q)]
            errors.append(
                f"Unbalanced {open_q}...{close_q}: {c_open} open vs {c_close} close (lines {bad[:8]})"
            )
            error_types.add("quote_balance")
            error_lines.update(bad[:20])

    # Single quotes: ignore English apostrophes like Lockhart's / don't
    sq_text = re.sub(r"(?<=[A-Za-z])’(?=[A-Za-z])", "", text)
    c_sq_open = sq_text.count("‘")
    c_sq_close = sq_text.count("’")
    if c_sq_open != c_sq_close:
        warnings.append(f"Unbalanced ‘...’ (excluding English apostrophes): {c_sq_open} open vs {c_sq_close} close")

    # 5. Paragraph alignment vs raw
    raw_text = None
    if raw_path and raw_path.is_file():
        raw_text = strip_invisible(raw_path.read_text(encoding="utf-8", errors="replace"))
        raw_paras = split_paragraphs(raw_text)
        tr_paras = split_paragraphs(text)
        if len(raw_paras) >= 10:
            diff = abs(len(tr_paras) - len(raw_paras))
            ratio = diff / len(raw_paras)
            if ratio > 0.10 and diff >= 3:
                errors.append(
                    f"Paragraph mismatch vs raw (>10%): translated={len(tr_paras)} vs raw={len(raw_paras)}"
                )
                error_types.add("paragraph")
            elif diff >= 2:
                warnings.append(f"Paragraph count differs vs raw: translated={len(tr_paras)} vs raw={len(raw_paras)}")

        # 5b. Dialogue count: translated speech must not be fewer than raw speech
        raw_q = count_dialogue(raw_text, raw_side=True)
        tr_q = count_dialogue(text, raw_side=False)
        if raw_q > 0 and tr_q < raw_q:
            errors.append(f"Missing dialogue vs raw: translated quotes={tr_q} < raw quotes={raw_q}")
            error_types.add("dialogue")

        # 5c. Ellipsis count (warning only)
        raw_e = len(ELLIPSIS_RE.findall(raw_text))
        tr_e = len(ELLIPSIS_RE.findall(text))
        if abs(raw_e - tr_e) > max(2, int(raw_e * 0.10)):
            warnings.append(f"Ellipsis count differs vs raw: translated={tr_e} vs raw={raw_e}")

    # 6. Glossary check (only when raw contains Korean term >= 2 times)
    if raw_text and glossary_terms:
        missing_glossary: list[str] = []
        for ko, thai_variants in glossary_terms:
            if raw_text.count(ko) >= 2:
                if not any(v in text for v in thai_variants):
                    missing_glossary.append(f"{ko} -> expected one of {thai_variants[:2]}")
        if missing_glossary:
            warnings.append(f"Possible Glossary mismatch ({len(missing_glossary)}): {missing_glossary[:4]}")

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "file": str(tr_path),
        "name": tr_path.name,
        "raw": str(raw_path) if raw_path else None,
        "status": status,
        "errors": errors,
        "warnings": warnings,
        # "content" = paragraph/dialogue loss (needs whole-chapter fix); otherwise line-local fixes suffice
        "fix_scope": "content" if error_types & {"paragraph", "dialogue"} else ("local" if errors else "none"),
        "error_types": sorted(error_types),
        "error_lines": sorted(error_lines),
    }


ELLIPSIS_RE = re.compile(r"\.{2,}|…+")


def count_dialogue(text: str, raw_side: bool) -> int:
    """Count spoken-dialogue quote openings. Translation side also accepts project markers converted from raw quotes."""
    n = text.count("“") + text.count('"') // 2 + text.count("「")
    if not raw_side:
        n += text.count("『") + text.count("《")
    return n


# ---------------------------------------------------------------------------
# Token-saving context builder (filtered compact Glossary + trimmed project notes)
# ---------------------------------------------------------------------------

HANGUL_TERM_RE = re.compile(r"[\uAC00-\uD7A3]{2,}(?:\s+[\uAC00-\uD7A3]{2,})*")
DO_NOT_HEAD_RE = re.compile(r"\[DO NOT\]|ข้อห้าม|ห้ามแก้|DO NOT", re.IGNORECASE)
CHAR_HEAD_RE = re.compile(r"ตัวละคร|character", re.IGNORECASE)
NOTE_KEEP_RE = re.compile(r"สเปก|เครื่องหมาย|POV|มุมมอง|กฎ|ห้าม|มุก|สไตล์|style|สำนวน|โทน|น้ำเสียง|สรรพนาม|ตัวละคร", re.IGNORECASE)
NOTE_DROP_RE = re.compile(r"สถานะ|status|log|ความคืบหน้า|progress|checkpoint|ประวัติ|history|โฟลเดอร์|ไฟล์", re.IGNORECASE)


def _clean_cell(c: str) -> str:
    return re.sub(r"\*\*|__|`", "", c).strip()


def build_compact_glossary(glossary_text: str, raw_text: str | None) -> tuple[str, int, int]:
    """Return (compact_text, total_entries, sent_entries).

    Keeps a row when: it is tagged ★, it is in the [DO NOT] section, or one of its Korean keys
    appears in raw_text (character rows also match on the 2-syllable given name).
    raw_text=None keeps every row (compact formatting only).
    """
    section = ""
    out: list[str] = []
    cur_head_written = ""
    total = sent = 0

    def emit(line: str) -> None:
        nonlocal cur_head_written
        if section and cur_head_written != section:
            out.append(f"# {section}")
            cur_head_written = section
        out.append(line)

    for line in glossary_text.splitlines():
        s = line.strip()
        if not s or s.startswith(">") or s == "---" or s.startswith("<!--"):
            continue
        if s.startswith("#"):
            if s.startswith("# ") and not s.startswith("##"):
                continue  # document title
            section = re.sub(r"^#+\s*(?:\d+\.\s*)?", "", s).strip()
            continue
        is_dont = bool(DO_NOT_HEAD_RE.search(section))
        if s.startswith("|"):
            if re.match(r"^\|\s*:?-{2,}", s):
                continue
            cells = [_clean_cell(c) for c in s.strip("|").split("|")]
            if len(cells) < 2 or cells[0] in ("ต้นฉบับ", "Korean", "เกาหลี") or cells[1].startswith("ไทย"):
                continue
            if not any(cells):
                continue
            total += 1
            starred = "★" in s
            keep = raw_text is None or starred or is_dont
            if not keep:
                keys = HANGUL_TERM_RE.findall(re.sub(r"\([^)]*\)", "", cells[0])) or [cells[0]]
                for k in keys:
                    k = k.strip()
                    if k and k in raw_text:
                        keep = True
                        break
                    if CHAR_HEAD_RE.search(section) and re.fullmatch(r"[\uAC00-\uD7A3]{3}", k) and k[1:] in raw_text:
                        keep = True
                        break
            if keep:
                sent += 1
                rest = [c for c in cells[2:] if c]
                emit(f"{cells[0]}={cells[1]}" + ("|" + "|".join(rest) if rest else ""))
            continue
        # Non-table lines (bullets / free text)
        if s.startswith(("- ", "* ", "• ")) or re.match(r"^\d+\.\s", s):
            body = re.sub(r"^(?:[-*•]|\d+\.)\s+", "", s)
            if re.fullmatch(r"\[?เช่น.*\]?", body) or not body:
                continue
            has_ko = HANGUL_TERM_RE.findall(body)
            if has_ko:
                total += 1
            keep = raw_text is None or is_dont or "★" in body or "ห้าม" in body
            if not keep and has_ko:
                keep = any(k in raw_text for k in has_ko)
            if keep:
                if has_ko:
                    sent += 1
                emit("- " + _clean_cell(body))
    return "\n".join(out).strip(), total, sent


def extract_note_rules(note_text: str, max_chars: int = 6000) -> str:
    """Keep only style/POV/punctuation/do-not sections of โน๊ต.md; drop status, logs, paths."""
    if not re.search(r"(?m)^##\s", note_text):
        return note_text[:max_chars].strip()
    keep_lines: list[str] = []
    keep = False
    skip_sub_indent: int | None = None
    for line in note_text.splitlines():
        s = line.strip()
        if re.match(r"^#{2,3}\s", s):
            head = re.sub(r"^#+\s*", "", s)
            if s.startswith("## "):
                keep = bool(NOTE_KEEP_RE.search(head)) and not re.search(r"สถานะ|status|log|progress", head, re.I)
            elif keep:
                keep_sub = not NOTE_DROP_RE.search(head)
                if not keep_sub:
                    continue
            if keep:
                keep_lines.append(s)
            continue
        if s.startswith("# ") and not s.startswith("##"):
            continue
        if not keep or not s or s == "---" or s.startswith(">"):
            continue
        indent = len(line) - len(line.lstrip())
        if skip_sub_indent is not None:
            if indent > skip_sub_indent:
                continue
            skip_sub_indent = None
        if re.fullmatch(r"(?:[-*]\s+)?\*\(.*\)\*", s):
            continue  # template hint
        if ":" in s and s.startswith(("-", "*")) and NOTE_DROP_RE.search(s.split(":", 1)[0]):
            skip_sub_indent = indent
            continue
        keep_lines.append(line.rstrip())
    out = "\n".join(keep_lines).strip()
    return out[:max_chars] if out else note_text[:max_chars].strip()


def cmd_context(args: argparse.Namespace) -> int:
    detected = find_project_dirs(Path(args.dir).resolve()) if args.dir else {}
    glossary_path = Path(args.glossary) if args.glossary else detected.get("glossary_path")
    note_path = Path(args.note) if args.note else detected.get("note_path")

    raw_text: str | None = None
    if args.raw:
        raw_text = ""
        for rp in args.raw:
            p = Path(rp)
            if p.is_file():
                raw_text += strip_invisible(p.read_text(encoding="utf-8", errors="replace")) + "\n"

    glossary_full = ""
    if glossary_path and Path(glossary_path).is_file():
        glossary_full = strip_invisible(Path(glossary_path).read_text(encoding="utf-8", errors="replace"))
    compact, total, sent = build_compact_glossary(glossary_full, raw_text)
    if glossary_full.strip() and total == 0:
        compact = glossary_full[:24000]  # unknown format: fall back to raw file

    note_full = ""
    if note_path and Path(note_path).is_file():
        note_full = strip_invisible(Path(note_path).read_text(encoding="utf-8", errors="replace"))
    notes = extract_note_rules(note_full) if note_full else ""

    payload = {
        "glossary": compact,
        "glossary_total": total,
        "glossary_sent": sent,
        "glossary_chars_full": len(glossary_full),
        "glossary_chars_sent": len(compact),
        "notes": notes,
        "notes_chars_full": len(note_full),
        "notes_chars_sent": len(notes),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Glossary: {sent}/{total} entries, {len(compact)}/{len(glossary_full)} chars")
        print(f"Notes: {len(notes)}/{len(note_full)} chars\n")
        print("=== GLOSSARY ===\n" + compact + "\n\n=== NOTES ===\n" + notes)
    return 0


def resolve_translated_files(
    dir_arg: str | None,
    chapters_arg: str | None,
    files_arg: list[str] | None,
) -> tuple[list[Path], dict[str, Any]]:
    """Resolve target translated files from --dir/--chapters/--files options."""
    detected: dict[str, Any] = {}
    selected: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            selected.append(rp)

    if dir_arg:
        project_dir = Path(dir_arg).resolve()
        detected = find_project_dirs(project_dir)
        out_dir = detected.get("output_dir")
        if out_dir is None and project_dir.is_dir() and any(
            f.is_file() and f.suffix.lower() in (".txt", ".md") for f in project_dir.iterdir()
        ):
            out_dir = project_dir
        out_map = index_chapters(out_dir)
        if chapters_arg:
            for ch in sorted(parse_chapter_spec(chapters_arg)):
                if ch in out_map:
                    _add(out_map[ch])
        elif not files_arg:
            if out_map:
                for ch in sorted(out_map):
                    _add(out_map[ch])
            elif out_dir:
                for p in collect_text_files(out_dir):
                    _add(p)

    if files_arg:
        for fp in files_arg:
            p = Path(fp).resolve()
            if p.is_file():
                _add(p)

    return selected, detected


def cmd_qc(args: argparse.Namespace) -> int:
    selected_files, detected = resolve_translated_files(args.dir, args.chapters, args.files)
    glossary_path: Path | None = detected.get("glossary_path")
    raw_map = index_chapters(detected.get("raw_dir")) if detected else {}
    files_to_check: list[tuple[Path, Path | None]] = []
    for p in selected_files:
        num = extract_chapter_num(p.name)
        files_to_check.append((p, raw_map.get(num) if num is not None else None))

    if not files_to_check:
        print("No translated files matched for QC.", file=sys.stderr)
        return 1

    glossary_terms = parse_glossary_terms(glossary_path)
    results = [qc_single_file(tr, raw, glossary_terms) for tr, raw in files_to_check]
    has_errors = any(r["status"] == "FAIL" for r in results)

    if args.json:
        payload = {
            "checked": len(results),
            "passed": sum(1 for r in results if r["status"] == "PASS"),
            "warned": sum(1 for r in results if r["status"] == "WARN"),
            "failed": sum(1 for r in results if r["status"] == "FAIL"),
            "has_errors": has_errors,
            "results": results,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    for r in results:
        print(f"[{r['status']}] {r['name']}")
        for e in r["errors"]:
            print(f"   ERROR: {e}")
        for w in r["warnings"]:
            print(f"   WARN:  {w}")
    passed = sum(1 for r in results if r["status"] == "PASS")
    warned = sum(1 for r in results if r["status"] == "WARN")
    failed = sum(1 for r in results if r["status"] == "FAIL")
    print(f"\nQC Summary: {len(results)} checked | PASS={passed} | WARN={warned} | FAIL={failed}")
    return 0


def collect_text_files(input_path: Path) -> list[Path]:
    """Collect .md and .txt files from a file or directory in natural sort order."""
    if input_path.is_file():
        return [input_path]
    if input_path.is_dir():
        return sorted(
            [f for f in input_path.iterdir() if f.is_file() and f.suffix.lower() in (".md", ".txt")],
            key=lambda p: natural_sort_key(p.name),
        )
    return []


def is_heading_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    return any(p.match(s) for p in HEADING_PATTERNS)


def cmd_ocr_inspect(args: argparse.Namespace) -> int:
    target = Path(args.input).resolve()
    files = collect_text_files(target)
    if not files:
        print(f"No .md/.txt files found at: {target}", file=sys.stderr)
        return 1

    rows = []
    for f in files:
        raw = f.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()
        paras = [b for b in re.split(r"\n\s*\n", raw.strip()) if b.strip()]
        headings = [l.strip()[:50] for l in lines if is_heading_line(l)]
        page_nums = sum(1 for l in lines if PAGE_NUMBER_RE.match(l.strip()))
        inv = len(INVISIBLE_CHARS_RE.findall(raw))
        broken = 0
        for i in range(len(lines) - 1):
            cur = lines[i].strip()
            nxt = lines[i + 1].strip()
            if cur and nxt and not is_heading_line(cur) and not cur.endswith(TERMINAL_PUNCT):
                broken += 1
        rows.append({
            "name": f.name,
            "path": str(f),
            "size_kb": round(f.stat().st_size / 1024, 1),
            "lines": len(lines),
            "paragraphs": len(paras),
            "headings_count": len(headings),
            "sample_headings": headings[:5],
            "page_number_lines": page_nums,
            "broken_line_wraps": broken,
            "invisible_chars": inv,
        })

    if args.json:
        print(json.dumps({"files": rows, "total_files": len(rows)}, ensure_ascii=False, indent=2))
        return 0

    print(f"OCR Inspect: {target} ({len(rows)} file(s))\n")
    print(f"{'File':<32} {'KB':>7} {'Lines':>7} {'Paras':>7} {'Headings':>8} {'PageNum':>7} {'Broken':>7}")
    print("-" * 82)
    for r in rows:
        name_disp = (r["name"][:29] + "...") if len(r["name"]) > 32 else r["name"]
        print(
            f"{name_disp:<32} {r['size_kb']:>7.1f} {r['lines']:>7} {r['paragraphs']:>7} "
            f"{r['headings_count']:>8} {r['page_number_lines']:>7} {r['broken_line_wraps']:>7}"
        )
    return 0


def preclean_ocr_text(text: str) -> str:
    """Strip OCR page-number noise, invisible chars, and rejoin broken mid-sentence wraps."""
    text = strip_invisible(text)
    filtered: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped and PAGE_NUMBER_RE.match(stripped):
            continue
        filtered.append(line)

    joined: list[str] = []
    buf = ""
    for line in filtered:
        s = line.strip()
        if not s:
            if buf:
                joined.append(buf)
                buf = ""
            continue
        heading = is_heading_line(s)
        starts_dialogue = s.startswith(DIALOGUE_STARTS)
        if heading:
            if buf:
                joined.append(buf)
                buf = ""
            joined.append(s)
            continue
        if starts_dialogue and buf:
            joined.append(buf)
            buf = s
        elif buf:
            buf = f"{buf} {s}"
        else:
            buf = s

        if buf.endswith(TERMINAL_PUNCT):
            joined.append(buf)
            buf = ""

    if buf:
        joined.append(buf)
    return "\n\n".join(joined) + ("\n" if joined else "")


def cmd_ocr_preclean(args: argparse.Namespace) -> int:
    in_path = Path(args.input).resolve()
    out_dir = Path(args.output).resolve()
    files = collect_text_files(in_path)
    if not files:
        print(f"No .md/.txt files found at: {in_path}", file=sys.stderr)
        return 1
    if in_path.is_dir() and in_path == out_dir:
        print("Error: --output must be a separate staging directory from --input to avoid overwriting originals.", file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    for f in files:
        cleaned = preclean_ocr_text(f.read_text(encoding="utf-8", errors="replace"))
        (out_dir / f.name).write_text(cleaned, encoding="utf-8")
    print(f"Pre-cleaned {len(files)} file(s) -> {out_dir}")
    return 0


def cmd_clean_text(args: argparse.Namespace) -> int:
    in_path = Path(args.input).resolve()
    out_dir = Path(args.output).resolve()
    files = collect_text_files(in_path)
    if not files:
        print(f"No .md/.txt files found at: {in_path}", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in files:
        cleaned = strip_invisible(f.read_text(encoding="utf-8", errors="replace"))
        (out_dir / f.name).write_text(cleaned, encoding="utf-8")
    print(f"Cleaned invisible chars in {len(files)} file(s) -> {out_dir}")
    return 0


def split_by_headings_list(text: str) -> list[str]:
    """Split text into sections at detected chapter headings."""
    lines = text.split("\n")
    sections: list[list[str]] = []
    cur: list[str] = []
    for line in lines:
        if is_heading_line(line) and any(x.strip() for x in cur):
            sections.append(cur)
            cur = [line]
        else:
            cur.append(line)
    if any(x.strip() for x in cur):
        sections.append(cur)
    return ["\n".join(sec).strip() for sec in sections if "\n".join(sec).strip()]


def split_section_by_size(section: str, max_bytes: int) -> list[str]:
    """Split a section larger than max_bytes into balanced chunks along blank paragraph boundaries."""
    raw_bytes = section.encode("utf-8")
    if len(raw_bytes) <= max_bytes:
        return [section]

    paras = [p.strip() for p in re.split(r"\n\s*\n", section.strip()) if p.strip()]
    if len(paras) <= 1:
        return [section]

    num_parts = math.ceil(len(raw_bytes) / max_bytes)
    target_bytes = len(raw_bytes) / num_parts

    chunks: list[str] = []
    cur_paras: list[str] = []
    cur_bytes = 0

    for idx, p in enumerate(paras):
        p_bytes = len((p + "\n\n").encode("utf-8"))
        remaining_parts = num_parts - len(chunks) - 1
        remaining_paras = len(paras) - idx
        if cur_paras and (cur_bytes + p_bytes > max_bytes or (remaining_parts > 0 and cur_bytes >= target_bytes and remaining_paras > remaining_parts)):
            chunks.append("\n\n".join(cur_paras))
            cur_paras = [p]
            cur_bytes = p_bytes
        else:
            cur_paras.append(p)
            cur_bytes += p_bytes

    if cur_paras:
        chunks.append("\n\n".join(cur_paras))
    return chunks


def cmd_split(args: argparse.Namespace) -> int:
    in_path = Path(args.input).resolve()
    out_dir = Path(args.output).resolve()
    files = collect_text_files(in_path)
    if not files:
        print(f"No .md/.txt files found at: {in_path}", file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    max_bytes = int(args.max_kb * 1024) if args.max_kb and args.max_kb > 0 else 0

    written: list[Path] = []
    seq = 1
    for f in files:
        text = strip_invisible(f.read_text(encoding="utf-8", errors="replace")).strip()
        if not text:
            continue
        sections = split_by_headings_list(text) if args.by_headings else [text]
        final_chunks: list[str] = []
        for sec in sections:
            if max_bytes > 0:
                final_chunks.extend(split_section_by_size(sec, max_bytes))
            else:
                final_chunks.append(sec)

        stem_clean = re.sub(r"^\d+_", "", f.stem)
        ext = f.suffix or ".md"
        for part_idx, chunk in enumerate(final_chunks, 1):
            suffix = f"_part{part_idx}" if len(final_chunks) > 1 and not args.by_headings else ""
            out_name = f"{seq:03d}_{stem_clean}{suffix}{ext}"
            out_file = out_dir / out_name
            out_file.write_text(chunk.strip() + "\n", encoding="utf-8")
            written.append(out_file)
            seq += 1

    print(f"Split {len(files)} file(s) into {len(written)} file(s) -> {out_dir}")
    return 0


def is_divider_line(line: str) -> bool:
    """Return True if a line is a scene-break divider marker (novelHub-compatible)."""
    s = line.strip()
    if not s:
        return False
    compact = re.sub(r"\s+", "", s)
    if s != "⸻" and len(compact) < 2 and not re.match(r"^■+$", s):
        return False
    return any(p.match(s) for p in DIVIDER_PATTERNS)


def is_preformatted_line(line: str) -> bool:
    """Return True if a line is an ASCII box-drawing or pipe-table line (must stay flush-left)."""
    s = line.strip()
    if not s:
        return False
    return bool(BOX_DRAWING_RE.search(line) or PIPE_TABLE_RE.match(s))


def is_format_heading_line(line: str) -> bool:
    """Return True if a line is a chapter/section heading that should remain flush-left."""
    s = line.strip()
    if not s:
        return False
    return any(p.match(s) for p in FORMAT_HEADING_PATTERNS)


def ensure_chapter_heading(text: str, chapter_num: int | None, pad: int = 3) -> str:
    """Ensure line 1 starts flush-left with 'ตอนที่ 00n' (preserving any title on the same line), followed by a blank line."""
    if chapter_num is None:
        return text
    cleaned = strip_invisible(text)
    lines = cleaned.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    label = f"ตอนที่ {chapter_num:0{pad}d}"
    if not lines:
        return f"{label}\n"

    first = lines[0].strip()
    m = re.match(r"^ตอนที่\s*(\d+)(.*)$", first)
    if m:
        suffix = m.group(2)
        lines[0] = f"{label}{suffix}"
        if len(lines) > 1 and lines[1].strip() != "":
            lines.insert(1, "")
    else:
        lines = [label, "", *lines]
    return "\n".join(lines)


def format_text_indent(text: str, spaces: int = 8) -> str:
    """Indent body paragraphs by `spaces` spaces while keeping headings, dividers, preformatted blocks, and blank lines flush-left (idempotent)."""
    cleaned = strip_invisible(text)
    indent = " " * max(0, spaces)
    out_lines: list[str] = []
    for raw_line in cleaned.split("\n"):
        s = raw_line.strip()
        if not s:
            out_lines.append("")
        elif is_format_heading_line(s) or is_divider_line(s) or is_preformatted_line(raw_line):
            out_lines.append(raw_line.rstrip() if is_preformatted_line(raw_line) else s)
        else:
            out_lines.append(f"{indent}{s}")
    while out_lines and out_lines[-1] == "":
        out_lines.pop()
    return "\n".join(out_lines) + "\n" if out_lines else ""


def cmd_format(args: argparse.Namespace) -> int:
    """Format translated chapters with idempotent leading-space paragraph indentation."""
    if args.spaces < 0:
        print("Error: --spaces must be >= 0.", file=sys.stderr)
        return 1

    files_to_format, _ = resolve_translated_files(args.dir, args.chapters, args.files)
    if not files_to_format:
        print("No translated files matched for formatting.", file=sys.stderr)
        return 1

    out_dir = Path(args.output).resolve() if args.output else None
    if out_dir and not args.dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    changed_count = 0
    for src in files_to_format:
        original = src.read_text(encoding="utf-8", errors="replace")
        prepared = original
        if not getattr(args, "no_chapter_heading", False):
            ch_num = extract_chapter_num(src.name)
            prepared = ensure_chapter_heading(prepared, ch_num)
        formatted = format_text_indent(prepared, spaces=args.spaces)
        dst = (out_dir / src.name) if out_dir else src
        changed = (formatted != original) or (dst != src and not dst.exists())
        if changed:
            changed_count += 1
        if not args.dry_run and (formatted != original or dst != src):
            dst.write_text(formatted, encoding="utf-8")
        results.append({
            "file": str(src),
            "output": str(dst),
            "name": src.name,
            "changed": changed,
        })

    if args.json:
        print(json.dumps({
            "formatted": len(results),
            "changed": changed_count,
            "unchanged": len(results) - changed_count,
            "spaces": args.spaces,
            "dry_run": bool(args.dry_run),
            "in_place": out_dir is None,
            "files": results,
        }, ensure_ascii=False, indent=2))
        return 0

    mode = "DRY-RUN" if args.dry_run else ("COPY" if out_dir else "IN-PLACE")
    print(
        f"Format ({mode}, {args.spaces} spaces): {len(results)} file(s) checked | "
        f"changed={changed_count} | unchanged={len(results) - changed_count}"
    )
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    """Create a standard novel project folder from global skill templates."""
    target_dir = Path(args.dir).resolve()
    resources_dir = Path(__file__).resolve().parent.parent / "resources"
    title = (args.title or target_dir.name).strip()
    today_str = date.today().isoformat()

    for sub in ("raw_ocr", "raw", "แปล"):
        (target_dir / sub).mkdir(parents=True, exist_ok=True)

    template_map = {
        "readme_template.md": "README.md",
        "usage_guide_template.md": "วิธีใช้งาน.md",
        "note_template.md": "โน๊ต.md",
        "glossary_template.md": "Glossary.md",
        "qc_log_template.md": "QC_log.md",
    }

    created: list[str] = []
    skipped: list[str] = []
    for src_name, dst_name in template_map.items():
        src_path = resources_dir / src_name
        dst_path = target_dir / dst_name
        if dst_path.exists() and not args.force:
            skipped.append(dst_name)
            continue
        content = src_path.read_text(encoding="utf-8")
        if not args.keep_placeholders:
            content = content.replace("[ชื่อเรื่อง]", title).replace("YYYY-MM-DD", today_str)
        dst_path.write_text(content, encoding="utf-8")
        created.append(dst_name)

    print(f"Initialized novel project: {target_dir}")
    print(f"Subfolders: raw_ocr/, raw/, แปล/")
    print(f"Created: {created}")
    if skipped:
        print(f"Skipped existing: {skipped}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Korean-to-Thai novel translation & OCR tool")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Create a standard novel project folder from templates")
    p_init.add_argument("--dir", required=True, help="Target novel project directory")
    p_init.add_argument("--title", help="Novel title (defaults to target folder name)")
    p_init.add_argument("--keep-placeholders", action="store_true", help="Keep [ชื่อเรื่อง] and YYYY-MM-DD placeholders")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing template files")
    p_init.set_defaults(func=cmd_init)

    p_inspect = sub.add_parser("inspect", help="Inspect novel directory structure and conventions")
    p_inspect.add_argument("--dir", required=True, help="Novel project root directory")
    p_inspect.add_argument("--json", action="store_true", help="Output JSON")
    p_inspect.set_defaults(func=cmd_inspect)

    p_status = sub.add_parser("status", help="Zero-token project status & recommended next commands")
    p_status.add_argument("--dir", required=True, help="Novel project root directory")
    p_status.add_argument("--wave-size", type=int, default=30, help="Chapters per wave (default: 30)")
    p_status.add_argument("--json", action="store_true", help="Output JSON")
    p_status.set_defaults(func=cmd_status)

    p_app_g = sub.add_parser("append-glossary", help="Safely append new terms to Glossary.md without duplicates")
    p_app_g.add_argument("--glossary", required=True, help="Path to Glossary.md")
    p_app_g.add_argument("--terms-json", required=True, help="JSON file path or inline JSON string of new_terms")
    p_app_g.set_defaults(func=cmd_append_glossary)

    p_qc = sub.add_parser("qc", help="Run read-only QC on translated chapters")
    p_qc.add_argument("--dir", help="Novel project root directory")
    p_qc.add_argument("--chapters", help="Chapter range spec, e.g. 1-10,15")
    p_qc.add_argument("--files", nargs="*", help="Explicit translated file paths")
    p_qc.add_argument("--json", action="store_true", help="Output JSON")
    p_qc.set_defaults(func=cmd_qc)

    p_ctx = sub.add_parser("context", help="Build token-saving prompt context: filtered compact Glossary + trimmed notes")
    p_ctx.add_argument("--dir", help="Novel project root directory")
    p_ctx.add_argument("--raw", nargs="*", help="Raw chapter file(s) used to filter Glossary (omit = keep all rows)")
    p_ctx.add_argument("--glossary", help="Override Glossary.md path")
    p_ctx.add_argument("--note", help="Override โน๊ต.md path")
    p_ctx.add_argument("--json", action="store_true", help="Output JSON")
    p_ctx.set_defaults(func=cmd_context)

    p_format = sub.add_parser("format", help="Indent body paragraphs in translated chapters (idempotent)")
    p_format.add_argument("--dir", help="Novel project root (or แปล/) directory")
    p_format.add_argument("--chapters", help="Chapter range spec, e.g. 0-64, 1-10,15")
    p_format.add_argument("--files", nargs="*", help="Explicit translated file paths")
    p_format.add_argument("--spaces", type=int, default=8, help="Leading spaces per body paragraph (default: 8)")
    p_format.add_argument("--no-chapter-heading", action="store_true", help="Do not prepend/normalize 'ตอนที่ 00n' on line 1")
    p_format.add_argument("--output", help="Optional output directory (omit to edit in-place)")
    p_format.add_argument("--dry-run", action="store_true", help="Preview changes without writing files")
    p_format.add_argument("--json", action="store_true", help="Output JSON")
    p_format.set_defaults(func=cmd_format)

    p_clean = sub.add_parser("clean-text", help="Strip invisible Unicode characters from files")
    p_clean.add_argument("--input", required=True, help="Input file or directory")
    p_clean.add_argument("--output", required=True, help="Output directory")
    p_clean.set_defaults(func=cmd_clean_text)

    p_ocr_i = sub.add_parser("ocr-inspect", help="Inspect OCR raw files without modifying them")
    p_ocr_i.add_argument("--input", required=True, help="Input file or directory")
    p_ocr_i.add_argument("--json", action="store_true", help="Output JSON")
    p_ocr_i.set_defaults(func=cmd_ocr_inspect)

    p_ocr_p = sub.add_parser("ocr-preclean", help="Pure-Python pre-clean of OCR noise and broken wraps")
    p_ocr_p.add_argument("--input", required=True, help="Input file or directory")
    p_ocr_p.add_argument("--output", required=True, help="Output staging directory")
    p_ocr_p.set_defaults(func=cmd_ocr_preclean)

    p_split = sub.add_parser("split", help="Split prepared raw files by headings and/or max KB")
    p_split.add_argument("--input", required=True, help="Input file or directory")
    p_split.add_argument("--output", required=True, help="Output directory")
    p_split.add_argument("--max-kb", type=float, default=0.0, help="Target max KB per output file (0 = no size limit)")
    p_split.add_argument("--by-headings", action="store_true", help="Split at detected chapter headings")
    p_split.set_defaults(func=cmd_split)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
