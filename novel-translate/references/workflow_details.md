# Novel-Translate Detailed Reference & Safety Rules

> Loaded on demand when executing OCR, Glossary Sync, Formatting, or Deep QC details.

## 1. OCR Preparation (`เตรียม OCR`)
1. **Inspect first (read-only):**
   `python "C:\Users\User\.gemini\config\skills\novel-translate\scripts\novel_tool.py" ocr-inspect --input "<path>"`
2. **Ask before splitting:** Present file sizes, line counts, detected headings, and noise stats. Ask user whether to split (by headings, max KB e.g. 20–25 KB, or both) and confirm output folder (`raw/`).
3. **3-step pipeline after confirmation:**
   - Pre-clean: `novel_tool.py ocr-preclean --input "<path>" --output "<staging_preclean>"`
   - AI OCR Repair: `run_workflow` with `scripts/ocr_workflow.py` (`model="flash"`), following `references/ocr_repair_rules.md`.
   - Split (if requested): `novel_tool.py split --input "<staging_repaired>" --output "<raw_dir>" --max-kb <kb> [--by-headings]`

## 2. Wave-Based Translation & Auto-Append Glossary (`แปล`)
- **Wave size:** `30` chapters per wave (or `30–50`), running `translate_workflow.py` (`batch_size=5`, `model="inherit"`).
- **Before Wave 1:** Read `โน๊ต.md`, `Glossary.md`, `Instruction*.md`, and tail (~35–50 lines) of the preceding translated chapter to build `style_notes`.
- **After each Wave:**
  1. Verify `FAIL = 0` from QC summary (fix any failed chapter before moving to next wave).
  2. Save/pass discovered `new_terms` JSON to `novel_tool.py append-glossary --glossary "<glossary_path>" --terms-json "<json_or_file>"` (never overwrites existing entries).
  3. Checkpoint wave progress in `โน๊ต.md` / `QC_log.md`.

## 3. Glossary Sync Safety Rules (`ซิงค์`)
1. Run `glossary_sync_workflow.py` (`chunk_size=15`, `wave_size=5`, `model="flash"`). Output: `<project_dir>/scratch/glossary_sync_entities.json`.
2. **Read-only Variant Audit:** Count Thai spelling variants across `แปล/` and inspect surrounding context:
   - Never blindly replace ambiguous substrings inside unrelated Thai words.
   - Never blanket-replace Thai pronouns (`ผม`, `ฉัน`, `เขา`, `เธอ`, `ข้า`, `เจ้า`).
   - Document intentional source quirks/retcons in `Glossary.md` under `## 5. ข้อห้าม ([DO NOT])`.
   - Keep `Glossary.md` clean: one canonical entity per row, avoid bare single-syllable Korean tokens.
3. **Gate 2 (Mandatory Pause):** Present replacement table (`variant → canonical`, hit count, chapters) and wait for user confirmation before editing `แปล/`.
4. After confirmation: apply exact UTF-8 replacements preserving line endings (`newline=""`), verify `0` residual variants and `FAIL = 0` via `novel_tool.py qc`.

## 4. Deep QC & 8-Space Formatting (`พร้อมขาย` / `Deep QC` / `จัดหน้า`)
- **Deep QC:** `deep_qc_workflow.py` in 30-chapter waves (`batch_size=5`, `spaces=8` or `-1` if deferring formatting, `model="inherit"`). Enforce `FAIL = 0` per wave and checkpoint to `QC_log.md` and `โน๊ต.md`.
- **8-Space Formatting (`novel_tool.py format --dir "<project_dir>" --spaces 8`):**
  - Body paragraphs (narration, `“...”`, `‘...’`, `[...]`): 8 leading spaces (`"        "`), idempotent.
  - Headings (`บทนำ`, `ตอนที่ X`, `บทส่งท้าย`, `คำนำ`, `อารัมภบท`, `ตอนพิเศษ...`, `บทที่ X`, `Chapter X`, `# ...`): 0 spaces.
  - **Scene dividers (`novelHub`-compatible, auto-centered on web):** 0 spaces, placed on their own line with blank lines above/below, matching `^[*\-=~•·◆◇❖✦✧—─━═⸻]+(?:\s+[*\-=~•·◆◇❖✦✧—─━═⸻]+)*$` (non-whitespace length >= 2, or single `⸻`), e.g. `***`, `* * *`, `───`, `◆ ◇ ◆`. Never mix text on the same line as a divider.
  - **Preformatted / ASCII boxes & pipe tables (`┌┐└┘...`, `|...|`):** kept flush-left (0 spaces) without trimming internal spacing.
  - Blank lines: empty `""`.
