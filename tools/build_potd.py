"""
Build the LeetCode POTD repo + book from a catalog CSV and a folder of PDFs.

    pip install pypdf reportlab
    python build_potd.py --catalog catalog.csv --pdfs pdfs --out repo

Optional: if Ghostscript (`gs`) is installed, PDFs are compressed automatically
(150 dpi for the repo files, 110 dpi for the book) so the book stays small.

catalog.csv columns used: Day, Date, Problem #, Title, Difficulty,
Chapter (main pattern), PDF file name, LinkedIn post link.
Rows with an empty "PDF file name" are skipped (days you have no notes for yet).
Rows whose Chapter is "Bonus" go into a Bonus chapter at the end.
"""
import argparse, csv, os, re, shutil, subprocess, sys, tempfile
from collections import OrderedDict
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import Fit
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor

BOOK_NAME = "LeetCode-POTD-120-Days.pdf"
AUTHOR = "Rudransh Nemade"
LINKEDIN = "https://www.linkedin.com/in/rudransh-nemade-a6466b211/"

CHAPTERS = OrderedDict([
    ("Arrays & Hashing", "Count things, remember what you've seen, look it up in O(1)."),
    ("Two Pointers", "Two indexes walking towards each other, or in step. No extra space."),
    ("Sliding Window", "Grow the window on the right, shrink it on the left, never restart."),
    ("Prefix Sum", "Keep running totals so any range sum is a single subtraction."),
    ("Strings", "Character tricks, counting, and careful work on text."),
    ("Stack & Parentheses", "Match what opens with what closes. The stack remembers the order."),
    ("Linked List", "Walk the nodes and keep track of prev, curr and next."),
    ("Sorting", "Put things in order first. The answer often falls out after."),
    ("Binary Search", "If the answer is monotonic, guess the middle and throw half away."),
    ("Greedy", "Take the best choice right now, and show it never hurts later."),
    ("Heap & Priority Queue", "Always pull the smallest (or largest) item next, in log n."),
    ("Math & Number Theory", "Find the formula and skip the brute force."),
    ("Bit Manipulation", "XOR, masks and shifts: work on numbers one bit at a time."),
    ("Matrix & Geometry", "Grids, rectangles and circles. Mostly careful coordinates."),
    ("Simulation & Design", "Do exactly what the problem says, with the right data structure."),
    ("Trees", "Recursion that returns something useful from each subtree."),
    ("Graphs & Union-Find", "Nodes and edges: BFS, DFS, and merging groups with DSU."),
    ("Dynamic Programming", "Define the state, write the transition, reuse old answers."),
    ("Game Theory", "Both players play perfectly. Work out who wins."),
    ("Segment Tree & BIT", "Range queries with updates, each in log n."),
    ("Bonus", "Extra notes from outside the daily problem list."),
])
DIFF_ORDER = {"Easy": 0, "Medium": 1, "Hard": 2}

# Theme (matches the dark POTD notes)
BG, CARD, LINE = HexColor("#111318"), HexColor("#1A1D24"), HexColor("#232730")
TEXT, MUTED, ACCENT = HexColor("#E8E9EC"), HexColor("#8B919C"), HexColor("#5EC8B0")
GHOST = HexColor("#191C22")
W, H = 595.0, 842.0
M = 48  # page margin


def register_fonts():
    cands = {
        "Sans": ["/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "C:/Windows/Fonts/arial.ttf",
                 "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"],
        "Sans-Bold": ["/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf",
                      "/Library/Fonts/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"],
        "Mono": ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/consola.ttf",
                 "/System/Library/Fonts/Menlo.ttc"],
    }
    fallback = {"Sans": "Helvetica", "Sans-Bold": "Helvetica-Bold", "Mono": "Courier"}
    names = {}
    for key, paths in cands.items():
        names[key] = fallback[key]
        for p in paths:
            if os.path.exists(p):
                try:
                    pdfmetrics.registerFont(TTFont("POTD-" + key, p))
                    names[key] = "POTD-" + key
                    break
                except Exception:
                    pass
    return names


F = None  # fonts, set in main


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("'", "")).strip("-")


def gh_anchor(heading):
    return re.sub(r"[^a-z0-9 _-]", "", heading.lower()).replace(" ", "-")


def page_count(path):
    return len(PdfReader(path).pages)


def compress(src, dst, dpi):
    if not shutil.which("gs"):
        shutil.copy(src, dst)
        return
    cmd = ["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6",
           "-dDownsampleColorImages=true", f"-dColorImageResolution={dpi}", "-dColorImageDownsampleType=/Bicubic",
           "-dColorImageDownsampleThreshold=1.0", "-dAutoFilterColorImages=false", "-dColorImageFilter=/DCTEncode",
           "-dDownsampleGrayImages=true", f"-dGrayImageResolution={dpi}", "-dGrayImageDownsampleThreshold=1.0",
           "-dAutoFilterGrayImages=false", "-dGrayImageFilter=/DCTEncode",
           f"-dJPEGQ={82 if dpi >= 150 else 72}", f"-sOutputFile={dst}", src]
    ok = subprocess.run(cmd, capture_output=True).returncode == 0
    if not ok or not os.path.exists(dst) or os.path.getsize(dst) >= os.path.getsize(src) \
            or page_count(dst) != page_count(src):
        shutil.copy(src, dst)


# ---------- drawing helpers ----------
def bg(c):
    c.setFillColor(BG); c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(ACCENT); c.rect(M, H - 4, 40, 4, stroke=0, fill=1)


def label(c, x, y, text, color=MUTED, size=7.5, right=False):
    c.setFont(F["Sans-Bold"], size); c.setFillColor(color)
    text = text.upper()
    tw = pdfmetrics.stringWidth(text, F["Sans-Bold"], size) + 1.4 * (len(text) - 1)
    t = c.beginText(); t.setTextOrigin(x - tw if right else x, y); t.setCharSpace(1.4); t.textOut(text); t.setCharSpace(0)
    c.drawText(t)


def fit(text, font, size, width):
    if pdfmetrics.stringWidth(text, font, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > width:
        text = text[:-1]
    return text + "…"


def footer(c, right_text="LeetCode POTD"):
    c.setStrokeColor(LINE); c.setLineWidth(0.6); c.line(M, 46, W - M, 46)
    c.setFont(F["Sans"], 7.5); c.setFillColor(MUTED); c.drawString(M, 32, f"Notes by {AUTHOR}")
    c.setFont(F["Sans-Bold"], 7.5); c.setFillColor(TEXT); c.drawRightString(W - M, 32, right_text)


def draw_cover(path, stats, streak):
    c = canvas.Canvas(path, pagesize=(W, H)); bg(c)
    label(c, M, H - 50, "LeetCode daily · notes")
    label(c, W - M, H - 50, stats["range"], right=True)
    # ghost number
    c.setFont(F["Sans-Bold"], 230); c.setFillColor(GHOST); c.drawRightString(W - 20, H - 360, str(stats["days"]))
    label(c, M, H - 190, f"{stats['problems']} problems  ·  {stats['patterns']} patterns", ACCENT)
    c.setFont(F["Sans-Bold"], 46); c.setFillColor(TEXT)
    c.drawString(M, H - 245, f"{stats['days']} Days of"); c.drawString(M, H - 297, "LeetCode POTD")
    c.setFont(F["Sans"], 12); c.setFillColor(MUTED)
    c.drawString(M, H - 328, "Every daily problem I solved, with handwritten notes,")
    c.drawString(M, H - 344, "sorted by pattern instead of by date.")
    # streak grid
    gy = H - 410; label(c, M, gy + 26, "The streak")
    cols, cell, gap = 24, 15.5, 5.0
    for i, filled in enumerate(streak):
        r, k = divmod(i, cols)
        x, y = M + k * (cell + gap), gy - r * (cell + gap)
        c.setFillColor(ACCENT if filled else CARD)
        c.roundRect(x, y, cell, cell, 3, stroke=0, fill=1)
    rows = (len(streak) + cols - 1) // cols
    c.setFont(F["Sans"], 8); c.setFillColor(MUTED)
    c.drawString(M, gy - rows * (cell + gap) - 6, "One square per day. Filled = notes in this book.")
    # stat cards
    cy, ch = 196, 78
    cw = (W - 2 * M - 2 * 12) / 3
    cards = [(str(stats["problems"]), "problems"), (str(stats["patterns"]), "patterns"),
             (f"{stats['easy']} · {stats['medium']} · {stats['hard']}", "easy · medium · hard")]
    for i, (big, small) in enumerate(cards):
        x = M + i * (cw + 12)
        c.setFillColor(CARD); c.setStrokeColor(LINE); c.setLineWidth(0.8)
        c.roundRect(x, cy, cw, ch, 8, stroke=1, fill=1)
        c.setFont(F["Sans-Bold"], 24 if len(big) < 6 else 19); c.setFillColor(TEXT); c.drawString(x + 16, cy + 40, big)
        label(c, x + 16, cy + 18, small)
    # author
    c.setFillColor(ACCENT); c.rect(M, 128, 3, 44, stroke=0, fill=1)
    c.setFont(F["Sans-Bold"], 16); c.setFillColor(TEXT); c.drawString(M + 16, 154, AUTHOR)
    c.setFont(F["Sans"], 9.5); c.setFillColor(MUTED); c.drawString(M + 16, 136, LINKEDIN.replace("https://www.", ""))
    c.linkURL(LINKEDIN, (M, 128, M + 300, 172), relative=0)
    footer(c, "Start with the contents  →")
    c.showPage(); c.save()


def draw_contents(path, chapters, start_pages):
    """Returns list of (rect, target_page_index) link areas on page 0 of this PDF."""
    c = canvas.Canvas(path, pagesize=(W, H)); bg(c); links = []
    label(c, M, H - 50, "Contents")
    c.setFont(F["Sans-Bold"], 34); c.setFillColor(TEXT); c.drawString(M, H - 105, "Patterns in this book")
    c.setFont(F["Sans"], 10.5); c.setFillColor(MUTED)
    c.drawString(M, H - 128, "Pick a pattern, start with the easy ones, and try each problem before reading the notes.")
    y, rh = H - 170, 27.5
    label(c, M + 34, y + 6, "Pattern"); label(c, W - M - 150, y + 6, "Easy · Med · Hard"); label(c, W - M, y + 6, "Page", right=True)
    y -= 12
    for i, (name, items) in enumerate(chapters.items(), 1):
        c.setStrokeColor(LINE); c.setLineWidth(0.6); c.line(M, y, W - M, y)
        ty = y - 18
        c.setFont(F["Mono"], 9.5); c.setFillColor(ACCENT); c.drawString(M, ty, f"{i:02d}")
        c.setFont(F["Sans-Bold"], 12); c.setFillColor(TEXT); c.drawString(M + 34, ty, name)
        c.setFont(F["Sans"], 9); c.setFillColor(MUTED)
        e = sum(1 for r in items if r["Difficulty"] == "Easy")
        md = sum(1 for r in items if r["Difficulty"] == "Medium")
        hd = sum(1 for r in items if r["Difficulty"] == "Hard")
        c.drawString(M + 34 + pdfmetrics.stringWidth(name, F["Sans-Bold"], 12) + 10, ty, f"{len(items)}")
        c.drawString(W - M - 150, ty, f"{e}  ·  {md}  ·  {hd}")
        c.setFont(F["Mono"], 10); c.setFillColor(TEXT); c.drawRightString(W - M, ty, str(start_pages[name] + 1))
        links.append(((M, y - rh, W - M, y), start_pages[name]))
        y -= rh
    c.setStrokeColor(LINE); c.line(M, y, W - M, y)
    c.setFont(F["Sans"], 8.5); c.setFillColor(MUTED)
    c.drawString(M, y - 22, "Tap a pattern to jump to it. The bookmarks panel in your PDF reader lists every problem too.")
    footer(c)
    c.showPage(); c.save()
    return links


def draw_divider(path, n, name, desc, items, item_pages):
    c = canvas.Canvas(path, pagesize=(W, H)); bg(c); links = []
    label(c, M, H - 50, "LeetCode POTD")
    label(c, W - M, H - 50, f"{len(items)} problem{'s' if len(items) != 1 else ''}", right=True)
    c.setFont(F["Sans-Bold"], 260); c.setFillColor(GHOST); c.drawRightString(W - 18, H - 330, f"{n:02d}")
    label(c, M, H - 190, f"Chapter {n:02d}", ACCENT)
    size = 40 if pdfmetrics.stringWidth(name, F["Sans-Bold"], 40) < W - 2 * M else 32
    c.setFont(F["Sans-Bold"], size); c.setFillColor(TEXT); c.drawString(M, H - 236, name)
    c.setFont(F["Sans"], 12); c.setFillColor(MUTED); c.drawString(M, H - 262, desc)
    # list card
    rh = 26 if len(items) <= 14 else 22
    top = H - 310
    card_h = rh * len(items) + 44
    c.setFillColor(CARD); c.setStrokeColor(LINE); c.setLineWidth(0.8)
    c.roundRect(M, top - card_h, W - 2 * M, card_h, 10, stroke=1, fill=1)
    label(c, M + 18, top - 24, "In this chapter")
    label(c, W - M - 18, top - 24, "Page", right=True)
    y = top - 36
    for r, pg in zip(items, item_pages):
        ty = y - rh + 8
        num = r["Problem #"]
        c.setFont(F["Mono"], 9); c.setFillColor(ACCENT); c.drawString(M + 18, ty, num)
        title = fit(r["Title"], F["Sans"], 10.5, W - 2 * M - 200)
        c.setFont(F["Sans"], 10.5); c.setFillColor(TEXT); c.drawString(M + 64, ty, title)
        if r["Difficulty"]:
            c.setFont(F["Sans"], 8.5); c.setFillColor(MUTED); c.drawRightString(W - M - 58, ty, r["Difficulty"])
        c.setFont(F["Mono"], 9); c.setFillColor(TEXT); c.drawRightString(W - M - 18, ty, str(pg + 1))
        links.append(((M, y - rh, W - M, y), pg))
        y -= rh
    footer(c, name)
    c.showPage(); c.save()
    return links


def main():
    global F
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", default="catalog.csv")
    ap.add_argument("--pdfs", default="pdfs")
    ap.add_argument("--out", default="repo")
    ap.add_argument("--days", type=int, default=120, help="days covered, shown on the cover")
    a = ap.parse_args()
    F = register_fonts()

    rows = list(csv.DictReader(open(a.catalog, encoding="utf-8")))
    streak = [bool(r["PDF file name"].strip()) for r in rows if r["Chapter (main pattern)"] != "Bonus"][: a.days]
    use = [r for r in rows if r["PDF file name"].strip()]
    bad = [r for r in use if not os.path.exists(os.path.join(a.pdfs, r["PDF file name"].strip()))]
    if bad:
        print("These PDFs were not found in", a.pdfs)
        for r in bad:
            print(f"  {r['Day']} #{r['Problem #']} {r['Title']} -> {r['PDF file name']}")
        sys.exit(1)

    chapters = OrderedDict()
    for name in CHAPTERS:
        items = [r for r in use if r["Chapter (main pattern)"] == name]
        items.sort(key=lambda r: (DIFF_ORDER.get(r["Difficulty"], 9), r["Date"] or "9999"))
        if items:
            chapters[name] = items
    unknown = {r["Chapter (main pattern)"] for r in use} - set(CHAPTERS)
    if unknown:
        print("Unknown chapter names in the CSV:", unknown, "- add them to CHAPTERS"); sys.exit(1)

    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    os.makedirs(os.path.join(a.out, "book"))
    tmp = tempfile.mkdtemp()

    # 1) repo files (150 dpi) + book copies (110 dpi)
    print("Compressing PDFs..." if shutil.which("gs") else "Ghostscript not found: using PDFs as they are.")
    for ci, (name, items) in enumerate(chapters.items(), 1):
        folder = f"{ci:02d}-{slug(name)}"
        os.makedirs(os.path.join(a.out, folder), exist_ok=True)
        for r in items:
            src = os.path.join(a.pdfs, r["PDF file name"].strip())
            fname = f"{r['Problem #']}-{slug(r['Title'])}.pdf" if r["Problem #"].isdigit() else f"{slug(r['Title'])}.pdf"
            r["_repo"] = f"{folder}/{fname}"
            compress(src, os.path.join(a.out, r["_repo"]), 150)
            r["_book"] = os.path.join(tmp, fname)
            compress(src, r["_book"], 110)
            r["_pages"] = page_count(r["_book"])

    # 2) page plan: cover(0), contents(1), then divider + notes per chapter
    pg = 2; start = {}; item_pages = {}
    for name, items in chapters.items():
        start[name] = pg; pg += 1
        item_pages[name] = []
        for r in items:
            item_pages[name].append(pg); r["_page"] = pg; pg += r["_pages"]
    total_pages = pg

    days_rows = [r for r in use if r["Chapter (main pattern)"] != "Bonus"]
    dates = sorted(r["Date"] for r in rows if r["Date"] and r["Chapter (main pattern)"] != "Bonus")
    from datetime import date
    fmt = lambda d: date.fromisoformat(d).strftime("%b %Y")
    stats = dict(days=a.days, problems=len(days_rows),
                 patterns=len([c for c in chapters if c != "Bonus"]),
                 easy=sum(r["Difficulty"] == "Easy" for r in days_rows),
                 medium=sum(r["Difficulty"] == "Medium" for r in days_rows),
                 hard=sum(r["Difficulty"] == "Hard" for r in days_rows),
                 range=f"{fmt(dates[0])} – {fmt(dates[-1])}" if dates else "")

    cover = os.path.join(tmp, "_cover.pdf"); draw_cover(cover, stats, streak)
    contents = os.path.join(tmp, "_contents.pdf"); contents_links = draw_contents(contents, chapters, start)

    # 3) merge
    w = PdfWriter(); link_jobs = []
    w.append(cover, import_outline=False); w.append(contents, import_outline=False)
    link_jobs += [(1, rect, t) for rect, t in contents_links]
    w.add_outline_item("Cover", 0); w.add_outline_item("Contents", 1)
    for ci, (name, items) in enumerate(chapters.items(), 1):
        div = os.path.join(tmp, f"_div{ci}.pdf")
        dl = draw_divider(div, ci, name, CHAPTERS[name], items, item_pages[name])
        assert len(w.pages) == start[name]
        w.append(div, import_outline=False)
        link_jobs += [(start[name], rect, t) for rect, t in dl]
        parent = w.add_outline_item(f"{ci:02d}. {name}", start[name])
        for r in items:
            assert len(w.pages) == r["_page"]
            w.append(r["_book"], import_outline=False)
            title = f"{r['Problem #']}. {r['Title']}" if r["Problem #"].isdigit() else r["Title"]
            w.add_outline_item(title, r["_page"], parent=parent)
    # pypdf's append() also copies each file's own bookmarks; keep only ours
    for page_idx, rect, target in link_jobs:
        w.add_annotation(page_idx, Link(rect=rect, target_page_index=target, fit=Fit.fit()))
    w.page_mode = "/UseOutlines"
    w.add_metadata({"/Title": f"{stats['days']} Days of LeetCode POTD", "/Author": AUTHOR})
    book_path = os.path.join(a.out, "book", BOOK_NAME)
    w.write(book_path)

    # 4) README
    mb = os.path.getsize(book_path) / 1e6
    L = [f"# {stats['days']} Days of LeetCode POTD",
         "",
         f"Handwritten notes for every LeetCode Problem of the Day I solved from {stats['range'].replace('–', 'to')}: "
         f"**{stats['problems']} problems**, sorted by **pattern** instead of by date, so you can practise one topic at a time.",
         "",
         f"**Easy {stats['easy']} · Medium {stats['medium']} · Hard {stats['hard']}**",
         "",
         f"📘 **The whole thing as one book:** [book/{BOOK_NAME}](book/{BOOK_NAME}) "
         f"({total_pages} pages, {mb:.0f} MB, with clickable contents and bookmarks)",
         "",
         *([f"📋 **Tracker:** [tracker.csv](tracker.csv) has every daily problem with its LeetCode link and notes link. Open it in Excel or Google Sheets and tick them off as you go.", ""] if os.path.exists(os.path.join(a.out, "tracker.csv")) else []),
         "## How to use this",
         "",
         "1. Pick a pattern below. Start with the Easy problems in it.",
         "2. Open the problem on LeetCode and try it yourself first.",
         "3. Stuck, or done? Open the notes PDF to compare your approach.",
         "",
         "## Patterns",
         "",
         "| # | Pattern | Problems | Easy · Med · Hard |",
         "|---|---|---|---|"]
    for ci, (name, items) in enumerate(chapters.items(), 1):
        e = sum(r["Difficulty"] == "Easy" for r in items); md = sum(r["Difficulty"] == "Medium" for r in items)
        hd = sum(r["Difficulty"] == "Hard" for r in items)
        L.append(f"| {ci:02d} | [{name}](#{gh_anchor(f'{ci:02d} {name}')}) | {len(items)} | {e} · {md} · {hd} |")
    for ci, (name, items) in enumerate(chapters.items(), 1):
        L += ["", f"## {ci:02d} {name}", "", f"*{CHAPTERS[name]}*", "",
              "| Date | # | Problem | Difficulty | Notes |" + (" Post |" if any(r["LinkedIn post link"].strip() for r in use) else ""),
              "|---|---|---|---|---|" + ("---|" if any(r["LinkedIn post link"].strip() for r in use) else "")]
        for r in items:
            num = r["Problem #"]
            prob = f"[{r['Title']}](https://leetcode.com/problems/{slug(r['Title'])}/)" if num.isdigit() else r["Title"]
            line = f"| {r['Date']} | {num if num.isdigit() else ''} | {prob} | {r['Difficulty']} | [PDF]({r['_repo']}) |"
            if any(x["LinkedIn post link"].strip() for x in use):
                line += f" [post]({r['LinkedIn post link']}) |" if r["LinkedIn post link"].strip() else " |"
            L.append(line)
    L += ["", "---", "",
          f"Made by [{AUTHOR}]({LINKEDIN}). I post a new one on LinkedIn every day, and this repo grows with it.",
          "", "If this helped you, a ⭐ helps other people find it.", ""]
    open(os.path.join(a.out, "README.md"), "w", encoding="utf-8").write("\n".join(L))

    # 5) keep the catalog + this script in the repo so it can be rebuilt
    os.makedirs(os.path.join(a.out, "tools"), exist_ok=True)
    shutil.copy(a.catalog, os.path.join(a.out, "tools", "catalog.csv"))
    shutil.copy(os.path.abspath(__file__), os.path.join(a.out, "tools", "build_potd.py"))
    shutil.rmtree(tmp)
    print(f"Done: {len(use)} notes in {len(chapters)} chapters, book = {total_pages} pages, {mb:.1f} MB")
    print(f"Repo: {a.out}/   Book: {a.out}/book/{BOOK_NAME}")


if __name__ == "__main__":
    main()
