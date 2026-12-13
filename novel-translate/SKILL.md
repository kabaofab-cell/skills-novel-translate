---
name: novel-translate
description: >-
  Use this skill for Korean-to-Thai novel translation workflows: smart menu
  ("ทำต่อ", "เมนู"), project & OCR setup ("เตรียม", "เตรียมเรื่องนี้", "เตรียม OCR"),
  fast wave translation ("แปล 1-300", "แปลต่อ", "/goal แปลทั้งหมด"),
  Glossary sync ("ซิงค์", "ซิงค์ Glossary", "อัปเดต Glossary ทั้งเรื่อง"),
  QC & formatting ("QC", "จัดหน้า"), and publish-ready pipeline ("พร้อมขาย",
  "Deep QC ทั้งหมด", "เตรียมขายทั้งหมด", "ครบจบพร้อมขาย").
---

# Novel Translation Skill (1-Menu + 4-Command System)

Tool root (`<SKILL_DIR>`): **the folder that contains this `SKILL.md`** — resolve it from the path you used to open this file (e.g. `~/.gemini/config/skills/novel-translate` for global installs, or `<workspace>/.gemini/skills/novel-translate` for workspace installs). Never assume a fixed username/drive.
Script: `python "<SKILL_DIR>/scripts/novel_tool.py"` (every `novel_tool.py` below means this).
Workflows: call `run_workflow` with `ScriptPath="<SKILL_DIR>/scripts/<workflow>.py"`; `references/…` and `resources/…` are relative to `<SKILL_DIR>`.

> **Core Rules**
> 1. **Per-novel style:** Always inspect `โน๊ต.md`, `Glossary.md`, `Instruction*.md`, and existing `แปล/` to preserve that novel's exact punctuation markers and POV.
> 2. **Quiet chat:** Save chapters directly in UTF-8; never paste full chapters into chat.
> 3. **2-Gate Pause Policy:** Only pause for user confirmation at **Gate 1** (initial setup/style/Glossary in `เตรียม`) and **Gate 2** (before mass-replacing variants in `ซิงค์`). During `/goal`, run waves unattended between gates.
> 4. **Next-Step Menu:** When NOT running inside `/goal`, after finishing any command, call `ask_question` with the top 2–4 next-step options from `novel_tool.py status --json` so the user can continue with one click.
> 5. **Token budget:** Never read the whole `Glossary.md` into your own context to pass along — workflows build per-chapter context themselves via `novel_tool.py context` (filtered compact Glossary: rows whose Korean key appears in the raw + rows tagged `★` + `[DO NOT]`; โน๊ต.md trimmed to style/POV/punctuation/do-not sections). Tag only always-needed main characters with `★` in the Thai column. Preview with `novel_tool.py context --dir "<project_dir>" --raw "<raw_file>"`.

---

## Menu: `ทำต่อ` / `เมนู` (Zero-Token Smart Menu)
1. Run `novel_tool.py status --dir "<project_dir>" --json` (no manual file scanning needed).
2. Present a 2-line status summary (Raw, Translated, Remaining, Glossary count) and call `ask_question` using `recommended_actions` (putting the top action first as `(Recommended)`).

---

## Command 1: `เตรียม` *(Aliases: `เตรียมเรื่องนี้`, `สร้างเรื่องใหม่`, `เตรียม OCR`)*
1. Initialize missing folders/templates: `novel_tool.py init --dir "<project_dir>" --title "<title>"`
2. If `raw_ocr/` has files and `raw/` is empty: follow `references/workflow_details.md` §1 (`ocr-inspect` → ask before split → `ocr-preclean` → `ocr_workflow.py` with `model="flash"` → `split`).
3. Run `novel_tool.py inspect --dir "<project_dir>" --json`.
4. Read first 3–5 raw chapters (using `flash` subagent if needed) to detect POV, punctuation markers, and draft initial `Glossary.md`.
5. **Gate 1:** Present detected POV/markers and initial Glossary table to the user for confirmation before saving/translating.

---

## Command 2: `แปล [range | ทั้งหมด]` *(Aliases: `แปลต่อ`, `/goal แปล...`)*
1. Run `novel_tool.py inspect --dir "<project_dir>" --json` (or `status --json` if `แปลต่อ`/`ทั้งหมด`). Skim only `โน๊ต.md` §1 (POV/markers) to fill `style_notes` if needed — do NOT load the full Glossary or previous chapters into your own context (the workflow injects filtered context per chapter).
2. Split target range into **Waves of 30 chapters** (e.g., `1-30`, `31-60`, ...).
3. For each Wave, run `run_workflow` with `scripts/translate_workflow.py`:
   - `batch_size=5`, `model="inherit"`, `style_notes` = exact POV & punctuation conventions (short, one line).
   - Optional: `tail_lines=12` (continuity tail, non-blank lines), `max_raw_chars=9000` (longer raw chapters are auto-split at paragraph boundaries into sequential parts and merged).
   - Uses compact rules `references/translation_rules_compact.md`; QC fixes patch only affected lines via `edit_file` (`fix_scope=local`) or insert missing content (`fix_scope=content`).
4. **After each Wave:**
   - Verify `FAIL = 0` (fix any failed chapter first). QC FAILs on: paragraph count off by >10% (and ≥3), fewer “ ” dialogues than raw, Hangul leaks, AI artifacts, unbalanced quotes. Ellipsis count mismatch = WARN.
   - Auto-append discovered `new_terms` safely via `novel_tool.py append-glossary --glossary "<glossary_path>" --terms-json "<terms_json>"` so the next Wave uses them immediately.
   - Checkpoint progress in `โน๊ต.md` / `QC_log.md`.
5. Report concise summary (chapters written, QC status, terms appended).

---

## Command 3: `ซิงค์` *(Aliases: `ซิงค์ Glossary`, `อัปเดต Glossary ทั้งเรื่อง`, `ปรับศัพท์ทั้งเรื่อง`)*
Follow `references/workflow_details.md` §3:
1. Run `run_workflow` with `scripts/glossary_sync_workflow.py` (`chunk_size=15`, `wave_size=5`, `model="flash"`).
2. Run read-only variant audit across `แปล/` (never blindly replace substrings or pronouns; record source quirks in `[DO NOT]`).
3. Update `Glossary.md` with newly discovered entries.
4. **Gate 2:** Present the `variant → canonical` replacement table and **wait for user confirmation** before editing `แปล/`.
5. After confirmation: apply exact UTF-8 replacements, verify `0` residual variants and `FAIL = 0` via `novel_tool.py qc`, and log to `QC_log.md`.

---

## Command 4: `พร้อมขาย` *(Aliases: `Deep QC`, `จัดหน้า`, `QC`, `เตรียมขายทั้งหมด`, `ครบจบพร้อมขาย`)*
- If user explicitly asks for sub-steps only:
  - `QC [range]`: run `novel_tool.py qc --dir "<project_dir>" --chapters "<range>"` and group findings.
  - `จัดหน้า [range]`: run `novel_tool.py format --dir "<project_dir>" --chapters "<range>" --spaces 8`.
- For full **`พร้อมขาย` / `Deep QC ทั้งหมด` / `เตรียมขายทั้งหมด`**:
  1. Run `deep_qc_workflow.py` in **30-chapter waves** (`batch_size=5`, `spaces=8`, `model="inherit"`), enforcing `FAIL = 0` and checkpointing `QC_log.md` / `โน๊ต.md` after each wave.
  2. Run final `novel_tool.py format --dir "<project_dir>" --chapters "<full_range>" --spaces 8` and `novel_tool.py qc --dir "<project_dir>" --chapters "<full_range>" --json` confirming `FAIL = 0`.
  3. Report concise publish-readiness summary.
