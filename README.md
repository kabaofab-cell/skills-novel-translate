# skills-novel-translate

Antigravity Skill สำหรับเวิร์กโฟลว์การแปลนิยาย (เกาหลี → ไทย) ครบวงจร ตั้งแต่เตรียมโปรเจกต์, OCR, แปลนิยาย, ซิงค์ Glossary, ไปจนถึง QC และจัดหน้าพร้อมขาย

## วิธีติดตั้ง (Installation)

### แบบที่ 1: ติดตั้งระดับ Global (ใช้ได้กับทุกโปรเจกต์)
คัดลอกโฟลเดอร์ `novel-translate` ไปวางไว้ที่:
- **Windows:** `C:\Users\<YourUser>\.gemini\config\skills\novel-translate\`
- **macOS / Linux:** `~/.gemini/config/skills/novel-translate/`

หรือใช้คำสั่ง Git Clone แล้วคัดลอกเฉพาะโฟลเดอร์ `novel-translate`:
```bash
git clone https://github.com/kabaofab-cell/skills-novel-translate.git
```

### แบบที่ 2: ติดตั้งระดับ Workspace (ใช้เฉพาะโปรเจกต์)
คัดลอกโฟลเดอร์ `novel-translate` ไปวางไว้ที่:
```text
<project-root>/.gemini/skills/novel-translate/
```

## โครงสร้างไฟล์
- `novel-translate/SKILL.md` — คำสั่งและคู่มือหลักของ Skill
- `novel-translate/references/` — กฎการแปล, กฎซ่อม OCR, กฎ Deep QC และรายละเอียดเวิร์กโฟลว์
- `novel-translate/resources/` — เทมเพลตสำหรับ Glossary, Note, QC Log และคู่มือ
- `novel-translate/scripts/` — สคริปต์ Python สำหรับรันเวิร์กโฟลว์อัตโนมัติ
