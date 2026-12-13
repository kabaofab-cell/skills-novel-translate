# Korean-to-Thai Novel Translation Rules

Follow these standards whenever translating or fixing Thai novel chapters unless overridden by a project's own `Instruction*.md`, `โน๊ต.md`, or `Glossary.md`.

## 1. Accuracy & Completeness
- **Translate completely:** Translate every sentence and paragraph. Never summarize, condense, skip, or merge scenes.
- **Never invent:** Do not add new events, dialogue lines, or narrator commentary not present in the Korean source.
- **Preserve imagery & details:** Retain adverbs, gestures, physical reactions, emotional nuance, and Korean mimetic/onomatopoeic expressions (`의태어`/`의성어`) by rendering them naturally into evocative Thai prose.
- **Natural Thai literary prose:** Translate by meaning and context, never stiff word-for-word phrasing. Narration must flow vividly; dialogue must sound like real speech fitting each character's personality, age, status, and relationship.

## 2. Continuity, POV & Per-Novel Punctuation
- **Glossary first:** Strictly follow character names, titles, places, organizations, pronouns, and `[DO NOT]` rules in the project's `Glossary.md`. Never invent alternate spellings for established terms.
- **POV discipline:** Verify whether the novel uses 3rd-person narration (`เขา`/`เธอ`/ชื่อตัวละคร) or 1st-person narration (`ผม`/`ฉัน`). Never leak 1st-person narrator pronouns into 3rd-person narration, and never turn spoken dialogue or inner thoughts into 3rd-person `เขา`/`เธอ` by mistake.
- **Per-novel punctuation markers:** Respect each novel's established punctuation conventions from `โน๊ต.md` and prior translated chapters (for example, `“...”` for speech, `‘...’` for inner thoughts, `『...』` for flashbacks/quotes, `《...》` for chat/text messages, `[...]` for phone/system voices, `—”` for interrupted speech). Preserve special markers from the raw text using the project's convention rather than flattening them.

## 3. Output Hygiene
- **First-line chapter heading:** Every translated chapter file must start on line 1 (flush-left, 0 leading spaces) with `ตอนที่ 00n` (zero-padded to 3 digits, e.g. `ตอนที่ 001`, `ตอนที่ 010`, `ตอนที่ 109`). If the chapter has a title, keep it on the same line (e.g. `ตอนที่ 001: ชื่อตอน`), followed by one blank line before the first body paragraph.
- **Thai text only in output files:** No Korean Hangul (`가-힣`), no Japanese kana leaks (unless intentionally kept per `โน๊ต.md` / Glossary), no translator notes, no AI parenthetical glosses explaining idioms or puns, no markdown code fences, and no trailing end-of-chapter `■` markers unless the project uses them.
- **Invisible characters:** Strip zero-width joiners/non-joiners/word-joiners (`\u2060`, `\u2063`, `\u200b`, `\ufeff`) when reading raw text.
- **File safety:** Always read and write UTF-8. Never run blind Find & Replace on Thai pronouns (`ผม` means both "I" and "hair"; short words like `ข้า`, `เจ้า`, `กู` match inside unrelated Thai words; never use `(?![ก-๙])` as a word boundary).
