# Term lessons

Learn the words of any field: a public web page becomes short lessons, one term a page, on your
reMarkable or on paper, with a phone widget for the same terms.

## What it is

You can only ask an agent for what you can name. This tool reads a public page, asks a model for the
terms worth knowing, and writes a lesson for each: what it is, where you meet it, "like you are
five", a silly picture, a task to give your agent, and a question to test yourself. A model can write
a fluent lesson that is wrong, so each lesson must carry quotes, and a plain program looks each quote
up on the page, word for word. No quote, no lesson. The pattern is called grounding: the model
writes, and something that is not a model checks where it came from. The question at the end is
called retrieval practice: you remember what you pull out of your own head better than what you read
again.

## What it saved me

I wanted more than a word and its meaning: something that helps me understand each concept and make it
mine. And I never want to make cards by hand. Now I name a field, and a sheet for it is on my tablet: a page a term, with
room to write it in my own words. I have made sheets for robotic process automation and for Rust
with my own, larger version of this.

## Who it is for

Anyone who learns a new field and works with coding agents. You need a command-line model (Claude
Code, or another that reads a prompt on stdin). A reMarkable is nice and not needed: the sheet is a
PDF, and paper works. The phone widget needs Omalauncher, an Android launcher. Skip this if you want
a flashcard app with a schedule: this makes pages to read and write on.

## Requirements

| Tool | Version | Check |
|---|---|---|
| Python | 3.11 or newer | `python3 --version` |
| git | any recent version | `git --version` |
| A command-line model | Claude Code, signed in, or your own (see `model_command`) | `claude --version` |
| Chromium or Chrome | for the PDF; without it, print the HTML yourself | `chromium --version` |
| rmapi | 0.0.35 tested; only to send to a reMarkable | `rmapi version` |
| Omalauncher | only for the phone widget; Android 10 or newer, arm64 | open its settings on the phone |

## Quick start

### Hand it to your agent

Clone this repo, open your coding agent (Claude Code, Codex, Grok) inside the
clone, and paste this. Change FIELD to what you want to learn:

```text
Read PLAYBOOK.md in this repo and follow it step by step. I want to learn FIELD.
After each step, run its "Verify:" command and compare the result with
"Expected:". If they differ, stop and tell me what you saw. Ask me before any
step that changes something outside this repo. I type the reMarkable code
myself, in my own terminal. Ask me if I want the phone widget. When you finish,
run the "Done when" checks and show me their output.
```

### Do it by hand

1. See it work on made-up data: `bash examples/run.sh`.
2. `mkdir -p ~/.config && cp -n examples/config.example.toml ~/.config/term-lessons.toml`, then write
   your own projects in that file.
3. `alias terms="python3 $PWD/src/term_lessons.py --config ~/.config/term-lessons.toml"`
4. `terms learn https://en.wikipedia.org/wiki/Spaced_repetition`
5. `terms show`, and read each lesson. The check proves where it came from, not that it is right.
6. `terms sheet memory-1` writes `~/term-lessons/memory-1.pdf`.
7. For a reMarkable: install [rmapi](https://github.com/ddvk/rmapi), run `rmapi` once and type the
   code it asks for, then `terms send memory-1`.
8. For the phone: `terms feed`, then the widget `src/terms.owl` (step 8 of `PLAYBOOK.md`).

## Make your own version

This is a starting point, not a finished product. Improve the logic, take it apart, make three other
versions: the MIT license lets you, and you do not have to ask. Each part stands alone:

| Change | Where |
|---|---|
| How it teaches: the voice, the language, the level | `src/prompt.txt`, no code |
| The sections of a lesson | `SECTIONS` and `TEXTS` in `src/term_lessons.py`, a line in `src/prompt.txt`, and the demo in `examples/answer.json` (the comment above `SECTIONS` says how) |
| What the check refuses | `why_not` and `on_page` in `src/term_lessons.py` |
| How a page looks, its size, the room to write | `src/sheet.html` |
| The model | `model_command` in the config |
| The phone | `src/terms.owl` |

Ideas nobody has built here yet: a section that says what people confuse the term with; a second
sheet that has only the questions; a page you draw on in place of the silly picture; terms that come
back when you could not answer them; a sheet in Spanish from an English page (the quotes stay in the
language of the page); a widget that asks first and shows the answer on a tap.

To start one with your agent:

```text
Read README.md and src/ in this repo. I want my own version that IDEA. Make a
branch for it. Change the smallest number of parts, add a test that fails
without the change, and keep the quote check, or tell me plainly what it no
longer proves. Run ./check.sh and show me a sheet made with it.
```

`./check.sh` also reads the e-mail address of each commit, because a public repo shows it. Before you
commit, set the noreply address that GitHub gives you: `git config user.email ADDRESS`.

If your version is better, open a pull request, or publish it as a playbook of your own.

## Preview

The output of `bash examples/run.sh` on the synthetic data in `examples/`. The third lesson is wrong
on purpose: its quote leaves out a "not".

```text
$ term_lessons.py learn page.html
kept     Idempotency key
kept     Backpressure
refused  Cache: a quote is not a whole sentence of the page

$ term_lessons.py show
IDEMPOTENCY KEY
A unique value sent with a request so the server can recognise a repeat.
  What it is.        The client sends a unique key with its request. The server keeps the key with its first answer, and returns that answer when the same key comes again.
  Where you meet it. Send one with each order, so a retry after a lost connection does not order twice.
  Where you meet it. Keep it on the server beside the first answer.
  Like you are five. You give the baker a ticket for one cake. If you show the same ticket again, you do not get a second cake.
  Picture it.        A doorman with a perfect memory stamps your forehead. Come back ten times in ten hats, and he still hands you the same coat.
  The page says.     "An idempotency key is a unique value that a client sends with a request, so the server can recognise a repeat of it." (page.html)
  Ask.               Add an idempotency key to the order request of acme-web, with a test that sends the same request twice.
  Test yourself.     What does a server do when the same idempotency key comes a second time?

BACKPRESSURE
A signal from a busy receiver that tells the sender to slow down.
  What it is.        A receiver that cannot keep up tells the sender to slow down. Without that signal, the queue between them grows until the memory is full.
  Where you meet it. Limit how many jobs a queue takes before it refuses new ones.
  Where you meet it. Slow a file reader down to the speed of the program that writes.
  Like you are five. When your mouth is full, you hold up a hand, and the spoon waits.
  Picture it.        A tiny traffic officer sits in a garden hose and blows a whistle each time the bucket is nearly full.
  The page says.     "Backpressure is a signal from a busy receiver that tells the sender to slow down." (page.html)
  Ask.               Find a queue in demo-api that has no limit, and add backpressure to it.
  Test yourself.     What happens to a queue when there is no backpressure?

$ term_lessons.py sheet demo-1 --no-pdf
sheet    demo-1: 2 terms, each starts a page
file     demo-1.html

$ term_lessons.py feed
feed     terms.json: 2 terms
```

## Files

| Path | What it is |
|---|---|
| `PLAYBOOK.md` | the steps, for an agent or a person |
| `src/term_lessons.py` | the tool: learn, show, sheet, send, feed |
| `src/prompt.txt` | what the model is asked |
| `src/sheet.html` | the page, sized for an e-ink tablet |
| `src/terms.owl` | the Omalauncher widget: one term, large, on a page of the phone's home screen |
| `examples/` | synthetic input, an example config and the expected output |
| `tests/` | offline tests that pin the behaviour on the synthetic data |
| `check.sh` | the one gate: tests, placeholders, scrub |
| `scripts/scrub.sh` | the scrub check, copied from playbook-packaging |
| `CHANGELOG.md` | what changed, newest first |

## Credits

Made by Ormus (Ormus Solutions). The idea that you can only ask for what you can imagine, so learn
new words, is from a post by Lauren Tan (poteto). The widget runs in
[Omalauncher](https://github.com/SimonSchubert/omalauncher) by Simon Schubert, and the tablet is
reached with [rmapi](https://github.com/ddvk/rmapi). Packaged with
[playbook-packaging](https://github.com/Ormus-Solutions/playbook-packaging),
the playbook that sets how these playbook repos are packaged. MIT license.
