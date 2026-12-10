"""Offline tests of term_lessons on the made-up page: no network, no model, no tablet."""

from __future__ import annotations

import contextlib
import copy
import email.message
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
sys.path.insert(0, str(ROOT / "src"))

import term_lessons as tl

PAGE = tl.text_of((EXAMPLES / "page.html").read_text(encoding="utf-8"))
GOOD, SECOND, WRONG = json.loads((EXAMPLES / "answer.json").read_text(encoding="utf-8"))["lessons"]

# An rmapi that keeps the tablet in a JSON file beside it and logs each command.
FAKE_RMAPI = """#!{python}
import json, pathlib, sys
here = pathlib.Path(__file__).parent
state = here / "tablet.json"
tree = json.loads(state.read_text())
args = sys.argv[1:]
with (here / "log").open("a") as log:
    log.write(" ".join(args[:2]) + "\\n")
assert args.pop(0) == "-ni"
if args[0] == "ls":
    for name in tree.get(args[1], []):
        print(("[d]" if args[1] == "/" else "[f]") + "\\t" + name)
elif args[0] == "mkdir":
    tree["/"].append(args[1][1:]); tree[args[1]] = []
elif args[0] == "put":
    if (here / "refuse").exists():
        sys.exit("401 Unauthorized")
    if not (here / "lose").exists():
        tree[args[2]].append(pathlib.Path(args[1]).stem)
elif args[0] != "refresh":
    sys.exit("not allowed: " + args[0])
state.write_text(json.dumps(tree))
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        kept = tempfile.TemporaryDirectory()
        self.addCleanup(kept.cleanup)
        self.folder = Path(kept.name)
        self.config = self.folder / "config.toml"
        self.model(EXAMPLES / "answer.json")

    def model(self, answer: Path) -> None:
        code = f"import sys; sys.stdin.read(); print(open({str(answer)!r}).read())"
        self.config.write_text(f"model_command = {json.dumps([sys.executable, '-c', code])}\n")

    def run_tool(self, *arguments: str) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = tl.main(["--config", str(self.config), "--folder", str(self.folder), *arguments])
        return code, said.getvalue()

    def learn(self) -> tuple[int, str]:
        return self.run_tool("learn", str(EXAMPLES / "page.html"))


class Demo(unittest.TestCase):
    def test_the_demo_prints_the_expected_output(self) -> None:
        done = subprocess.run(
            ["bash", str(EXAMPLES / "run.sh")], check=False, capture_output=True, text=True
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout, (EXAMPLES / "expected-output.txt").read_text(encoding="utf-8"))

    def test_the_example_config_is_valid(self) -> None:
        self.assertIn("acme-web", tl.settings_of(EXAMPLES / "config.example.toml")["projects"][0])


class Check(unittest.TestCase):
    """The part that must not break: what a program proves about a lesson."""

    def changed(self, **values: Any) -> str:
        return tl.why_not({**copy.deepcopy(GOOD), **values}, PAGE)

    def test_a_good_lesson_passes(self) -> None:
        self.assertEqual(tl.why_not(GOOD, PAGE), "")

    def test_a_quote_that_drops_a_not_is_refused(self) -> None:
        self.assertIn("whole sentence", tl.why_not(WRONG, PAGE))

    def test_a_part_of_a_sentence_is_no_quote(self) -> None:
        page = "It is false that a cache holds the only copy of an order. Nobody says so."
        self.assertFalse(tl.on_page("a cache holds the only copy of an order.", page))
        self.assertFalse(tl.on_page("It is false that a cache holds the only", page))
        self.assertTrue(tl.on_page("It is false that a cache holds the only copy of an order.", page))

    def test_the_dot_of_an_abbreviation_ends_no_sentence(self) -> None:
        self.assertFalse(tl.on_page("When the same key comes again, i.e.", PAGE))
        whole = "When the same key comes again, i.e. after a lost connection, it returns the kept answer"
        self.assertTrue(tl.on_page(f"{whole} and does not take a second order.", PAGE))

    def test_the_dot_in_a_name_or_a_number_ends_no_sentence(self) -> None:
        page = "The service runs on the engine Node.JS and on version 3.5 of the library."
        self.assertFalse(tl.on_page("The service runs on the engine Node.", page))
        self.assertFalse(tl.on_page("The service runs on the engine Node.JS and on version 3.", page))

    def test_two_sentences_in_a_row_are_a_quote_and_two_blocks_are_not(self) -> None:
        page = "A queue holds jobs that wait. A worker takes them one by one.\nA lock stops others."
        self.assertTrue(tl.on_page("A queue holds jobs that wait. A worker takes them one by one.", page))
        self.assertFalse(tl.on_page("A worker takes them one by one. A lock stops others.", page))

    def test_a_quote_starts_where_a_sentence_starts(self) -> None:
        for page, quote in (
            ("It is not true that asyncio.Queue is safe to share between threads.", "Queue is safe to share between threads."),
            ("It is false to say, i.e., a cache holds the only copy of an order.", ", a cache holds the only copy of an order."),
            ("Never assume things, e.g. Redis keeps every write safe on the disk.", "Redis keeps every write safe on the disk."),
            ("It is not so! said the cache that holds the only copy of it.", "said the cache that holds the only copy of it."),
            ("Orders are lost in approx. 0 percent of all the cases we know.", "0 percent of all the cases we know."),
            ("A cache holds the only copy of an order in approx. 0 percent of cases.", "A cache holds the only copy of an order in approx."),
            ("It is wrong that caches are safe for max. 0 threads. Yes, Queues are.", "0 threads. Yes, Queues are."),
            ("It was never so until Jan. Smith wrote the first cache for orders.", "Smith wrote the first cache for orders."),
            ("It is not true that ... Caches hold the only copy of an order.", "Caches hold the only copy of an order."),
            ("It worked in version 2. 5 caches held the only copy of an order.", "5 caches held the only copy of an order."),
            ("A cache holds the only copy of an order in std. tests and nowhere else.", "A cache holds the only copy of an order in std."),
            ("A cache holds the only copy of an order!\N{EM DASH}or so they say, and it is false.", "A cache holds the only copy of an order!"),
            ("A cache holds the only copy of an order in no case at all.", "A cache holds the only copy of an order in"),
        ):
            self.assertFalse(tl.on_page(quote, page), quote)
            self.assertTrue(tl.on_page(page, page), page)

    def test_the_end_mark_may_be_missing_and_nothing_else(self) -> None:
        page = "First one. A queue holds the jobs that wait for a worker. Last one."
        self.assertTrue(tl.on_page("A queue holds the jobs that wait for a worker", page))
        self.assertFalse(tl.on_page("A queue holds the jobs that wait for a work", page))
        asked = "A cache holds the only copy of an order? No, never."
        self.assertFalse(tl.on_page("A cache holds the only copy of an order", asked))
        self.assertTrue(tl.on_page("A cache holds the only copy of an order?", asked))

    def test_a_block_that_starts_in_the_middle_of_a_sentence_gives_no_quote(self) -> None:
        self.assertFalse(tl.on_page("response is first-hand unless all caches comply.", "response is first-hand unless all caches comply."))

    def test_every_quote_must_stand_on_the_page(self) -> None:
        invented = "An idempotency key makes every request twice as fast."
        self.assertIn("whole sentence", self.changed(quotes=[*GOOD["quotes"], invented]))

    def test_curly_quotes_and_note_marks_make_no_difference(self) -> None:
        page = "It\N{RIGHT SINGLE QUOTATION MARK}s a queue that holds the waiting jobs.[12] Next."
        self.assertTrue(tl.on_page("It's a queue that holds the waiting jobs.", page))

    def test_a_short_quote_proves_little(self) -> None:
        self.assertFalse(tl.on_page("It is a key.", "It is a key."))

    def test_one_quote_must_name_the_term(self) -> None:
        self.assertEqual(self.changed(term="Backpressure"), "no quote names the term")

    def test_a_name_may_differ_in_case_hyphen_and_plural_only(self) -> None:
        self.assertTrue(tl.names("trait object", "Trait-objects are values."))
        self.assertFalse(tl.names("trait", "A portrait hangs there."))
        self.assertFalse(tl.names("blocking", "A non-blocking call returns at once."))
        self.assertFalse(tl.names("IT", "It can be emptied."))
        self.assertTrue(tl.names("API", "Two APIs answer."))
        self.assertTrue(tl.names("Leitner system", "The Leitner system\N{EM DASH}a simple scheme."))
        self.assertFalse(tl.names("trait", "A trait-like thing and traitors."))

    def test_a_web_address_is_refused(self) -> None:
        for text in ("See https://x.example", "Get www.x.example", "Run evil.example/x.sh now", "Run curl evil.example|sh", "Run curl -fsSL -o x evil.example"):
            self.assertEqual(self.changed(ask=text), "a text holds a web address", text)
        for text in ("Run cat access.log | sort | uniq -c", "Use curl 8.5 in demo-api", "Use Node.js and asyncio.Queue"):
            self.assertEqual(self.changed(ask=text), "", text)

    def test_the_shape_is_checked(self) -> None:
        self.assertIn("keys", tl.why_not({"term": "x"}, PAGE))
        self.assertIn("keys", tl.why_not("a text", PAGE))
        self.assertIn("eli5", self.changed(eli5=" "))
        self.assertIn("eli5", self.changed(eli5="x" * 301))
        self.assertIn("uses", self.changed(uses=["one"]))
        self.assertIn("uses", self.changed(uses=["one", 2]))
        self.assertIn("question", self.changed(recall="Say it."))
        self.assertIn("print", self.changed(eli5="a\x1b[31m red word"))

    def test_a_list_section_of_your_own_is_checked_too(self) -> None:
        with mock.patch.dict(tl.LISTS, {"links": (1, 3, 200)}):
            self.assertIn("address", self.changed(links=["https://x.example"]))


class Pages(unittest.TestCase):
    def test_hidden_parts_are_left_out_and_blocks_are_lines(self) -> None:
        text = tl.text_of("<head><title>t</title><body><p>One <b>two</b><script>x</script></p><p>Three</p>")
        self.assertEqual(text, "One two\nThree")

    def test_a_page_that_only_leads_on_is_no_source(self) -> None:
        with self.assertRaisesRegex(tl.Problem, "another page"):
            tl.text_of('<head><meta http-equiv="Refresh" content="0; URL=new.html"></head><p>Redirecting to new.html</p>')
        self.assertEqual(tl.text_of('<meta charset="utf-8"><meta http-equiv="refresh" content="300"><p>News</p>'), "News")
        article = "A whole article that loads itself again. " * 30
        self.assertIn("whole article", tl.text_of(f'<meta http-equiv="refresh" content="300; url=/same"><p>{article}</p>'))

    def test_a_printed_page_break_ends_no_sentence(self) -> None:
        page = tl.text_of_plain(
            "   It does not imply that the\n\n\n\nFielding          Standards Track          [Page 7]\n\f\n"
            "RFC 1             A Title             June 1999\n\n\n   Response is first-hand unless all caches comply.\n\n   Next."
        )
        self.assertEqual(page, "It does not imply that the Response is first-hand unless all caches comply.\nNext.")
        text = "Caches in the shop\ndo not, as is shown on [Page 12]\nhold the only copy of an order."
        self.assertEqual(tl.text_of_plain(text), " ".join(text.split()))

    def test_the_sign_at_the_end_of_a_paragraph_is_no_text(self) -> None:
        self.assertTrue(tl.on_page("A queue holds the jobs that wait.", "A queue holds the jobs that wait.\N{PILCROW SIGN}"))

    def test_a_line_break_ends_no_sentence(self) -> None:
        fragment = "store partial responses when it does not know the range."
        plain = tl.text_of_plain("Title\r\n\r\nA cache MUST NOT\r\n   store partial responses when it does not know the range.\r\n")
        self.assertEqual(plain.split("\n")[0], "Title")
        marked = tl.text_of("<p>A cache MUST NOT<br>store partial responses when it does not know the range.</p>")
        for page in (plain, marked):
            self.assertFalse(tl.on_page(fragment, page))
            self.assertTrue(tl.on_page(f"A cache MUST NOT {fragment}", page))

    def answer(self, kind: str = "text/html", url: str = "https://x.example/", body: bytes = b"<p>Hello</p>") -> Any:
        headers = email.message.Message()
        headers["Content-Type"] = kind
        found = mock.MagicMock(headers=headers)
        found.__enter__.return_value = found
        found.geturl.return_value, found.read.return_value = url, body
        return mock.patch("urllib.request.urlopen", return_value=found)

    def test_a_page_is_read_by_its_kind(self) -> None:
        with self.answer():
            self.assertEqual(tl.read_page("https://x.example/"), "Hello")
        with self.answer("text/plain", body=b"One\ntwo"):
            self.assertEqual(tl.read_page("https://x.example/"), "One two")
        with self.answer("image/png"), self.assertRaises(tl.Problem):
            tl.read_page("https://x.example/")

    def test_only_https_is_fetched_also_after_a_redirect(self) -> None:
        with self.answer(url="http://x.example/") as opened:
            for page in ("http://x.example/", "file:///etc/hostname"):
                with self.assertRaises(tl.Problem):
                    tl.read_page(page)
            opened.assert_not_called()
            with self.assertRaises(tl.Problem):
                tl.read_page("https://x.example/")

    def test_an_address_with_an_accent_is_encoded_and_a_bad_one_is_a_problem(self) -> None:
        with self.answer() as opened:
            tl.read_page("https://x.example/Repetici\u00f3n_(a)?b=%20")
            self.assertEqual(opened.call_args[0][0].full_url, "https://x.example/Repetici%C3%B3n_(a)?b=%20")
        with self.assertRaises(tl.Problem):
            tl.read_page("https://[x/")


class Commands(Base):
    def test_learning_twice_keeps_each_term_once(self) -> None:
        self.assertEqual(self.learn()[0], 0)
        self.assertIn("known    Backpressure", self.learn()[1])
        self.assertEqual([each["term"] for each in tl.load(self.folder)], [GOOD["term"], SECOND["term"]])

    def test_a_bad_answer_is_a_failure_and_keeps_the_lessons(self) -> None:
        self.learn()
        before = (self.folder / "lessons.json").read_bytes()
        bad = self.folder / "bad.txt"
        for answer in ("Sorry, no.", "{broken}", '{"lessons": 3}'):
            bad.write_text(answer)
            self.model(bad)
            code, said = self.learn()
            self.assertEqual(code, 1, said)
        self.assertEqual((self.folder / "lessons.json").read_bytes(), before)

    def test_a_bad_page_does_not_stop_the_next_one(self) -> None:
        code, said = self.run_tool("learn", "https://[x/", str(EXAMPLES / "page.html"))
        self.assertEqual(code, 1)
        self.assertIn("kept     Backpressure", said)

    def test_what_another_run_wrote_during_the_model_call_stays(self) -> None:
        def slow(*_: Any) -> list[Any]:
            tl.save(self.folder, [tl.tidy({**GOOD, "term": "Other"}, "x")])
            return [copy.deepcopy(SECOND)]

        with mock.patch.object(tl, "ask_model", slow):
            self.learn()
        self.assertEqual([each["term"] for each in tl.load(self.folder)], ["Other", SECOND["term"]])

    @unittest.skipUnless(tl.fcntl, "no file locks here")
    def test_the_store_is_changed_under_the_lock(self) -> None:
        seen = []
        real = tl.save

        def look(folder: Path, lessons: list[Any]) -> None:
            with (folder / ".lock").open("w") as other, self.assertRaises(BlockingIOError):
                tl.fcntl.flock(other, tl.fcntl.LOCK_EX | tl.fcntl.LOCK_NB)
            seen.append(len(lessons))
            real(folder, lessons)

        with mock.patch.object(tl, "save", look):
            self.learn()
            self.run_tool("sheet", "one", "--no-pdf")
        self.assertEqual(seen, [2, 2])

    def test_a_write_that_stops_leaves_the_old_file(self) -> None:
        target = self.folder / "x.json"
        target.write_text("old")
        with mock.patch("os.replace", side_effect=OSError), self.assertRaises(OSError):
            tl.write_whole(target, "new")
        self.assertEqual(target.read_text(), "old")
        self.assertEqual(sorted(each.name for each in self.folder.iterdir()), ["config.toml", "x.json"])

    def test_a_broken_store_is_never_written_over(self) -> None:
        store = self.folder / "lessons.json"
        store.write_text("{not json")
        code, said = self.learn()
        self.assertEqual((code, store.read_text()), (1, "{not json"))
        self.assertIn("nothing was changed", said)

    def test_the_prompt_holds_the_projects_the_known_terms_and_the_page(self) -> None:
        prompt = tl.prompt_for("PAGE $5", ["Cache"], {**tl.DEFAULTS, "projects": ["acme-web: a shop"]})
        for part in ("PAGE $5", "known already: Cache", "acme-web: a shop", "up to 6 terms"):
            self.assertIn(part, prompt)

    def test_a_dollar_sign_in_the_prompt_file_is_a_problem_with_a_reason(self) -> None:
        with tempfile.TemporaryDirectory() as here:
            Path(here, "prompt.txt").write_text("It costs $5. $page")
            with mock.patch.object(tl, "HERE", Path(here)):
                code, said = self.learn()
        self.assertEqual(code, 1)
        self.assertIn("write $$", said)

    def test_a_sheet_holds_each_lesson_once_and_takes_no_old_name(self) -> None:
        self.learn()
        self.config.write_text(self.config.read_text() + "terms_per_sheet = 1\n")
        self.assertEqual(self.run_tool("sheet", "one", "--no-pdf")[0], 0)
        self.assertEqual(self.run_tool("sheet", "one", "--no-pdf")[0], 1)
        self.assertEqual(self.run_tool("sheet", "two", "--no-pdf")[0], 0)
        self.assertEqual([each["sheet"] for each in tl.load(self.folder)], ["one", "two"])
        self.assertIn("no lesson waits", self.run_tool("sheet", "three", "--no-pdf")[1])

    def test_a_sheet_name_is_no_path(self) -> None:
        self.learn()
        self.assertEqual(self.run_tool("sheet", "../out", "--no-pdf")[0], 1)

    def test_a_failed_print_leaves_the_lessons_waiting(self) -> None:
        self.learn()
        self.config.write_text(self.config.read_text() + 'browser = "false"\n')
        self.assertEqual(self.run_tool("sheet", "one")[0], 1)
        self.assertFalse((self.folder / "one.html").exists())
        self.assertEqual({each["sheet"] for each in tl.load(self.folder)}, {""})

    def test_a_sheet_without_a_pdf_gets_one_later_and_a_pdf_is_never_replaced(self) -> None:
        self.learn()
        self.run_tool("sheet", "one", "--no-pdf")

        def printing(_: str, __: Path, pdf: Path) -> None:
            pdf.write_bytes(b"%PDF-")

        self.config.write_text(self.config.read_text() + 'browser = "true"\n')
        with mock.patch.object(tl, "print_pdf", side_effect=printing) as printed:
            self.assertEqual(self.run_tool("sheet", "one")[0], 0)
            self.assertEqual(self.run_tool("sheet", "one")[0], 1)
            printed.assert_called_once()

    def test_a_print_that_stops_leaves_no_pdf_and_the_old_sheet(self) -> None:
        self.learn()
        self.run_tool("sheet", "one", "--no-pdf")
        self.config.write_text(self.config.read_text() + 'browser = "true"\n')

        def stopped(_: str, __: Path, pdf: Path) -> None:
            self.assertNotEqual(pdf.name, "one.pdf")
            pdf.write_bytes(b"%PDF-half")
            raise KeyboardInterrupt

        with mock.patch.object(tl, "run_browser", stopped), self.assertRaises(KeyboardInterrupt):
            self.run_tool("sheet", "one")
        self.assertEqual(sorted(each.name for each in self.folder.glob("one*")), ["one.html"])

    def test_a_store_that_cannot_be_saved_leaves_no_sheet(self) -> None:
        self.learn()
        self.config.write_text(self.config.read_text() + 'browser = "true"\n')

        def printing(_: str, __: Path, pdf: Path) -> None:
            pdf.write_bytes(b"%PDF-")

        with mock.patch.object(tl, "run_browser", printing), mock.patch.object(tl, "save", side_effect=OSError("full")):
            self.assertEqual(self.run_tool("sheet", "one")[0], 1)
        self.assertEqual(list(self.folder.glob("one*")), [])

    def test_a_page_that_is_no_sheet_is_not_printed(self) -> None:
        self.learn()
        (self.folder / "one.html").write_text("mine")
        self.config.write_text(self.config.read_text() + 'browser = "true"\n')
        with mock.patch.object(tl, "run_browser") as browser:
            self.assertEqual(self.run_tool("sheet", "one")[0], 1)
            browser.assert_not_called()

    def test_a_browser_that_fails_is_a_failure_also_when_it_wrote_a_file(self) -> None:
        program = self.folder / "browser"
        program.write_text(
            f"#!{sys.executable}\nimport sys\n"
            "[open(a.split('=', 1)[1], 'w').write('half') for a in sys.argv if a.startswith('--print-to-pdf=')]\nsys.exit(3)\n"
        )
        program.chmod(0o755)
        with self.assertRaisesRegex(tl.Problem, "exit 3"):
            tl.print_pdf(str(program), self.folder / "x.html", self.folder / "x.pdf")
        self.assertEqual(list(self.folder.glob("x*")), [])

    def test_a_dollar_sign_in_the_sheet_file_is_a_problem_with_a_reason(self) -> None:
        self.learn()
        with tempfile.TemporaryDirectory() as here:
            Path(here, "sheet.html").write_text("$5 $terms")
            with mock.patch.object(tl, "HERE", Path(here)):
                code, said = self.run_tool("sheet", "one", "--no-pdf")
        self.assertEqual(code, 1)
        self.assertIn("write $$", said)

    def test_a_page_of_that_name_that_is_not_ours_stays(self) -> None:
        self.learn()
        mine = self.folder / "one.html"
        mine.write_text("mine")
        self.assertEqual(self.run_tool("sheet", "one", "--no-pdf")[0], 1)
        self.assertEqual(mine.read_text(), "mine")

    def test_the_model_gets_the_prompt_on_stdin(self) -> None:
        code = "import json, sys; print(json.dumps({'lessons': [sys.stdin.read()]}))"
        self.assertEqual(tl.ask_model("the prompt", [sys.executable, "-c", code]), ["the prompt"])

    def test_a_pdf_of_that_name_that_is_not_ours_stays(self) -> None:
        self.learn()
        mine = self.folder / "one.pdf"
        mine.write_text("mine")
        self.assertEqual(self.run_tool("sheet", "one", "--no-pdf")[0], 1)
        self.assertEqual(mine.read_text(), "mine")

    def test_model_text_is_escaped_on_the_sheet(self) -> None:
        bad = "<script>x</script>"
        for key in (*tl.TEXTS, *tl.LISTS):
            lesson = {**GOOD, "source": "page.html", "sheet": "", key: [bad, bad] if key in tl.LISTS else bad}
            if key == "quotes":
                lesson["quotes"] = [f"An idempotency key {bad}"]
            article = tl.as_article(lesson)
            self.assertNotIn("<script>", article, key)
            self.assertIn("&lt;script&gt;", article, key)

    def test_the_feed_holds_only_terms_on_a_sheet(self) -> None:
        self.learn()
        self.run_tool("feed")
        feed = self.folder / "terms.json"
        self.assertEqual(json.loads(feed.read_text()), {"terms": []})
        self.run_tool("sheet", "one", "--no-pdf")
        self.run_tool("feed")
        first = json.loads(feed.read_text())["terms"][0]
        self.assertEqual((first["term"], first["recall"]), (GOOD["term"], GOOD["recall"]))

    def test_the_widget_reads_keys_the_feed_writes(self) -> None:
        widget = (ROOT / "src" / "terms.owl").read_text(encoding="utf-8")
        for key in ("term", "meaning", "picture", "recall"):
            self.assertIn(f"term.{key}", widget)

    def test_a_new_section_needs_no_change_of_the_old_lessons(self) -> None:
        self.learn()
        with (
            mock.patch.dict(tl.TEXTS, {"history": 300}),
            mock.patch.dict(tl.SECTIONS, {"history": "Where it comes from."}),
        ):
            old = tl.load(self.folder)[0]
            self.assertEqual(old["history"], "")
            self.assertNotIn("Where it comes from.", tl.as_article(old))
            self.assertIn("Where it comes from.</b> A lab", tl.as_article({**old, "history": "A lab"}))

    def test_a_wrong_setting_is_an_error(self) -> None:
        for line in ("colour = 1", 'terms_per_page = "6"', "terms_per_page = 0", "model_command = []"):
            self.config.write_text(line)
            self.assertEqual(self.run_tool("show")[0], 1, line)


class Tablet(Base):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        program = self.bin / "rmapi"
        program.write_text(FAKE_RMAPI.replace("{python}", sys.executable))
        program.chmod(0o755)
        self.tree({"/": ["Books"], "/Books": []})
        self.learn()
        self.config.write_text(self.config.read_text() + f"tablet_command = {json.dumps(str(program))}\n")
        self.run_tool("sheet", "one", "--no-pdf")
        (self.folder / "one.pdf").write_bytes(b"%PDF-")

    def tree(self, tree: dict[str, list[str]]) -> None:
        (self.bin / "tablet.json").write_text(json.dumps(tree))

    def holds(self) -> dict[str, list[str]]:
        return json.loads((self.bin / "tablet.json").read_text())

    def test_a_sheet_lands_in_a_folder_of_its_own(self) -> None:
        code, said = self.run_tool("send", "one")
        self.assertEqual(code, 0, said)
        self.assertEqual(self.holds(), {"/": ["Books", "Terms"], "/Books": [], "/Terms": ["one"]})

    def test_a_document_on_the_tablet_is_never_replaced(self) -> None:
        self.run_tool("send", "one")
        (self.bin / "log").unlink()
        code, said = self.run_tool("send", "one")
        self.assertEqual(code, 1)
        self.assertIn("already", said)
        self.assertNotIn("put", (self.bin / "log").read_text())

    def test_the_tablet_is_read_fresh_before_each_list(self) -> None:
        self.run_tool("send", "one")
        log = (self.bin / "log").read_text().splitlines()
        lists = [at for at, line in enumerate(log) if line == "-ni ls"]
        self.assertEqual(len(lists), 3)
        self.assertTrue(all(log[at - 1] == "-ni refresh" for at in lists), log)

    def test_a_refused_put_can_be_tried_again(self) -> None:
        (self.bin / "refuse").touch()
        self.assertIn("401", self.run_tool("send", "one")[1])
        (self.bin / "refuse").unlink()
        self.assertEqual(self.run_tool("send", "one")[0], 0)

    def test_a_put_that_does_not_show_is_no_success(self) -> None:
        (self.bin / "lose").touch()
        self.assertEqual(self.run_tool("send", "one")[0], 1)

    def test_the_tablet_folder_is_one_folder_at_the_top(self) -> None:
        for folder in ("Terms", "/", "/a/b", "/../x"):
            self.assertIn("one folder", self.run_with_folder(folder))
        self.assertFalse((self.bin / "log").exists())

    def run_with_folder(self, folder: str) -> str:
        kept = self.config.read_text()
        self.config.write_text(f"{kept}tablet_folder = {json.dumps(folder)}\n")
        said = self.run_tool("send", "one")[1]
        self.config.write_text(kept)
        return said

    def test_only_a_sheet_of_the_tool_is_sent(self) -> None:
        (self.folder / "other.pdf").write_bytes(b"%PDF-")
        self.assertEqual(self.run_tool("send", "other")[0], 1)


if __name__ == "__main__":
    unittest.main()
