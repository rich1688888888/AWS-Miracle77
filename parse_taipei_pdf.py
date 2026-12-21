import fitz
import os

target_pdf = None
for f in os.listdir('.'):
    if f.endswith('.pdf') and os.path.getsize(f) == 152132:
        target_pdf = f
        break

if not target_pdf:
    for f in os.listdir('.'):
        if f.endswith('.pdf') and os.path.getsize(f) < 200000:
            target_pdf = f
            break

print("Target PDF found:", repr(target_pdf))
doc = fitz.open(target_pdf)
print(f"Total pages: {len(doc)}")

full_text = []
for page_num in range(len(doc)):
    page = doc[page_num]
    text = page.get_text()
    full_text.append(f"--- PAGE {page_num + 1} ---\n" + text)

with open('taipei_pdf_extracted.txt', 'w', encoding='utf-8') as f:
    f.write('\n\n'.join(full_text))

print("Successfully written taipei_pdf_extracted.txt")
