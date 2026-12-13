"""Parallel Korean-to-Thai novel translation + auto-QC workflow for run_workflow (token-optimized).

Token-saving design:
- Per-chapter filtered compact Glossary (rows whose Korean key appears in the raw + ★ rows + [DO NOT]),
  built by `novel_tool.py context` (zero LLM tokens).
- โน๊ต.md trimmed to style/POV/punctuation/do-not sections only.
- Compact core rules (translation_rules_compact.md); full rules stay for Deep QC.
- Stable prompt parts first (rules → instruction → notes) so prompt caching can reuse the prefix.
- Short continuity tail (default 12 non-blank lines).
- Long raw chapters (> max_raw_chars) are split at paragraph boundaries and translated as sequential parts.
- QC fixes: line-local errors send only the offending lines and patch with edit_file;
  content loss (paragraph/dialogue) sends the full chapter but patches with edit_file instead of rewriting.
"""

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
RULES_FILE = SKILL_ROOT / "references" / "translation_rules_compact.md"
RULES_FILE_FALLBACK = SKILL_ROOT / "references" / "translation_rules.md"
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


def read_safe(path_str, max_chars: int = 24000) -> str:
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.is_file():
        return ""
    text = INVISIBLE_RE.sub("", p.read_text(encoding="utf-8", errors="replace"))
    return text[:max_chars] if len(text) > max_chars else text


def read_clean(p: Path) -> str:
    return INVISIBLE_RE.sub("", p.read_text(encoding="utf-8", errors="replace")).strip()


def tail_nonblank(text: str, n: int) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines[-n:])


def tail_file(path_obj, n: int) -> str:
    if not path_obj or not Path(path_obj).is_file():
        return ""
    return tail_nonblank(read_clean(Path(path_obj)), n)


def split_raw_parts(text: str, max_chars: int) -> list[str]:
    """Split raw text into balanced parts at blank-line paragraph boundaries."""
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    n_parts = -(-len(text) // max_chars)
    target = len(text) / n_parts
    parts, cur, cur_len = [], [], 0
    for p in paras:
        cur.append(p)
        cur_len += len(p) + 2
        if cur_len >= target and len(parts) < n_parts - 1:
            parts.append("\n\n".join(cur))
            cur, cur_len = [], 0
    if cur:
        parts.append("\n\n".join(cur))
    return parts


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


phase("Prepare")
project_dir = Path(args["project_dir"]).resolve()
tool_path = Path(args.get("tool_path") or DEFAULT_TOOL)
batch_size = int(args.get("batch_size") or 5)
model_tier = args.get("model") or "inherit"
tail_n = int(args.get("tail_lines") or 12)
max_raw_chars = int(args.get("max_raw_chars") or 9000)

inspect_info = run_tool_json(tool_path, ["inspect", "--dir", str(project_dir), "--json"])
raw_dir = Path(args.get("raw_dir") or inspect_info["raw_dir"])
output_dir = Path(args.get("output_dir") or inspect_info["output_dir"] or (project_dir / "แปล"))
output_dir.mkdir(parents=True, exist_ok=True)
output_pattern = args.get("output_pattern") or inspect_info["output_pattern"] or "ตอนที่ {N}.txt"

instruction_text = read_safe(args.get("instruction_path") or inspect_info.get("instruction_path"), 8000)
core_rules = read_safe(str(RULES_FILE), 4000) or read_safe(str(RULES_FILE_FALLBACK), 8000)
style_notes = str(args.get("style_notes") or "").strip()

ctx_extra: list[str] = []
if args.get("glossary_path"):
    ctx_extra += ["--glossary", str(args["glossary_path"])]
if args.get("note_path"):
    ctx_extra += ["--note", str(args["note_path"])]

raw_index = {}
for f in raw_dir.iterdir():
    if f.is_file() and f.suffix.lower() in (".md", ".txt"):
        num = extract_num(f.name)
        if num is not None and num not in raw_index:
            raw_index[num] = f


def format_out_name(pattern: str, ch: int, raw_stem: str = "") -> str:
    raw_title = re.sub(r"^\d+_raw_?", "", raw_stem, flags=re.IGNORECASE).strip() or f"ตอนที่ {ch}"
    return pattern.format(N=ch, RAW_TITLE=raw_title)


def get_context(raw_path: Path) -> dict:
    return run_tool_json(tool_path, ["context", "--dir", str(project_dir), "--raw", str(raw_path), *ctx_extra, "--json"])


# Notes are chapter-independent: build once (stable prompt prefix).
_base_ctx = run_tool_json(tool_path, ["context", "--dir", str(project_dir), *ctx_extra, "--json"])
note_text = _base_ctx.get("notes", "")

STABLE_PREFIX = f"""You are translating a Korean web novel into Thai. Save output directly to disk; never paste the translation into your finish response.

=== CORE RULES ===
{core_rules}

=== PROJECT INSTRUCTION ===
{instruction_text or "(none)"}

=== NOTES (POV / PUNCTUATION / DO-NOT) ===
{note_text or "(none)"}
{("Extra style notes: " + style_notes) if style_notes else ""}
"""

requested_nums = parse_chapters_arg(args["chapters"])
jobs = []
for ch in requested_nums:
    if ch not in raw_index:
        log(f"WARNING: Raw file for chapter {ch} not found in {raw_dir}")
        continue
    out_file = output_dir / format_out_name(output_pattern, ch, raw_index[ch].stem)
    jobs.append({"chapter": ch, "raw_path": raw_index[ch], "output_path": out_file})

if not jobs:
    raise RuntimeError(f"No matching raw chapters found for {requested_nums} in {raw_dir}")

log(f"Prepared {len(jobs)} chapter(s) from {raw_dir} -> {output_dir} (pattern: {output_pattern}, tail={tail_n}, max_raw_chars={max_raw_chars})")

term_schema = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "raw": {"type": "string"},
            "thai": {"type": "string"},
            "note": {"type": "string"},
        },
        "required": ["raw", "thai", "note"],
    },
}
translate_schema = {
    "type": "object",
    "properties": {
        "chapter": {"type": "integer"},
        "output_file": {"type": "string"},
        "new_terms": term_schema,
    },
    "required": ["chapter", "output_file", "new_terms"],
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

all_results = []
all_new_terms = []
all_qc_reports = []
ctx_stats = {"glossary_full": 0, "glossary_sent": 0}


def build_translate_prompt(ch, out_path, raw_part, glossary, prev_tail, part_idx, n_parts) -> str:
    is_first = part_idx == 0
    part_label = f" (part {part_idx + 1}/{n_parts})" if n_parts > 1 else ""
    if is_first:
        heading_rule = (
            f"- Line 1 (flush-left): `ตอนที่ {ch:03d}` (append `: <ชื่อตอน>` if the chapter has a title), then one blank line."
        )
    else:
        heading_rule = "- This is a continuation part: NO chapter heading; start directly with the first translated paragraph."
    return f"""{STABLE_PREFIX}
=== GLOSSARY (entries relevant to this chapter; format: korean=thai|pronoun|note) ===
{glossary or "(none)"}

=== PREVIOUS TEXT TAIL (continuity & style reference; do not translate) ===
{prev_tail or "(none)"}

=== TASK: Chapter {ch}{part_label} ===
- write_file (Overwrite=true) UTF-8 Thai text ONLY to: {out_path}
{heading_rule}
- Then call finish with chapter={ch}, output_file="{out_path}", new_terms = proper nouns/terms NOT in the Glossary above (empty list if none).

=== KOREAN RAW ===
{raw_part}
"""


async def translate_chapter(job):
    ch = job["chapter"]
    raw_clean = read_clean(job["raw_path"])
    ctx = get_context(job["raw_path"])
    glossary = ctx.get("glossary", "")
    ctx_stats["glossary_full"] += ctx.get("glossary_chars_full", 0)
    ctx_stats["glossary_sent"] += ctx.get("glossary_chars_sent", 0)

    prev_out = output_dir / format_out_name(output_pattern, ch - 1, raw_index[ch - 1].stem if (ch - 1) in raw_index else "")
    prev_tail = tail_file(prev_out, tail_n)
    if not prev_tail and (ch - 1) in raw_index:
        prev_tail = "[Previous raw tail]\n" + tail_file(raw_index[ch - 1], max(6, tail_n // 2))

    parts = split_raw_parts(raw_clean, max_raw_chars)
    out_path = job["output_path"]
    if len(parts) == 1:
        return await agent(
            prompt=build_translate_prompt(ch, out_path, raw_clean, glossary, prev_tail, 0, 1),
            schema=translate_schema,
            role=f"Translate Ch {ch}",
            model=model_tier,
        )

    log(f"Ch {ch}: raw {len(raw_clean)} chars > {max_raw_chars}; translating in {len(parts)} sequential parts")
    part_paths = [out_path.with_name(f"{out_path.stem}.part{i + 1}.tmp") for i in range(len(parts))]
    terms = []
    tail = prev_tail
    for i, raw_part in enumerate(parts):
        res = await agent(
            prompt=build_translate_prompt(ch, part_paths[i], raw_part, glossary, tail, i, len(parts)),
            schema=translate_schema,
            role=f"Translate Ch {ch} p{i + 1}",
            model=model_tier,
        )
        terms.extend(res.get("new_terms", []))
        if not part_paths[i].is_file():
            raise RuntimeError(f"Ch {ch} part {i + 1} output missing: {part_paths[i]}")
        tail = tail_file(part_paths[i], tail_n)
    merged = "\n\n".join(read_clean(p) for p in part_paths)
    out_path.write_text(merged + "\n", encoding="utf-8")
    for p in part_paths:
        p.unlink(missing_ok=True)
    return {"chapter": ch, "output_file": str(out_path), "new_terms": terms}


def build_fix_agent(qc_item, job):
    ch = job["chapter"]
    out_p = Path(qc_item["file"]).resolve()
    tr_cur = out_p.read_text(encoding="utf-8", errors="replace")
    glossary = get_context(job["raw_path"]).get("glossary", "")
    errs = json.dumps(qc_item["errors"], ensure_ascii=False)
    if qc_item.get("fix_scope") == "local" and qc_item.get("error_lines"):
        snippet = numbered_context(tr_cur, qc_item["error_lines"], 1)
        prompt = f"""Fix QC errors in Chapter {ch} (Korean→Thai novel) by patching ONLY the affected lines.

File: {out_p}
Errors: {errs}

Affected lines (L<number>: text, with ±1 context):
{snippet}

- Use edit_file on {out_p} (Target = exact existing line text, Replacement = corrected line). Do NOT rewrite the whole file.
- Translate any leftover Korean into natural Thai; balance “ ” per line; remove translator notes/AI glosses.
- If you need the source meaning, read the raw file: {job["raw_path"]}

=== GLOSSARY (korean=thai|pronoun|note) ===
{glossary or "(none)"}

Then call finish with chapter={ch}, fixed=true/false, summary (one line).
"""
    else:
        prompt = f"""Fix missing content in Chapter {ch} (Korean→Thai novel): compare raw vs Thai paragraph by paragraph and translate any missing paragraphs/dialogue.

File: {out_p}
Errors: {errs}

- Use edit_file to INSERT the missing translated paragraphs (or fix specific lines) at the correct positions. Do NOT rewrite unaffected text.
- 1 raw paragraph = 1 Thai paragraph; keep “ ” and ... as in the raw.
- If after checking nothing is actually missing (e.g. a raw quote is not dialogue), make no edits and return fixed=false with the reason.

{STABLE_PREFIX}
=== GLOSSARY (korean=thai|pronoun|note) ===
{glossary or "(none)"}

=== CURRENT THAI TEXT ===
{tr_cur}

=== KOREAN RAW ===
{read_clean(job["raw_path"])}

Then call finish with chapter={ch}, fixed=true/false, summary (one line).
"""
    return agent(prompt=prompt, schema=fix_schema, role=f"Fix QC Ch {ch}", model=model_tier)


def strip_invisible_files(paths):
    for p in paths:
        p = Path(p)
        if p.is_file():
            t = p.read_text(encoding="utf-8", errors="replace")
            c = INVISIBLE_RE.sub("", t)
            if c != t:
                p.write_text(c, encoding="utf-8")


for b_idx in range(0, len(jobs), batch_size):
    batch = jobs[b_idx : b_idx + batch_size]
    ch_label = f"{batch[0]['chapter']}-{batch[-1]['chapter']}" if len(batch) > 1 else str(batch[0]["chapter"])
    phase(f"Translate Batch {ch_label}")

    batch_results = await parallel(batch, translate_chapter)
    all_results.extend(batch_results)
    for res in batch_results:
        all_new_terms.extend(res.get("new_terms", []))

    phase(f"QC Batch {ch_label}")
    out_paths = [str(j["output_path"]) for j in batch]
    strip_invisible_files(out_paths)  # zero-token fix
    qc_data = run_tool_json(tool_path, ["qc", "--dir", str(project_dir), "--files", *out_paths, "--json"])
    flagged = [r for r in qc_data["results"] if r["status"] == "FAIL"]

    if flagged:
        log(f"QC found {len(flagged)} FAIL file(s) in batch {ch_label}; launching targeted fixes...")
        job_by_out = {str(j["output_path"].resolve()): j for j in batch}
        fix_results = await parallel(flagged, lambda q: build_fix_agent(q, job_by_out[str(Path(q["file"]).resolve())]))
        for fr in fix_results:
            log(f"Fix Ch {fr['chapter']}: {fr['summary']}")
        strip_invisible_files(out_paths)
        qc_data = run_tool_json(tool_path, ["qc", "--dir", str(project_dir), "--files", *out_paths, "--json"])

    all_qc_reports.extend(qc_data["results"])
    for r in qc_data["results"]:
        log(f"QC [{r['status']}] {r['name']} | errors={len(r['errors'])} warnings={len(r['warnings'])}")

phase("Summary")
seen = set()
dedup_terms = []
for t in all_new_terms:
    key = (t.get("raw", "").strip(), t.get("thai", "").strip())
    if key != ("", "") and key not in seen:
        seen.add(key)
        dedup_terms.append(t)

if ctx_stats["glossary_full"]:
    pct = 100 * ctx_stats["glossary_sent"] / ctx_stats["glossary_full"]
    log(f"Glossary context sent: {ctx_stats['glossary_sent']}/{ctx_stats['glossary_full']} chars ({pct:.0f}%)")

summary = {
    "chapters_done": [r["chapter"] for r in all_results],
    "qc": all_qc_reports,
    "new_terms": dedup_terms,
    "glossary_chars": ctx_stats,
}
print(json.dumps(summary, ensure_ascii=False, indent=2))
