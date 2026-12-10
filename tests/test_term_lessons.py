"""Offline tests of term_lessons on the made-up page: no network, no model, no tablet."""

from __future__ import annotations

import contextlib
import copy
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

    def test_a_web_address_is_refused(self) -> None:
        for text in ("See https://x.example", "Get www.x.example", "Run evil.example/x.sh now"):
            self.assertEqual(self.changed(ask=text), "a text holds a web address", text)

    def test_the_shape_is_checked(self) -> None:
        self.assertIn("keys", tl.why_not({"term": "x"}, PAGE))
        self.assertIn("keys", tl.why_not("a text", PAGE))
        self.assertIn("eli5", self.changed(eli5=" "))
        self.assertIn("eli5", self.changed(eli5="x" * 301))
        self.assertIn("uses", self.changed(uses=["one"]))
        self.assertIn("uses", self.changed(uses=["one", 2]))
        self.assertIn("question", self.changed(recall="Say it."))
        self.assertIn("print", self.changed(eli5="a\x1b[31m red word"))


class Pages(unittest.TestCase):
    def test_hidden_parts_are_left_out_and_blocks_are_lines(self) -> None:
        text = tl.text_of("<head><title>t</title><body><p>One <b>two</b><script>x</script></p><p>Three</p>")
        self.assertEqual(text, "One two\nThree")

    def test_only_https_is_fetched(self) -> None:
        for page in ("http://x.example/", "file:///etc/hostname"):
            with self.assertRaises(tl.Problem):
                tl.read_page(page)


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

    def test_model_text_is_escaped_on_the_sheet(self) -> None:
        article = tl.as_article({**GOOD, "eli5": "<script>x</script>", "source": "page.html", "sheet": ""})
        self.assertNotIn("<script>", article)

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

    def test_a_refused_put_can_be_tried_again(self) -> None:
        (self.bin / "refuse").touch()
        self.assertIn("401", self.run_tool("send", "one")[1])
        (self.bin / "refuse").unlink()
        self.assertEqual(self.run_tool("send", "one")[0], 0)

    def test_a_put_that_does_not_show_is_no_success(self) -> None:
        (self.bin / "lose").touch()
        self.assertEqual(self.run_tool("send", "one")[0], 1)

    def test_only_a_sheet_of_the_tool_is_sent(self) -> None:
        (self.folder / "other.pdf").write_bytes(b"%PDF-")
        self.assertEqual(self.run_tool("send", "other")[0], 1)


if __name__ == "__main__":
    unittest.main()
