#!/usr/bin/env python3
"""term_lessons: read a public page, learn its terms, one sheet page per term.

  term_lessons.py learn PAGE...   ask your model for the terms of each page; keep the lessons that pass
  term_lessons.py show            print the lessons that wait for a sheet, so you can read them
  term_lessons.py sheet NAME      write NAME.html (and NAME.pdf with a Chromium browser), one term a page
  term_lessons.py send NAME       put NAME.pdf on your reMarkable, as a new document
  term_lessons.py feed            write terms.json, the terms on your sheets, for a phone widget

A PAGE is an https address, or a local file for the demo. The text of the page goes to the model
you configured, so give it public pages only.

The rule that makes it safe to learn from: a model can write a fluent lesson that is wrong. So each
lesson must carry quotes, and a program, not the model, looks each quote up on the page. A lesson
whose quotes are not there word for word is refused. That proves where the lesson came from. It
does not prove that the lesson is right: read it with `show` before you print it.
"""

from __future__ import annotations

import argparse
import bisect
import contextlib
import html
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.parse
import urllib.request
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from string import Template
from typing import Any

try:
    import fcntl
except ImportError:
    fcntl = None

Lesson = dict[str, Any]
HERE = Path(__file__).resolve().parent

DEFAULTS: dict[str, Any] = {
    "folder": "~/term-lessons",
    # Any program that reads a prompt on stdin and prints the answer. This one gets no tools: a web
    # page can hold text written to steer a model, and a model with no tools can only answer.
    "model_command": [
        "claude", "-p", "--safe-mode", "--tools", "", "--strict-mcp-config",
        "--no-session-persistence",
    ],
    "browser": "chromium",
    "tablet_command": "rmapi",
    "tablet_folder": "/Terms",
    "terms_per_page": 6,
    "terms_per_sheet": 12,
    "projects": [],
}  # fmt: skip

TEXTS = {"term": 60, "meaning": 200, "explain": 500, "eli5": 300, "picture": 300, "ask": 300, "recall": 200}
LISTS = {"uses": (2, 3, 220), "quotes": (1, 3, 400)}  # the fewest and the most items, characters of each
SHORTEST_QUOTE = 30  # characters: a shorter quote proves little
PAGE_CHARS = 30_000  # of the page text that the model reads
PAGE_BYTES = 5_000_000
MODEL_SECONDS = 600

# The sections of a lesson, in the order of the page. To add one of your own: a line here, its most
# characters in TEXTS, and what it must say in prompt.txt. The lessons you have stay as they are. The
# demo's answer needs it too: add it to each lesson of examples/answer.json, then save what
# examples/run.sh prints as examples/expected-output.txt.
SECTIONS = {
    "explain": "What it is.",
    "uses": "Where you meet it.",
    "eli5": "Like you are five.",
    "picture": "Picture it.",
    "quotes": "The page says.",
    "ask": "Ask.",
    "recall": "Test yourself.",
}


class Problem(Exception):
    """Something the person can fix; main() prints it without a traceback."""


# --- the page


class PageText(HTMLParser):
    """The text of an HTML page, with a line break where a block starts or ends."""

    HIDDEN = frozenset({"script", "style", "noscript", "template", "svg", "head"})
    BLOCKS = frozenset({
        "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt", "figcaption",
        "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol",
        "p", "pre", "section", "table", "td", "th", "tr", "ul",
    })  # fmt: skip

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden: list[str] = []
        self.moved = False  # the page sends a browser on to a page

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta" and (dict(attrs).get("http-equiv") or "").casefold() == "refresh":
            self.moved = self.moved or "url=" in (dict(attrs).get("content") or "").casefold()
        if tag == "body":
            self.hidden.clear()  # a page may leave out </head>
        elif tag in self.HIDDEN:
            self.hidden.append(tag)
        elif tag == "br":
            self.parts.append(" ")  # a line break can stand inside a sentence
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.hidden:
            while self.hidden.pop() != tag:
                pass
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(" ".join(data.split("\n")))


def text_of(source: str) -> str:
    """The text of an HTML source, one block a line."""
    parser = PageText()
    parser.feed(source)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    text = "\n".join(line for line in lines if line)
    if parser.moved and len(text) < 1000:  # a whole article may reload itself
        raise Problem("the page only leads to another page: open it in a browser and give that address")
    return text


# The foot of a printed page, "Name   Title   [Page 7]", and the head of the next one: a sentence can
# run across them. The mark ends its line and stands apart: "as shown on [Page 7]" is text.
PAGE_BREAK = re.compile(
    r"(?<!\s)\s*\n(?:[^\n]*[ \t]{2,})?\[Page \d+\][ \t]*(?=\n|\Z)(?:\s*\f[^\n]*\n[^\n]*\n)?\s*"
)


def text_of_plain(source: str) -> str:
    """The text of a plain-text source, one paragraph a line: a line break there ends no sentence."""
    source = PAGE_BREAK.sub("\n", source.replace("\r\n", "\n"))
    blocks = (" ".join(block.split()) for block in re.split(r"\n\s*\n", source))
    return "\n".join(block for block in blocks if block)


def read_page(page: str) -> str:
    """The text of an https page or of a local file."""
    try:
        scheme = urllib.parse.urlsplit(page).scheme
        if not scheme:
            return text_of(Path(page).read_text(encoding="utf-8"))
        if scheme != "https":
            raise Problem(f"{page}: give an https address")
        # an address as a browser shows it may hold letters like "\u00f3"; a request may not
        address = urllib.parse.quote(page, safe="%/:=&?~#+!$,;'@()*[]")
        request = urllib.request.Request(address, headers={"User-Agent": "term-lessons/0.1"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            if urllib.parse.urlsplit(answer.geturl()).scheme != "https":
                raise Problem(f"{page} leads to a page that is not https")
            kind = answer.headers.get_content_type()
            if kind not in ("text/html", "application/xhtml+xml", "text/plain"):
                raise Problem(f"{page} is {kind}, not a page of text")
            raw = answer.read(PAGE_BYTES + 1)
            charset = answer.headers.get_content_charset() or "utf-8"
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise Problem(f"cannot read {page}: {error}") from error
    if len(raw) > PAGE_BYTES:
        raise Problem(f"{page} is larger than {PAGE_BYTES} bytes")
    try:
        source = raw.decode(charset, errors="replace")
    except LookupError:
        source = raw.decode("utf-8", errors="replace")
    return text_of_plain(source) if kind == "text/plain" else text_of(source)


# --- the check: plain code, no model

SAME = str.maketrans({
    "\N{LEFT SINGLE QUOTATION MARK}": "'",
    "\N{RIGHT SINGLE QUOTATION MARK}": "'",
    "\N{LEFT DOUBLE QUOTATION MARK}": '"',
    "\N{RIGHT DOUBLE QUOTATION MARK}": '"',
    "\N{EN DASH}": "-",
    "\N{EM DASH}": " - ",
    "\N{NO-BREAK SPACE}": " ",
    "\N{PILCROW SIGN}": None,
    "\N{SOFT HYPHEN}": None,
    "\N{ZERO WIDTH SPACE}": None,
})  # fmt: skip
NOTE_MARK = re.compile(r"\[(?:\d{1,3}|[a-z]|citation needed)\]")  # "[3]" on an encyclopedia page
SENTENCE_GAP = re.compile(r"[.!?][\"')\]]*( )(?=\S)")
# A dot after one of these, or after a single letter ("i.e.", "U.S."), ends no sentence. A sentence
# that does end so is joined with the next one: the check then asks for both, the safe side.
SHORT = re.compile(
    r"(?:\.\.|(?<!\w)(?:[^\W\d]|vs|etc|approx|max|min|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|gen|"
    r"ca|cf|al|fig|no|nos|eq|sec|ch|vol|pp|ed|eds|dr|mr|mrs|ms|prof|st|jr|sr|inc|ltd|co|corp|dept|est))"
    r"\.[\"')\]]*$",
    re.IGNORECASE,
)
ADDRESS = re.compile(r"://|\bwww\.|\b[\w-]+\.[a-z]{2,}/|\b(?:curl|wget)\s+(?:-\S+\s+(?:[^-\s]\S*\s+)?)*\S+\.[a-z]{2,}", re.IGNORECASE)


def comparable(text: str) -> str:
    """The text with the marks that a page and a copy of it may print in two ways made one."""
    return " ".join(NOTE_MARK.sub("", text).translate(SAME).split())


def names(term: str, text: str) -> bool:
    """True when the text holds the words of the term in a row, whatever the hyphens or a plural
    ending. The case counts only for a term in capitals: "It" does not name "IT"."""
    words = [re.escape(word) for word in re.split(r"[\s-]+", comparable(term)) if word]
    pattern = rf"(?<![\w-]){r'[\s-]+'.join(words)}(?:e?s)?(?![\w-])"
    case = 0 if term.isupper() else re.IGNORECASE
    return bool(words) and re.search(pattern, comparable(text), case) is not None


def sentences(block: str) -> list[tuple[int, int]]:
    """Where each sentence of a comparable block starts and ends. A sentence ends at a mark and a
    space, when no lowercase letter, digit or dash follows and the mark is not the dot of a short form."""
    found, start = [], 0
    for gap in SENTENCE_GAP.finditer(block):
        follows = block[gap.end()]
        near = max(start, gap.start(1) - 12)  # longer than each short form
        goes_on = follows.islower() or follows.isdigit() or follows == "-"
        if not goes_on and not SHORT.search(block, near, gap.start(1)):
            found.append((start, gap.start(1)))
            start = gap.end()
    return [*found, (start, len(block))]


def on_page(quote: str, page: str) -> bool:
    """True when the quote is one or more whole sentences of one block of the page, word for word;
    only the dot at its end may be missing. Whole, because a part of a sentence can drop a "not".
    Plain rules find the sentences, so a rare name that ends in a mark ("Yahoo! Mail") still cuts
    one: read each lesson."""
    wanted = comparable(quote)
    if len(wanted) < SHORTEST_QUOTE or wanted[0].islower():
        return False
    for block in map(comparable, page.split("\n")):
        spans = sentences(block)
        ends = [end for _, end in spans]
        for start, _ in spans:
            if block.startswith(wanted, start):
                stop = start + len(wanted)
                end = ends[bisect.bisect_left(ends, stop)]  # the nearest one
                if not block[stop:end].strip(".\"')]"):
                    return True
    return False


def why_not(lesson: Any, page: str) -> str:
    """Why a lesson of the model is refused; "" when it passes."""
    if not isinstance(lesson, dict) or set(lesson) != {*TEXTS, *LISTS}:
        return "its keys are not the keys of a lesson"
    for key, most in TEXTS.items():
        if not isinstance(lesson[key], str) or not 0 < len(lesson[key].strip()) <= most:
            return f"{key} is empty, too long or no text"
    for key, (fewest, most, longest) in LISTS.items():
        items = lesson[key]
        if not isinstance(items, list) or not fewest <= len(items) <= most:
            return f"{key} needs {fewest} to {most} items"
        if not all(isinstance(each, str) and 0 < len(each.strip()) <= longest for each in items):
            return f"an item of {key} is empty, too long or no text"
    texts = [*(lesson[key] for key in TEXTS), *(each for key in LISTS for each in lesson[key])]
    if not all(" ".join(each.split()).isprintable() for each in texts):
        return "a text holds a character that does not print"
    if any(ADDRESS.search(each) for each in texts):
        return "a text holds a web address"
    if not lesson["recall"].strip().endswith("?"):
        return "recall is not a question"
    if not all(on_page(quote, page) for quote in lesson["quotes"]):
        return "a quote is not a whole sentence of the page"
    if not any(names(lesson["term"], quote) for quote in lesson["quotes"]):
        return "no quote names the term"
    return ""


# --- the model


def prompt_for(page: str, known: list[str], settings: dict[str, Any]) -> str:
    about = "; ".join(settings["projects"])
    prompt = (HERE / "prompt.txt").read_text(encoding="utf-8")
    try:
        return Template(prompt).substitute(
            count=settings["terms_per_page"],
            known=", ".join(known) or "none",
            projects=f"\n  Set it in one of the person's projects: {about}" if about else "",
            page=page[:PAGE_CHARS],
        )
    except (KeyError, ValueError) as error:
        raise Problem(f"prompt.txt: write $$ for a dollar sign ({error})") from error


def ask_model(prompt: str, command: list[str]) -> list[Any]:
    """The lessons in the model's answer. The prompt goes on stdin: an argument can be read by the
    other users of a machine."""
    try:
        done = subprocess.run(
            command, check=False, input=prompt, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=MODEL_SECONDS,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Problem(f"the model command did not run: {error}") from error
    if done.returncode != 0:
        said = (done.stderr.strip() or done.stdout.strip())[-300:]
        raise Problem(f"the model command failed (exit {done.returncode}): {said}")
    start, end = done.stdout.find("{"), done.stdout.rfind("}")
    try:
        answer = json.loads(done.stdout[start : end + 1])
    except ValueError as error:
        raise Problem("the model's answer holds no JSON object") from error
    lessons = answer.get("lessons") if isinstance(answer, dict) else None
    if not isinstance(lessons, list):
        raise Problem("the model's answer holds no list of lessons")
    return lessons


# --- the store


def load(folder: Path) -> list[Lesson]:
    """The lessons you have. A section that a lesson was made without is empty, so a version of this
    tool with one more section still reads them."""
    path = folder / "lessons.json"
    empty: Lesson = {**dict.fromkeys(TEXTS, ""), **{key: [] for key in LISTS}, "source": "", "sheet": ""}
    try:
        lessons = [{**empty, **each} for each in json.loads(path.read_text(encoding="utf-8"))["lessons"]]
        for each in lessons:
            if not all(isinstance(each[key], type(value)) for key, value in empty.items()):
                raise ValueError("a lesson has a value of another type")
            if not each["term"] or not all(isinstance(item, str) for key in LISTS for item in each[key]):
                raise ValueError("a lesson has no term, or a list that is not of texts")
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Problem(f"{path} is not a file of lessons ({error}); nothing was changed") from error
    return lessons


@contextlib.contextmanager
def alone(folder: Path) -> Iterator[None]:
    """One run at a time reads and writes the store; another one waits here. (Windows has no fcntl:
    there, run one command at a time.)"""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".lock").open("w") as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_whole(path: Path, text: str) -> None:
    """Write a file in one step: a stop in the middle leaves the old file, never half of a new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_name(f".{path.name}.{os.getpid()}")
    try:
        half.write_text(text, encoding="utf-8")
        os.replace(half, path)
    finally:
        half.unlink(missing_ok=True)


def save(folder: Path, lessons: list[Lesson]) -> None:
    text = json.dumps({"lessons": lessons}, indent=2, ensure_ascii=False)
    write_whole(folder / "lessons.json", text + "\n")


# --- the commands


def tidy(lesson: Lesson, source: str) -> Lesson:
    """The lesson as it is kept: each text on one line, and where it came from."""
    texts = {key: " ".join(lesson[key].split()) for key in TEXTS}
    lists = {key: [" ".join(each.split()) for each in lesson[key]] for key in LISTS}
    return {**texts, **lists, "source": source, "sheet": ""}


def learn(pages: list[str], folder: Path, settings: dict[str, Any]) -> bool:
    """Read each page and keep its lessons that pass; False when a page or its call failed."""
    good = True
    for page in pages:
        asked = [each["term"] for each in load(folder)]
        try:
            text = read_page(page)
            if not text.strip():
                raise Problem(f"{page} holds no text (a page drawn by a script?)")
            found = ask_model(prompt_for(text, asked, settings), settings["model_command"])
        except Problem as problem:
            print(f"failed   {problem}" if page in str(problem) else f"failed   {page}: {problem}")
            good = False
            continue
        with alone(folder):
            keep(found, text, page, folder)
    return good


def keep(found: list[Any], text: str, page: str, folder: Path) -> None:
    """Add the lessons that pass to the store as it is now: the model took a while, and another run
    may have changed it."""
    lessons = load(folder)
    known = {each["term"].casefold() for each in lessons}
    for lesson in found:
        reason = why_not(lesson, text)
        term = lesson.get("term") if isinstance(lesson, dict) else None
        label = " ".join(term.split())[:60] if isinstance(term, str) else "(no term)"
        if not label.isprintable():
            label = "(no term)"
        if reason:
            print(f"refused  {label}: {reason}")
        elif label.casefold() in known:
            print(f"known    {label}")
        else:
            known.add(label.casefold())
            lessons.append(tidy(lesson, page))
            print(f"kept     {label}")
    save(folder, lessons)


def host_of(source: str) -> str:
    return urllib.parse.urlsplit(source).hostname or Path(source).name


def section(lesson: Lesson, key: str) -> list[str]:
    """The lines of one section; of the quotes, the first that names the term, with its site."""
    if key == "quotes":
        naming = [quote for quote in lesson["quotes"] if names(lesson["term"], quote)]
        return [f'"{quote}" ({host_of(lesson["source"])})' for quote in naming[:1]]
    value = lesson[key]
    return value if isinstance(value, list) else [value] if value else []


def as_text(lesson: Lesson) -> str:
    lines = [lesson["term"].upper(), lesson["meaning"]]
    for key, label in SECTIONS.items():
        lines += [f"  {label:<18} {line}" for line in section(lesson, key)]
    return "\n".join(lines)


def as_article(lesson: Lesson) -> str:
    parts = [f"<h2>{html.escape(lesson['term'])}</h2>"]
    parts.append(f'<p class="meaning">{html.escape(lesson["meaning"])}</p>')
    for key, label in SECTIONS.items():
        lines = [html.escape(line) for line in section(lesson, key)]
        if key in LISTS and key != "quotes" and lines:
            items = "".join(f"<li>{line}</li>" for line in lines)
            parts.append(f'<p><b>{label}</b></p><ul class="{key}">{items}</ul>')
        else:
            parts += [f'<p class="{key}"><b>{label}</b> {line}</p>' for line in lines]
    parts.append('<p class="own">in your own words</p>')
    return "<article>\n" + "\n".join(parts) + "\n</article>"


def print_pdf(browser: str, page: Path, pdf: Path) -> None:
    """Print the page. The PDF gets its name only when it is whole: a stopped print leaves none."""
    half = pdf.with_name(f"{pdf.stem}.half.pdf")  # no sheet name holds a dot
    try:
        run_browser(browser, page, half)
        os.replace(half, pdf)
    finally:
        half.unlink(missing_ok=True)


def run_browser(browser: str, page: Path, pdf: Path) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        command = [
            browser, "--headless", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
            f"--user-data-dir={profile}", f"--print-to-pdf={pdf}", page.as_uri(),
        ]  # fmt: skip
        try:
            done = subprocess.run(command, check=False, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"the browser did not print: {error}") from error
    if done.returncode != 0 or not pdf.is_file() or not pdf.stat().st_size:
        raise Problem(f"the browser wrote no PDF (exit {done.returncode}): {done.stderr[-300:]}")


def make_sheet(name: str, folder: Path, settings: dict[str, Any], pdf: bool) -> None:
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        raise Problem("a sheet name is lowercase words and numbers joined by dashes: rust-1")
    page, printed = folder / f"{name}.html", folder / f"{name}.pdf"
    lessons = load(folder)
    browser = shutil.which(settings["browser"]) if pdf else None
    if browser and page.exists() and not printed.exists() and any(e["sheet"] == name for e in lessons):
        print_pdf(browser, page.resolve(), printed.resolve())  # made before there was a browser
        print(f"file     {printed.name}")
        return
    if page.exists() or printed.exists() or any(each["sheet"] == name for each in lessons):
        raise Problem(f"a sheet {name} exists already: pick a new name")  # you may have written on it
    chosen = [each for each in lessons if not each["sheet"]][: settings["terms_per_sheet"]]
    if not chosen:
        raise Problem("no lesson waits for a sheet: run learn first")
    template = Template((HERE / "sheet.html").read_text(encoding="utf-8"))
    try:
        filled = template.substitute(sheet=name, terms="\n".join(map(as_article, chosen)))
    except (KeyError, ValueError) as error:
        raise Problem(f"sheet.html: write $$ for a dollar sign ({error})") from error
    try:
        write_whole(page, filled)
        if browser:
            print_pdf(browser, page.resolve(), printed.resolve())
        for each in chosen:
            each["sheet"] = name
        save(folder, lessons)
    except BaseException:  # no half sheet: the same name works on the next try
        page.unlink(missing_ok=True)
        printed.unlink(missing_ok=True)
        raise
    print(f"sheet    {name}: {len(chosen)} terms, each starts a page")
    print(f"file     {page.name}")
    if browser:
        print(f"file     {printed.name}")
    elif pdf:
        print(f"no PDF   {settings['browser']} is not installed: open {page.name} and print it to a PDF,")
        print(f"         or set browser in the config and run sheet {name} again")


def tablet(settings: dict[str, Any], *arguments: str) -> str:
    """Run one rmapi command; -ni: it fails when you are not signed in, and never asks for a code."""
    command = [settings["tablet_command"], "-ni", *arguments]
    try:
        done = subprocess.run(
            command, check=False, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Problem(f"{' '.join(command[:3])} did not finish: {error}") from error
    if done.returncode != 0:
        said = (done.stderr.strip() or done.stdout.strip())[-300:]
        raise Problem(f"{' '.join(command[:3])} failed (exit {done.returncode}): {said}")
    return done.stdout


def on_tablet(settings: dict[str, Any], folder: str) -> set[str]:
    """The names in a folder of the tablet's cloud now. ls alone reads a local copy: refresh first."""
    tablet(settings, "refresh")
    lines = tablet(settings, "ls", folder).splitlines()
    return {found[1] for line in lines if (found := re.fullmatch(r"\[[df]\]\s+(.+)", line))}


def send(name: str, folder: Path, settings: dict[str, Any]) -> None:
    """Put a sheet on the tablet as a new document. Nothing there is replaced, moved or deleted: you
    may have written on it."""
    pdf, target = folder / f"{name}.pdf", settings["tablet_folder"]
    if not re.fullmatch(r"/[\w -]+", target):
        raise Problem("tablet_folder is one folder at the top: /Terms")
    if not any(each["sheet"] == name for each in load(folder)) or not pdf.is_file():
        raise Problem(f"no sheet {name} with a PDF in {folder}: run sheet first")
    if target[1:] not in on_tablet(settings, "/"):
        tablet(settings, "mkdir", target)
    if name in on_tablet(settings, target):
        raise Problem(f"{target}/{name} is on the tablet already: nothing was sent")
    tablet(settings, "put", str(pdf.resolve()), target)
    if name not in on_tablet(settings, target):
        raise Problem(f"{target} does not show {name} after the put: look on the tablet, then try again")
    print(f"sent     {target}/{name}: sync the tablet to see it")


def feed(folder: Path) -> None:
    """Write terms.json for a widget: only the terms on a sheet, because you read those before."""
    shown = ("term", "meaning", *(key for key in SECTIONS if key in TEXTS))
    terms = [{key: each[key] for key in shown} for each in load(folder) if each["sheet"]]
    write_whole(folder / "terms.json", json.dumps({"terms": terms}, indent=1, ensure_ascii=False) + "\n")
    print(f"feed     terms.json: {len(terms)} terms")


def settings_of(path: Path | None) -> dict[str, Any]:
    """The defaults with the config file over them; a wrong key or type is an error, not a guess."""
    if path is None:
        return dict(DEFAULTS)
    try:
        given = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Problem(f"cannot read the config {path}: {error}") from error
    for key, value in given.items():
        if key not in DEFAULTS:
            raise Problem(f"{path}: no setting is called {key}")
        if type(value) is not type(DEFAULTS[key]):
            raise Problem(f"{path}: {key} needs a {type(DEFAULTS[key]).__name__}")
        if isinstance(value, int) and value < 1:
            raise Problem(f"{path}: {key} must be 1 or more")
        if isinstance(value, list) and not all(isinstance(each, str) for each in value):
            raise Problem(f"{path}: {key} needs a list of texts")
    if given.get("model_command") == []:
        raise Problem(f"{path}: model_command is empty")
    return {**DEFAULTS, **given}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--config", type=Path, help="a config file, see examples/config.example.toml")
    parser.add_argument("--folder", type=Path, help="where the lessons and sheets go")
    commands = parser.add_subparsers(dest="command", required=True)
    learning = commands.add_parser("learn", help="keep the checked lessons of each page")
    learning.add_argument("pages", nargs="+", metavar="PAGE")
    commands.add_parser("show", help="print the lessons that wait for a sheet")
    making = commands.add_parser("sheet", help="write a sheet, one term a page")
    making.add_argument("name", metavar="NAME")
    making.add_argument("--no-pdf", action="store_true", help="write the HTML only")
    sending = commands.add_parser("send", help="put a sheet on your reMarkable")
    sending.add_argument("name", metavar="NAME")
    commands.add_parser("feed", help="write terms.json for a phone widget")
    args = parser.parse_args(argv)
    try:
        settings = settings_of(args.config)
        folder = (args.folder or Path(settings["folder"])).expanduser()
        if args.command == "learn":
            return 0 if learn(args.pages, folder, settings) else 1
        if args.command == "show":
            waiting = [each for each in load(folder) if not each["sheet"]]
            print("\n\n".join(map(as_text, waiting)) or "no lesson waits for a sheet")
            return 0
        if args.command == "sheet":
            with alone(folder):
                make_sheet(args.name, folder, settings, pdf=not args.no_pdf)
        elif args.command == "send":
            send(args.name, folder, settings)
        else:
            feed(folder)
        return 0
    except (Problem, OSError) as problem:
        print(f"term_lessons: {problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
