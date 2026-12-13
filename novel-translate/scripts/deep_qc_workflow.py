"""Parallel publish-ready Deep QC, literary Thai prose polish, and formatting workflow for run_workflow."""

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
TRANSLATION_RULES_FILE = SKILL_ROOT / "references" / "translation_rules.md"
DEEP_QC_RULES_FILE = SKILL_ROOT / "references" / "deep_qc_rules.md"
INVISIBLE_RE = re.compile(r"[\u2060\u2063\u200b\u200c\u200d\ufeff\u200e\u200f]")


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


def read_safe(path_str: str | None, max_chars: int = 24000) -> str:
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.is_file():
        return ""
    text = INVISIBLE_RE.sub("", p.read_text(encoding="utf-8", errors="replace"))
    return text[:max_chars] if len(text) > max_chars else text


def read_glossary_safe(path_str: str | None, max_chars: int = 64000) -> str:
    """Read Glossary.md up to max_chars while always preserving the trailing [DO NOT] section."""
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.is_file():
        return ""
    text = INVISIBLE_RE.sub("", p.read_text(encoding="utf-8", errors="replace"))
    if len(text) <= max_chars:
        return text

    m = re.search(r"(?m)^##\s*.*(?:\[DO NOT\]|ข้อห้าม)", text)
    if not m:
        return text[:max_chars]

    head = text[: m.start()]
    tail = text[m.start() :]
    marker = "\n\n...(truncated middle glossary rows to fit limit)...\n\n"
    budget = max_chars - len(tail) - len(marker)
    if budget <= 0:
        return tail[:max_chars]
    return head[:budget].rstrip() + marker + tail


def tail_lines(path_obj: Path | None, n: int = 35) -> str:
    if not path_obj or not path_obj.is_file():
        return ""
    text = INVISIBLE_RE.sub("", path_obj.read_text(encoding="utf-8", errors="replace"))
    lines = text.splitlines()
    return "\n".join(lines[-n:])


phase("Prepare")
project_dir = Path(args["project_dir"]).resolve()
tool_path = Path(args.get("tool_path") or DEFAULT_TOOL)
batch_size = int(args["batch_size"]) if args.get("batch_size") is not None else 5
spaces = int(args["spaces"]) if args.get("spaces") is not None else 8
model_tier = args.get("model") or "inherit"

inspect_info = run_tool_json(tool_path, ["inspect", "--dir", str(project_dir), "--json"])
raw_dir_val = args.get("raw_dir") or inspect_info.get("raw_dir")
raw_dir = Path(raw_dir_val) if raw_dir_val else None
output_dir = Path(args.get("output_dir") or inspect_info.get("output_dir") or (project_dir / "แปล"))
if not output_dir.is_dir():
    raise RuntimeError(f"Translated output directory not found: {output_dir}")

tail_n = int(args.get("tail_lines") or 12)
ctx_extra: list[str] = []
if args.get("glossary_path"):
    ctx_extra += ["--glossary", str(args["glossary_path"])]
if args.get("note_path"):
    ctx_extra += ["--note", str(args["note_path"])]
# Full compact Glossary is only a fallback when a chapter has no raw file; otherwise filter per chapter.
_base_ctx = run_tool_json(tool_path, ["context", "--dir", str(project_dir), *ctx_extra, "--json"])
glossary_text = _base_ctx.get("glossary", "")
note_text = _base_ctx.get("notes", "")


def chapter_glossary(raw_p) -> str:
    if raw_p and Path(raw_p).is_file():
        return run_tool_json(
            tool_path, ["context", "--dir", str(project_dir), "--raw", str(raw_p), *ctx_extra, "--json"]
        ).get("glossary", "")
    return glossary_text


def numbered_context(text: str, line_nums: list[int], radius: int = 1) -> str:
    lines = text.splitlines()
    wanted = set()
    for n in line_nums:
        for k in range(max(1, n - radius), min(len(lines), n + radius) + 1):
            wanted.add(k)
    out, prev = [], None
    for k in sorted(wanted):
        if prev is not None and k != prev + 1:
            out.append("...")
        out.append(f"L{k}: {lines[k - 1]}")
        prev = k
    return "\n".join(out)

instruction_text = read_safe(args.get("instruction_path") or inspect_info.get("instruction_path"), 8000)
core_rules = read_safe(str(TRANSLATION_RULES_FILE), 8000)
deep_qc_rules = read_safe(str(DEEP_QC_RULES_FILE), 8000)
style_notes = str(args.get("style_notes") or "").strip()

out_index: dict[int, Path] = {}
for f in sorted(output_dir.iterdir(), key=lambda p: p.name):
    if f.is_file() and f.suffix.lower() in (".txt", ".md"):
        num = extract_num(f.name)
        if num is not None and num not in out_index:
            out_index[num] = f

raw_index: dict[int, Path] = {}
if raw_dir and raw_dir.is_dir():
    for f in sorted(raw_dir.iterdir(), key=lambda p: p.name):
        if f.is_file() and f.suffix.lower() in (".md", ".txt"):
            num = extract_num(f.name)
            if num is not None and num not in raw_index:
                raw_index[num] = f

chapters_arg = args.get("chapters")
chapters_str = str(chapters_arg).strip().lower() if chapters_arg is not None else ""
if chapters_arg is None or chapters_str in ("", "all", "ทั้งหมด"):
    requested_nums = sorted(out_index.keys())
else:
    requested_nums = parse_chapters_arg(chapters_arg)

jobs = []
for ch in requested_nums:
    if ch not in out_index:
        log(f"WARNING: Translated file for chapter {ch} not found in {output_dir}")
        continue
    jobs.append({
        "chapter": ch,
        "output_path": out_index[ch],
        "raw_path": raw_index.get(ch),
    })

if not jobs:
    raise RuntimeError(f"No matching translated chapters found for {requested_nums} in {output_dir}")

log(
    f"Prepared Deep QC for {len(jobs)} chapter(s) in {output_dir} "
    f"(raw_dir={raw_dir if (raw_dir and raw_dir.is_dir()) else 'none'}, spaces={spaces})"
)

deep_qc_schema = {
    "type": "object",
    "properties": {
        "chapter": {"type": "integer"},
        "output_file": {"type": "string"},
        "edited": {"type": "boolean"},
        "changes_summary": {"type": "string"},
        "flagged_notes": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["chapter", "output_file", "edited", "changes_summary", "flagged_notes"],
}

fix_schema = {
    "type": "object",
    "properties": {
        "chapter": {"type": "integer"},
        "fixed": {"type": "boolean"},
        "summary": {"type": "string"},
    },
    "required": ["chapter", "fixed", "summary"],
}

all_edit_reports = []
all_qc_reports = []

for b_idx in range(0, len(jobs), batch_size):
    batch = jobs[b_idx : b_idx + batch_size]
    ch_label = f"{batch[0]['chapter']}-{batch[-1]['chapter']}" if len(batch) > 1 else str(batch[0]["chapter"])
    out_paths = [str(j["output_path"]) for j in batch]

    phase(f"Initial QC Scan Batch {ch_label}")
    init_qc_data = run_tool_json(tool_path, ["qc", "--dir", str(project_dir), "--files", *out_paths, "--json"])
    init_qc_by_file = {str(Path(r["file"]).resolve()): r for r in init_qc_data["results"]}

    phase(f"Deep QC & Polish Batch {ch_label}")

    def build_deep_qc_agent(job):
        ch = job["chapter"]
        out_p = job["output_path"]
        raw_p = job["raw_path"]
        tr_clean = INVISIBLE_RE.sub("", out_p.read_text(encoding="utf-8", errors="replace")).strip()
        if raw_p and raw_p.is_file():
            raw_clean = INVISIBLE_RE.sub("", raw_p.read_text(encoding="utf-8", errors="replace")).strip()
        else:
            raw_clean = "(raw Korean file not found for this chapter — rely strictly on existing Thai text, Project Notes, Glossary, and continuity)"

        prev_out = out_index.get(ch - 1)
        prev_tail = tail_lines(prev_out, tail_n)
        if not prev_tail and (ch - 1) in raw_index:
            prev_tail = "[Previous raw tail for continuity]\n" + tail_lines(raw_index[ch - 1], max(6, tail_n // 2))
        ch_glossary = chapter_glossary(raw_p)

        init_qc = init_qc_by_file.get(str(out_p.resolve()), {"errors": [], "warnings": []})

        prompt = f"""Perform publish-ready Deep QC and literary Thai prose polishing on Chapter {ch}, then save the final text directly to disk.

Target translated file: {out_p}
- Read the existing Thai translation and compare it paragraph-by-paragraph against the Korean raw text (if provided).
- Fix all accuracy gaps, stiff translationese ("กลิ่นแปล"), awkward/repetitive phrasing, Thai typos/tone marks/spacing, POV leaks, speech-register errors, Glossary mismatches, and formatting/punctuation marker inconsistencies.
- Preserve every intentional rule and "DO NOT" exception in Project Notes / Glossary.
- Ensure line 1 (flush-left, 0 leading spaces) starts with `ตอนที่ {ch:03d}` (keeping any existing chapter title on the same line, e.g. `ตอนที่ {ch:03d}: <ชื่อตอน>`), followed by one blank line before the first body paragraph.
- Do NOT run blind pronoun replacements; verify context for every pronoun edit.
- Use write_file (Overwrite=true) to write ONLY the polished UTF-8 Thai chapter text to {out_p} (if edits are needed). Never put full chapter text in your finish response.

=== INITIAL AUTOMATED QC FINDINGS ===
Errors: {json.dumps(init_qc.get("errors", []), ensure_ascii=False)}
Warnings: {json.dumps(init_qc.get("warnings", []), ensure_ascii=False)}

=== DEEP QC & POLISHING RULES ===
{deep_qc_rules}

=== CORE TRANSLATION RULES ===
{core_rules}

=== PROJECT INSTRUCTION ===
{instruction_text or "(none)"}

=== PROJECT NOTES (POV, PUNCTUATION & DO-NOT RULES) ===
{note_text or "(none)"}
{("Extra style notes: " + style_notes) if style_notes else ""}

=== GLOSSARY (entries relevant to this chapter; korean=thai|pronoun|note) ===
{ch_glossary or "(none)"}

=== PREVIOUS CHAPTER TAIL (CONTINUITY REFERENCE) ===
{prev_tail or "(none)"}

=== CURRENT THAI TRANSLATION (CHAPTER {ch}) ===
{tr_clean}

=== KOREAN RAW CHAPTER {ch} ===
{raw_clean}

After saving {out_p} (or confirming no edits are needed), call finish with:
- chapter={ch}
- output_file="{out_p}"
- edited=true/false
- changes_summary=concise Thai/English summary of key editorial & QC fixes made
- flagged_notes=list of any ambiguous items or warnings for the user (empty list [] if clean)
"""
        return agent(prompt=prompt, schema=deep_qc_schema, role=f"Deep QC Ch {ch}", model=model_tier)

    batch_edit_results = await parallel(batch, build_deep_qc_agent)
    all_edit_reports.extend(batch_edit_results)

    phase(f"Verify & Fix Batch {ch_label}")
    qc_data = run_tool_json(tool_path, ["qc", "--dir", str(project_dir), "--files", *out_paths, "--json"])
    flagged = [r for r in qc_data["results"] if r["status"] == "FAIL"]

    if flagged:
        log(f"QC found {len(flagged)} FAIL file(s) after Deep QC in batch {ch_label}; launching targeted fixes...")
        job_by_out = {str(j["output_path"].resolve()): j for j in batch}

        def build_fix_agent(qc_item):
            out_p = Path(qc_item["file"]).resolve()
            job = job_by_out[str(out_p)]
            ch = job["chapter"]
            raw_p = job["raw_path"]
            raw_clean = (
                INVISIBLE_RE.sub("", raw_p.read_text(encoding="utf-8", errors="replace")).strip()
                if (raw_p and raw_p.is_file())
                else "(raw Korean file not found)"
            )
            tr_cur = out_p.read_text(encoding="utf-8", errors="replace")
            ch_glossary = chapter_glossary(raw_p)
            errs = json.dumps(qc_item["errors"], ensure_ascii=False)
            if qc_item.get("fix_scope") == "local" and qc_item.get("error_lines"):
                prompt = f"""Fix QC errors in Chapter {ch} by patching ONLY the affected lines (do not touch polished prose elsewhere).

File: {out_p}
Errors: {errs}

Affected lines (L<number>: text, with ±1 context):
{numbered_context(tr_cur, qc_item["error_lines"], 1)}

- Use edit_file on {out_p} (Target = exact existing line text, Replacement = corrected line). Do NOT rewrite the whole file.
- If you need the source meaning, read the raw file: {raw_p}

=== GLOSSARY (korean=thai|pronoun|note) ===
{ch_glossary or "(none)"}

Then call finish with chapter={ch}, fixed=true/false, summary (one line).
"""
            else:
                prompt = f"""Fix ONLY the QC errors reported for Chapter {ch} without altering unrelated polished prose.

Translated file: {out_p}
QC Errors to resolve: {errs}

- Use edit_file to insert missing translated paragraphs/dialogue or fix specific lines. Do NOT rewrite the whole file.
- If nothing is actually missing (e.g. a raw quote is not dialogue), make no edits and return fixed=false with the reason.

=== PROJECT NOTES ===
{note_text or "(none)"}

=== GLOSSARY (korean=thai|pronoun|note) ===
{ch_glossary or "(none)"}

=== CURRENT TRANSLATED TEXT ===
{tr_cur}

=== KOREAN RAW TEXT ===
{raw_clean}

Then call finish with chapter={ch}, fixed=true/false, summary (one line).
"""
            return agent(prompt=prompt, schema=fix_schema, role=f"Fix QC Ch {ch}", model=model_tier)

        fix_results = await parallel(flagged, build_fix_agent)
        for fr in fix_results:
            log(f"Fix Ch {fr['chapter']}: {fr['summary']}")

    phase(f"Format Batch {ch_label}")
    if spaces >= 0:
        fmt_data = run_tool_json(
            tool_path,
            ["format", "--dir", str(project_dir), "--files", *out_paths, "--spaces", str(spaces), "--json"],
        )
        log(f"Formatted batch {ch_label} ({spaces} spaces): changed={fmt_data['changed']}/{fmt_data['formatted']}")

    final_qc_data = run_tool_json(tool_path, ["qc", "--dir", str(project_dir), "--files", *out_paths, "--json"])
    all_qc_reports.extend(final_qc_data["results"])
    for r in final_qc_data["results"]:
        log(f"Final QC [{r['status']}] {r['name']} | errors={len(r['errors'])} warnings={len(r['warnings'])}")

phase("Summary")
passed_count = sum(1 for r in all_qc_reports if r["status"] == "PASS")
warned_count = sum(1 for r in all_qc_reports if r["status"] == "WARN")
failed_count = sum(1 for r in all_qc_reports if r["status"] == "FAIL")

summary = {
    "chapters_done": [r["chapter"] for r in all_edit_reports],
    "spaces": spaces,
    "edited_count": sum(1 for r in all_edit_reports if r.get("edited")),
    "qc_counts": {
        "passed": passed_count,
        "warned": warned_count,
        "failed": failed_count,
    },
    "edits": all_edit_reports,
    "qc": all_qc_reports,
}
print(json.dumps(summary, ensure_ascii=False, indent=2))
