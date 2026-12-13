"""Parallel full-novel Korean raw glossary entity & continuity extraction workflow for run_workflow."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

def _find_skill_root() -> Path:
    """Locate the novel-translate skill folder on any machine / install location."""
    if "__file__" in globals():
        return Path(__file__).resolve().parent.parent
    env = os.environ.get("NOVEL_TRANSLATE_ROOT")
    candidates = [Path(env)] if env else []
    cwd = Path.cwd()
    for base in (cwd, *cwd.parents):
        candidates.append(base / ".gemini" / "skills" / "novel-translate")
        candidates.append(base / ".agents" / "skills" / "novel-translate")
    candidates.append(Path.home() / ".gemini" / "config" / "skills" / "novel-translate")
    candidates.append(Path.home() / ".gemini" / "skills" / "novel-translate")
    for c in candidates:
        if (c / "SKILL.md").is_file():
            return c
    return candidates[-2]


SKILL_ROOT = _find_skill_root()
DEFAULT_TOOL = SKILL_ROOT / "scripts" / "novel_tool.py"
INVISIBLE_RE = re.compile(r"[\u2060\u2063\u200b\u200c\u200d\ufeff\u200e\u200f]")

ENTITY_SCHEMA = {
    "type": "object",
    "properties": {
        "characters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ko": {"type": "string"},
                    "aliases": {"type": "string"},
                    "role_note": {"type": "string"},
                    "chapters": {"type": "string"},
                    "speech_shift": {"type": "string"},
                },
                "required": ["ko", "aliases", "role_note", "chapters"],
            },
        },
        "places_orgs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ko": {"type": "string"},
                    "kind": {"type": "string"},
                    "note": {"type": "string"},
                    "chapters": {"type": "string"},
                },
                "required": ["ko", "kind", "note", "chapters"],
            },
        },
        "works_terms": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ko": {"type": "string"},
                    "kind": {"type": "string"},
                    "note": {"type": "string"},
                    "chapters": {"type": "string"},
                },
                "required": ["ko", "kind", "note", "chapters"],
            },
        },
        "continuity_notes": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["characters", "places_orgs", "works_terms", "continuity_notes"],
}


def run_tool_json(tool_path: Path, cli_args: list[str]) -> dict:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        [sys.executable, str(tool_path), *cli_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=True,
    )
    return json.loads(proc.stdout)


def extract_num(name: str):
    stem = Path(name).stem
    for pat in (
        re.compile(r"^(\d{1,5})(?:[_\-\s.]|$)"),
        re.compile(r"ตอนที่\s*(\d{1,5})"),
        re.compile(r"(\d{1,5})\s*화"),
        re.compile(r"(?:ch(?:apter)?|ep(?:isode)?)[_\-\s]*(\d{1,5})", re.IGNORECASE),
    ):
        m = pat.search(stem)
        if m:
            return int(m.group(1))
    nums = re.findall(r"\d+", stem)
    return int(nums[0]) if len(nums) == 1 else None


def parse_chapters_arg(val) -> list[int]:
    if isinstance(val, list):
        return [int(x) for x in val]
    out: list[int] = []
    for part in str(val).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            s, e = int(a.strip()), int(b.strip())
            if e < s:
                s, e = e, s
            out.extend(range(s, e + 1))
        else:
            out.append(int(part))
    return out


def extract_glossary_summary(glossary_path: Path | None, max_chars: int = 32000) -> str:
    if not glossary_path or not glossary_path.is_file():
        return "(none)"
    text = INVISIBLE_RE.sub("", glossary_path.read_text(encoding="utf-8", errors="replace"))
    lines: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|") and not s.startswith("|---") and not s.startswith("| ---"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) >= 2 and cells[0] not in ("ต้นฉบับ", ""):
                lines.append(f"{cells[0]} => {cells[1]}")
    summary = "\n".join(lines) if lines else "(none)"
    return summary[:max_chars] if len(summary) > max_chars else summary


phase("Prepare")
project_dir = Path(args["project_dir"]).resolve()
tool_path = Path(args.get("tool_path") or DEFAULT_TOOL)
chunk_size = int(args["chunk_size"]) if args.get("chunk_size") is not None else 15
wave_size = int(args["wave_size"]) if args.get("wave_size") is not None else 5
model_tier = args.get("model") or "flash"

inspect_info = run_tool_json(tool_path, ["inspect", "--dir", str(project_dir), "--json"])
raw_dir_val = args.get("raw_dir") or inspect_info.get("raw_dir")
if not raw_dir_val:
    raise RuntimeError(f"Raw directory not found in {project_dir}")
raw_dir = Path(raw_dir_val).resolve()
if not raw_dir.is_dir():
    raise RuntimeError(f"Raw directory does not exist: {raw_dir}")

glossary_val = args.get("glossary_path") or inspect_info.get("glossary_path")
glossary_path = Path(glossary_val).resolve() if glossary_val else None
out_json = Path(args.get("output_json") or (project_dir / "scratch" / "glossary_sync_entities.json")).resolve()

raw_index: dict[int, Path] = {}
for f in sorted(raw_dir.iterdir(), key=lambda p: p.name):
    if f.is_file() and f.suffix.lower() in (".md", ".txt"):
        num = extract_num(f.name)
        if num is not None and num not in raw_index:
            raw_index[num] = f

if not raw_index:
    raise RuntimeError(f"No raw chapter files found in {raw_dir}")

chapters_arg = args.get("chapters")
chapters_str = str(chapters_arg).strip().lower() if chapters_arg is not None else ""
if chapters_arg is None or chapters_str in ("", "all", "ทั้งหมด"):
    requested_nums = sorted(raw_index.keys())
else:
    requested_nums = [ch for ch in parse_chapters_arg(chapters_arg) if ch in raw_index]

if not requested_nums:
    raise RuntimeError(f"No matching raw chapters found for {chapters_arg!r} in {raw_dir}")

glossary_summary = extract_glossary_summary(glossary_path)
chunks = [requested_nums[i : i + chunk_size] for i in range(0, len(requested_nums), chunk_size)]
waves = [chunks[i : i + wave_size] for i in range(0, len(chunks), wave_size)]

log(
    f"Prepared glossary sync for {len(requested_nums)} raw chapter(s) in {raw_dir} "
    f"({len(chunks)} chunk(s), {len(waves)} wave(s), model={model_tier})"
)

all_results = []
for w_idx, wave in enumerate(waves, 1):
    phase(f"Wave {w_idx}/{len(waves)} (ch {wave[0][0]}-{wave[-1][-1]})")

    def build_scan_agent(chunk_chapters):
        start_ch, end_ch = chunk_chapters[0], chunk_chapters[-1]
        parts = []
        for ch in chunk_chapters:
            raw_p = raw_index[ch]
            txt = INVISIBLE_RE.sub("", raw_p.read_text(encoding="utf-8", errors="replace")).strip()
            parts.append(f"=== CHAPTER {ch} ({raw_p.name}) ===\n{txt}")
        joined_text = "\n\n".join(parts)

        prompt = f"""Extract glossary entities and continuity notes from Korean novel chapters {start_ch}-{end_ch}.

EXISTING GLOSSARY ENTRIES (Korean => Thai):
{glossary_summary}

TASK:
Read the raw Korean chapters {start_ch}-{end_ch} below carefully and extract:
1. `characters`:
   - EVERY named character MISSING from the existing glossary (minor or major, including people only mentioned by name in dialogue, letters, reports, or flashbacks).
   - ALSO include EXISTING characters ONLY IF these chapters reveal a NEW full name, given name, surname, alias, title, family relationship, or notable speech-register (`존댓말`/`반말`) shift.
   - Include exact Korean spellings (`ko`), any variants/titles (`aliases`), concise Thai or English role note (`role_note`), chapter numbers (`chapters`), and any speech-register shift (`speech_shift`).
2. `places_orgs`:
   - Named families/houses, noble estates/residences, places/regions/streets/cities/countries, organizations/clubs/institutions/wars/events missing from the glossary or having alternate Korean spellings.
3. `works_terms`:
   - Named artworks, books, myths/folktales, newspapers, recurring special items, titles/ranks, or recurring concepts missing from the glossary.
4. `continuity_notes`:
   - Notable continuity facts, intentional author retcons or spelling inconsistencies in the raw Korean text, or major speech-level transitions (`존댓말` <-> `반말`) observed in chapters {start_ch}-{end_ch}.

Be thorough and accurate — only report entities that actually appear in chapters {start_ch}-{end_ch}. Call `finish` with the JSON result.

RAW CHAPTERS {start_ch}-{end_ch}:
{joined_text}
"""
        return agent(prompt=prompt, schema=ENTITY_SCHEMA, role=f"Scan Glossary Ch {start_ch}-{end_ch}", model=model_tier)

    wave_res = await parallel(wave, build_scan_agent)
    all_results.extend(wave_res)
    log(f"Completed wave {w_idx}/{len(waves)}: {len(wave_res)} chunk(s)")

phase("Aggregate")
merged = {
    "project_dir": str(project_dir),
    "chapters_scanned": len(requested_nums),
    "chunks_scanned": len(all_results),
    "characters": [],
    "places_orgs": [],
    "works_terms": [],
    "continuity_notes": [],
}

for chunk, r in zip(chunks, all_results):
    tag = f"{chunk[0]}-{chunk[-1]}"
    for item in r.get("characters", []):
        item["chunk"] = tag
        merged["characters"].append(item)
    for item in r.get("places_orgs", []):
        item["chunk"] = tag
        merged["places_orgs"].append(item)
    for item in r.get("works_terms", []):
        item["chunk"] = tag
        merged["works_terms"].append(item)
    for note in r.get("continuity_notes", []):
        merged["continuity_notes"].append(f"[{tag}] {note}")

out_json.parent.mkdir(parents=True, exist_ok=True)
out_json.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
log(
    f"Saved {out_json}: {len(merged['characters'])} char entries, "
    f"{len(merged['places_orgs'])} place/org entries, "
    f"{len(merged['works_terms'])} work/term entries, "
    f"{len(merged['continuity_notes'])} continuity notes."
)
print(
    json.dumps(
        {
            "output_json": str(out_json),
            "chapters_scanned": len(requested_nums),
            "chunks_scanned": len(all_results),
            "characters": len(merged["characters"]),
            "places_orgs": len(merged["places_orgs"]),
            "works_terms": len(merged["works_terms"]),
            "continuity_notes": len(merged["continuity_notes"]),
        },
        ensure_ascii=False,
    )
)
