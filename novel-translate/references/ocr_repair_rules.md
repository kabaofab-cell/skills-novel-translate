# OCR Raw Preparation & Repair Rules

Follow these rules strictly when cleaning and repairing Korean OCR raw files before splitting or translating.

## 1. What AI OCR Repair Must Fix
- **Garbled Hangul / misrecognized glyphs:** Fix obvious OCR character errors using Korean grammar and surrounding context (e.g., broken jamo, wrong vowels/consonants, stray symbols embedded inside Korean words).
- **Spacing & broken lines:** Rejoin paragraphs that were split mid-sentence by page breaks or narrow PDF columns; separate run-together dialogue lines into clean paragraphs.
- **Broken punctuation & brackets:** Repair corrupted or mismatched quotation marks and special markers (`“ ”`, `‘ ’`, `『 』`, `《 》`, `[ ]`) while keeping the novel's original marker style intact.
- **Leftover OCR artifacts:** Remove stray page numbers (`12 / 345`, `**14**`), running book headers/footers, watermarks, and random OCR noise lines.

## 2. Strictly Forbidden During OCR Repair
- **DO NOT translate to Thai.** Output must remain clean Korean raw text.
- **DO NOT summarize, paraphrase, rewrite style, or drop sentences.** Every plot detail, dialogue, and narration line must remain intact.
- **DO NOT invent missing scenes or dialogue.** If a line is genuinely unreadable/corrupted beyond confident recovery, leave `[OCR? ...]` rather than fabricating content.
- **DO NOT alter chapter headings or special markers** (`1화`, `**1.**`, `『...』`, `《...》`, `[...]`) that indicate chapter breaks, phone calls, messages, or flashbacks.

## 3. Ask-First Policy for Splitting
- Always inspect file sizes (KB), line counts, and detected headings first.
- Report those numbers to the user and wait for confirmation on **whether to split**, **split mode** (by chapter headings vs max KB target), and **target output folder** before splitting any files.
- When splitting by size, split ONLY at chapter headings or blank paragraph boundaries — never mid-paragraph or mid-sentence.
