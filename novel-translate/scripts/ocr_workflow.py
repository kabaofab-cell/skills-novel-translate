"""Parallel Korean OCR repair workflow for run_workflow."""

import json
import os
import re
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
OCR_RULES_FILE = SKILL_ROOT / "references" / "ocr_repair_rules.md"
INVISIBLE_RE = re.compile(r"[\u2060\u2063\u200b\u200c\u200d\ufeff\u200e\u200f]")


def natural_sort_key(text: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


def chunk_by_paragraphs(text: str, max_chars: int) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for p in paras:
        if cur and cur_len + len(p) + 2 > max_chars:
            chunks.append("\n\n".join(cur))
            cur = [p]
            cur_len = len(p)
        else:
            cur.append(p)
            cur_len += len(p) + 2
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks or [text]


phase("Prepare OCR Repair")
input_dir = Path(args["input_dir"]).resolve()
output_dir = Path(args["output_dir"]).resolve()
output_dir.mkdir(parents=True, exist_ok=True)
batch_size = int(args.get("batch_size") or 5)
chunk_chars = int(args.get("chunk_chars") or 12000)
model_tier = args.get("model") or "flash"

ocr_rules = OCR_RULES_FILE.read_text(encoding="utf-8", errors="replace") if OCR_RULES_FILE.is_file() else ""
glossary_text = ""
if args.get("glossary_path") and Path(args["glossary_path"]).is_file():
    glossary_text = Path(args["glossary_path"]).read_text(encoding="utf-8", errors="replace")[:20000]

files = sorted(
    [f for f in input_dir.iterdir() if f.is_file() and f.suffix.lower() in (".md", ".txt")],
    key=lambda p: natural_sort_key(p.name),
)
if not files:
    raise RuntimeError(f"No .md/.txt files found in {input_dir}")

chunk_jobs = []
file_originals = {}
for f in files:
    raw = INVISIBLE_RE.sub("", f.read_text(encoding="utf-8", errors="replace")).strip()
    file_originals[f.name] = raw
    parts = chunk_by_paragraphs(raw, chunk_chars)
    for idx, part in enumerate(parts):
        chunk_jobs.append({
            "filename": f.name,
            "part_idx": idx,
            "total_parts": len(parts),
            "text": part,
        })

log(f"Loaded {len(files)} file(s) split into {len(chunk_jobs)} OCR repair chunk(s)")

repair_schema = {
    "type": "object",
    "properties": {
        "filename": {"type": "string"},
        "part_idx": {"type": "integer"},
        "repaired_text": {"type": "string"},
        "notes": {"type": "string"},
    },
    "required": ["filename", "part_idx", "repaired_text", "notes"],
}

repaired_map: dict[str, dict[int, str]] = {}

for b_idx in range(0, len(chunk_jobs), batch_size):
    batch = chunk_jobs[b_idx : b_idx + batch_size]
    phase(f"Repair OCR Batch {b_idx // batch_size + 1}")

    def build_ocr_agent(job):
        prompt = f"""Repair Korean OCR errors in this text chunk and return the cleaned Korean text in finish.repaired_text.

File: {job["filename"]} (part {job["part_idx"] + 1}/{job["total_parts"]})

=== OCR REPAIR RULES ===
{ocr_rules}

=== GLOSSARY (FOR KOREAN CHARACTER/TERM SPELLING REFERENCE ONLY — DO NOT TRANSLATE TO THAI) ===
{glossary_text or "(none)"}

=== OCR TEXT CHUNK ===
{job["text"]}
"""
        return agent(
            prompt=prompt,
            schema=repair_schema,
            role=f"OCR {job['filename']} ({job['part_idx'] + 1}/{job['total_parts']})",
            model=model_tier,
        )

    results = await parallel(batch, build_ocr_agent)
    for res in results:
        fn = res["filename"]
        repaired_map.setdefault(fn, {})[res["part_idx"]] = res["repaired_text"].strip()
        if res.get("notes"):
            log(f"{fn} part {res['part_idx'] + 1}: {res['notes']}")

phase("Assemble & Verify")
report = []
for f in files:
    parts_dict = repaired_map.get(f.name, {})
    assembled = "\n\n".join(parts_dict[i] for i in sorted(parts_dict))
    out_file = output_dir / f.name
    out_file.write_text(assembled.strip() + "\n", encoding="utf-8")

    orig_len = max(1, len(file_originals[f.name]))
    ratio = round(len(assembled) / orig_len, 3)
    status = "WARN_LENGTH_DELTA" if (ratio < 0.85 or ratio > 1.15) else "OK"
    log(f"[{status}] {f.name}: orig={orig_len} chars -> repaired={len(assembled)} chars (ratio={ratio})")
    report.append({"file": str(out_file), "orig_chars": orig_len, "repaired_chars": len(assembled), "ratio": ratio, "status": status})

print(json.dumps({"repaired_files": report}, ensure_ascii=False, indent=2))
