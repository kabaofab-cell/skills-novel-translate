# Publish-Ready Deep QC & Prose Polishing Rules

Follow these editorial standards when running Deep QC on translated Korean-to-Thai novel chapters prior to publication/sale. Project-specific overrides in `โน๊ต.md`, `Glossary.md`, and `Instruction*.md` always take precedence.

## 1. Accuracy & Completeness (Verify Against `raw/`)
- **Paragraph-by-paragraph fidelity:** Compare every paragraph against the Korean raw chapter (when available). Restore any skipped sentences, dropped nuances, or omitted lines.
- **No condensation or invention:** Never summarize, condense, merge distinct beats unnecessarily, or invent events, dialogue lines, or narrator commentary absent from the Korean source.
- **Preserve sensory & emotional detail:** Retain physical reactions, gestures, pacing, and Korean mimetic/onomatopoeic expressions (`의태어`/`의성어`) by rendering them into vivid, natural Thai prose.

## 2. Publish-Ready Literary Thai Polish
- **Eliminate "translationese" (กลิ่นแปล):** Smooth out stiff word-for-word Korean structures, awkward passive constructions (`ถูก...` when unnatural in Thai), and overly long tangled sentences by breaking or re-ordering clauses for natural Thai rhythm while keeping exact meaning.
- **Fix repetition & clunky phrasing:** Vary repeated sentence starters, remove redundant subjects/pronouns where Thai context is clear, and fix distracting adjacent repeated words (unless intentional repetition for emotional emphasis in the raw).
- **Match tone & pacing:** Preserve tense atmosphere, quiet emotional beats, comedic timing, or intense action rhythm to read like a polished commercial Thai novel ready for sale.

## 3. Dialogue & Speech Register Discipline
- **Natural spoken Thai:** Dialogue must sound like real human speech matching each character's personality, age, social status, and emotional state.
- **Strict register transitions:** Respect `존댓말` (polite) vs `반말` (casual) levels and exact transition timing specified in `โน๊ต.md` and the Korean raw text. Never prematurely shift characters to casual speech or back to formal speech.

## 4. POV, Glossary & Continuity
- **Strict POV enforcement:** Follow the chapter's POV in `โน๊ต.md` (e.g., 3rd-person `เขา`/`เธอ`/character name vs 1st-person `ผม` or `ฉัน`). Never leak 1st-person narrator pronouns into 3rd-person narration, and never turn spoken dialogue or inner thoughts into 3rd-person pronouns by mistake.
- **Glossary lock:** Enforce exact Thai renderings for all character names, titles, nicknames, places, organizations, and special terms in `Glossary.md`.
- **Chapter-to-chapter continuity:** Verify continuity of tone, scene transition, and character naming against the previous chapter's tail.
- **Never blind Find & Replace pronouns:** Never run blanket regex/text replacements on Thai pronouns (`ผม`, `ฉัน`, `เขา`, `เธอ`, `ข้า`, `เจ้า`). Inspect context before changing any pronoun.

## 5. Spelling, Punctuation & Output Hygiene
- **Thai spelling & typography:** Correct typos, misplaced tone marks (`วรรณยุกต์`), missing vowels, and erratic Thai spacing.
- **Per-novel punctuation markers:** Strictly preserve the novel's established markers from `โน๊ต.md` (e.g., `“...”` speech, `‘...’` inner thoughts/emphasis, `- ...` phone voices, `*“...”*` clips/flashbacks, `> ...` boxed notes/charts, `---`/`***` scene breaks, `……`/`...` trailing off). Do not flatten or invent alternate markers.
- **Zero leaks & artifacts:** Remove any residual Korean Hangul (`가-힣`), unintended Japanese kana, invisible zero-width characters (`\u2060`, `\u2063`, `\u200b`, `\ufeff`, etc.), translator notes, AI parenthetical glosses, footnote superscripts (if `โน๊ต.md` specifies stripping them), markdown code fences, and trailing `■` markers (unless used by the project).

## 6. Strict DO NOT Rules & Quiet Output
- **Respect intentional raw quirks:** Never alter anything listed under `"สิ่งที่ห้ามแก้"` in `โน๊ต.md` or `[DO NOT]` in `Glossary.md` (e.g., intentional English brand names, censored `xx` placeholders, running gags/nicknames).
- **Direct UTF-8 save:** Write the polished Thai chapter directly to disk in UTF-8. Never output full chapter text in your final response.
