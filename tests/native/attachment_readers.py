"""Run inside the worker image: every way of reading a file that the agent guide names."""

import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


def run(*command):
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, timeout=170)
    assert done.returncode == 0, (command, done.stdout[-800:], done.stderr[-800:])
    return done.stdout


# The same source runs with the documents environment, like the scripts an agent writes.
DOCUMENTS = r'''
import sys
from pathlib import Path
import docx, openpyxl, pandas, pdfplumber, pptx, xlrd
folder = Path(sys.argv[2])
if sys.argv[1] == "write":
    book = openpyxl.Workbook()
    book.active.title = "Prices"
    for row in (("Item", "Price"), ("Bell", 12), ("Light", 30), ("Total", "=SUM(B2:B3)")):
        book.active.append(row)
    book.save(folder / "prices.xlsx")
    text = docx.Document()
    text.add_heading("Return process")
    text.add_table(1, 1).cell(0, 0).text = "Refund after 14 days"
    text.save(folder / "process.docx")
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Checkout in three steps"
    slide.notes_slide.notes_text_frame.text = "Keep the guest checkout"
    deck.save(folder / "deck.pptx")
else:
    formulas = openpyxl.load_workbook(folder / "prices.xlsx")["Prices"]
    assert formulas["B4"].value == "=SUM(B2:B3)" and formulas.max_row == 4
    assert pandas.read_excel(folder / "prices.xlsx")["Price"][:2].tolist() == [12, 30]
    assert docx.Document(folder / "process.docx").tables[0].cell(0, 0).text == "Refund after 14 days"
    slide = pptx.Presentation(folder / "deck.pptx").slides[0]
    assert slide.notes_slide.notes_text_frame.text == "Keep the guest checkout"
    with pdfplumber.open(folder / "out/prices.pdf") as pdf:
        assert "Light" in pdf.pages[0].extract_text()
    assert xlrd.open_workbook(folder / "old/prices.xls").sheet_by_index(0).cell_value(3, 1) == 42
'''


def main():
    folder = Path(tempfile.mkdtemp())
    run("document-python", "-c", DOCUMENTS, "write", folder)
    # LibreOffice calculates the formula. Parallel conversions must not share a profile.
    names = ("prices.xlsx", "process.docx", "deck.pptx")
    jobs = [subprocess.Popen(["document-to-pdf", folder / name, folder / "out"], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True) for name in names]
    for name, job in zip(names, jobs):
        output, error = job.communicate(timeout=190)
        assert job.returncode == 0 and Path(output.strip()).is_file(), (name, error)
    assert "42" in run("pdftotext", "-layout", folder / "out/prices.pdf", "-")
    assert "Refund after 14 days" in run("pdftotext", "-layout", folder / "out/process.pdf", "-")
    run("soffice", f"-env:UserInstallation=file://{folder}/profile", "--headless", "--convert-to", "xls",
        "--outdir", folder / "old", folder / "prices.xlsx")
    run("document-python", "-c", DOCUMENTS, "read", folder)
    # A page becomes an image, and text in an image becomes readable again.
    run("pdftoppm", "-r", "100", "-png", "-f", "1", "-l", "1", folder / "out/deck.pdf", folder / "page")
    page = next(folder.glob("page*.png"))
    assert "image/png" in run("file", "--mime-type", page)
    assert "Checkout" in run("tesseract", page, "-", "-l", "deu+eng")
    with zipfile.ZipFile(folder / "files.zip", "w") as archive:
        archive.write(folder / "prices.xlsx", "inner/prices.xlsx")
    assert "prices.xlsx" in run("7z", "l", folder / "files.zip")
    run("7z", "x", folder / "files.zip", f"-o{folder}/unpacked")
    assert (folder / "unpacked/inner/prices.xlsx").read_bytes() == (folder / "prices.xlsx").read_bytes()
    run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120", folder / "clip.mp4")
    assert "duration=1.0" in run("ffprobe", "-v", "error", "-show_entries", "format=duration", folder / "clip.mp4")
    run("ffmpeg", "-v", "error", "-i", folder / "clip.mp4", "-frames:v", "1", folder / "frame.png")
    broken = folder / "missing.docx"
    assert subprocess.run(["document-to-pdf", broken], capture_output=True).returncode == 2
    print("PASS all attachment readers as user", os.getuid())


if __name__ == "__main__":
    main()
