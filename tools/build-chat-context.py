"""Rebuild the chat assistant's background text from the live site files.

Run from the repo root whenever the website pages or the resume PDF change:

    python tools/build-chat-context.py

It writes two plain-text files that api/src/context/systemPrompt.js reads:
  - api/src/context/website.txt     (text of the 4 main pages)
  - api/src/context/resume-pdf.txt  (text of public/daniel-taylor-resume.pdf)

api/src/context/bio.txt (Dan's personal bio) is edited by hand, not generated.

Needs only Python's standard library, plus Poppler's `pdftotext` for the PDF
(on this machine: C:/ProgramData/chocolatey/bin/pdftotext.exe). This is a
maintenance helper only: it is not deployed and the website does not use it.
"""

import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, "public")
OUT_DIR = os.path.join(ROOT, "api", "src", "context")

PAGES = [
    ("Home page (index.html)", "index.html"),
    ("Resume page (resume.html)", "resume.html"),
    ("Skills page (skills.html)", "skills.html"),
    ("Projects page (projects.html)", "projects.html"),
]

# Text inside these is site chrome (menu, chat widget, scripts), not content.
SKIP_TAGS = {"nav", "script", "style", "noscript", "button", "form", "svg"}
BLOCK_TAGS = {"p", "div", "section", "article", "header", "main", "footer",
              "ul", "ol", "table", "tr", "br", "hr", "figure", "address"}
HEADINGS = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "##### ", "h6": "###### "}
VOID_TAGS = {"br", "hr", "img", "input", "meta", "link", "source", "wbr"}


class PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip_depth = 0
        self.stack = []

    def _skipping(self):
        return self.skip_depth > 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        is_chat = (a.get("id") or "").startswith("chat") or "chat-" in cls
        if tag not in VOID_TAGS:
            starts_skip = tag in SKIP_TAGS or is_chat or self._skipping()
            self.stack.append((tag, starts_skip))
            if starts_skip:
                self.skip_depth += 1
        if self._skipping():
            return
        if tag in HEADINGS:
            self.out.append("\n\n" + HEADINGS[tag])
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag in BLOCK_TAGS:
            self.out.append("\n")
        elif tag == "a" and a.get("href", "").startswith(("http", "mailto:")):
            self._href = a["href"]

    def handle_endtag(self, tag):
        # pop to the matching tag (tolerates sloppy HTML)
        while self.stack:
            t, skipped = self.stack.pop()
            if skipped:
                self.skip_depth -= 1
            if t == tag:
                break
        if self._skipping():
            return
        if tag in HEADINGS or tag in BLOCK_TAGS or tag == "li":
            self.out.append("\n")
        if tag == "a" and getattr(self, "_href", None):
            href = self._href.replace("mailto:", "")
            self.out.append(f" ({href})")
            self._href = None

    def handle_data(self, data):
        if not self._skipping():
            self.out.append(re.sub(r"\s+", " ", data))

    def text(self):
        t = "".join(self.out)
        t = re.sub(r"[ \t]+", " ", t)
        t = re.sub(r" *\n *", "\n", t)
        t = re.sub(r"\n- (\n|$)", "\n", t)
        t = re.sub(r"\n\n+(?=- )", "\n", t)      # no blank lines inside lists
        t = re.sub(r"\n{3,}", "\n\n", t)
        return t.strip()


def page_text(filename, keep_footer):
    with open(os.path.join(PUBLIC, filename), encoding="utf-8") as f:
        html = f.read()
    # only the page's own content; the footer is identical on every page
    body = re.search(r"<body[^>]*>(.*)</body>", html, re.S).group(1)
    if not keep_footer:
        body = re.sub(r"<footer.*?</footer>", "", body, flags=re.S)
    p = PageText()
    p.feed(body)
    return p.text()


def find_pdftotext():
    for cand in ("C:/ProgramData/chocolatey/bin/pdftotext.exe", shutil.which("pdftotext")):
        if cand and os.path.exists(cand):
            return cand
    sys.exit("pdftotext not found: install Poppler (choco install poppler)")


def main():
    parts = []
    for i, (title, filename) in enumerate(PAGES):
        parts.append(f"==== {title} ====\n\n{page_text(filename, keep_footer=(i == 0))}")
    website = "\n\n\n".join(parts) + "\n"
    with open(os.path.join(OUT_DIR, "website.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(website)

    pdf = subprocess.run(
        [find_pdftotext(), "-layout", "-enc", "UTF-8",
         os.path.join(PUBLIC, "daniel-taylor-resume.pdf"), "-"],
        capture_output=True, check=True).stdout.decode("utf-8")
    pdf = pdf.replace("\f", "\n")
    pdf = "\n".join(line.rstrip() for line in pdf.splitlines())
    pdf = re.sub(r"\n{3,}", "\n\n", pdf).strip() + "\n"
    # Keep Dan's phone number out of the chatbot: point to the PDF instead.
    pdf = re.sub(r"Mobile/WhatsApp:\s*\+?[\d ()-]{7,}",
                 "Mobile/WhatsApp: (number on the downloadable resume PDF)", pdf)
    with open(os.path.join(OUT_DIR, "resume-pdf.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(pdf)

    for name in ("website.txt", "resume-pdf.txt", "bio.txt"):
        path = os.path.join(OUT_DIR, name)
        if os.path.exists(path):
            n = os.path.getsize(path)
            print(f"{name}: {n:,} bytes (~{n // 4:,} tokens)")


if __name__ == "__main__":
    main()
