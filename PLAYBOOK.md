# Term lessons: the playbook

This file is written for a coding agent (Claude Code, Codex, Grok) and is
readable by a person. Do the steps in order. Each step is one action, a
"Verify:" command and the result to expect. Stop at the first result that
does not match and report what you saw. Steps 7 and 8 are optional: ask the
person first.

## Goal

The person has a sheet of lessons about a field they chose, one term a page, as a PDF. If they want
it, the sheet is on their reMarkable and the same terms are on their phone.

## Before you start

| Need | Check | Expected | If it fails |
|---|---|---|---|
| Python 3.11 or newer | `python3 -c 'import sys; print(sys.version_info >= (3, 11))'` | `True` | install a newer Python from python.org or your package manager |
| git | `git --version` | a version line | install git |
| A command-line model | `echo 'Say ok' \| claude -p` | `ok`, in some form | sign in to Claude Code, or set `model_command` to another program that reads a prompt on stdin |
| A browser that prints | `chromium --version` | a version line | set `browser` to `google-chrome` or a full path; without one, the person prints the HTML file |

## Steps

### 1. Run the demo on the synthetic data

This shows what the tool does before anything on your machine changes.

```bash
bash examples/run.sh
```

Verify: `bash examples/run.sh | diff - examples/expected-output.txt && echo same`
Expected: `same`

### 2. Write the config

This writes one file outside the repo, so ask first. Ask the person for one line on each project
they work on, and put those lines in `projects`. The text goes to the model: nothing private, nothing
of a client.

```bash
mkdir -p ~/.config
cp -n examples/config.example.toml ~/.config/term-lessons.toml
```

Verify: `python3 src/term_lessons.py --config ~/.config/term-lessons.toml show`
Expected: `no lesson waits for a sheet`

### 3. Pick the pages

Find two to four public https pages that explain the field: an encyclopedia article, a chapter of an
official guide. Pages that define their terms in whole sentences work best. Show the person the list.
Never use a page behind a sign-in or a client's document: the text of the page goes to the model.

Verify: `curl -sIL -o /dev/null -w '%{http_code}\n' PAGE` for each page
Expected: `200`

### 4. Learn

```bash
python3 src/term_lessons.py --config ~/.config/term-lessons.toml learn PAGE PAGE
```

Each line says `kept`, `known` or `refused` with the reason. A few refused lessons are normal: that
is the check at work. Do not edit a refused lesson into the store by hand.

Verify: `python3 -c "import json, pathlib; print(len(json.loads((pathlib.Path.home() / 'term-lessons/lessons.json').read_text())['lessons']) > 0)"`
Expected: `True`

### 5. Read the lessons

The check proves that the quotes stand on the page. It does not prove that the lesson understood
them. Read each lesson against its page and tell the person about any that is wrong. To drop one,
take it out of `~/term-lessons/lessons.json` with the person's yes.

Verify: `python3 src/term_lessons.py --config ~/.config/term-lessons.toml show`
Expected: the lessons that go on the next sheet, each one read.

### 6. Make the sheet

```bash
python3 src/term_lessons.py --config ~/.config/term-lessons.toml sheet NAME
```

NAME is lowercase words and numbers joined by dashes: `rust-1`.

Verify: `head -c 5 ~/term-lessons/NAME.pdf`
Expected: `%PDF-`

### 7. Set up the reMarkable and send the sheet (optional)

The tablet must be paired with a reMarkable account and its cloud sync must be on.

1. Install rmapi, a program by other people that talks to the reMarkable cloud: a package of your
   system, or a file from the releases page of `github.com/ddvk/rmapi`.
2. The person does this part alone, in their own terminal and not in the agent's chat: run `rmapi`,
   open `https://my.remarkable.com/device/browser/connect`, sign in, and type the code of eight characters
   at the prompt. Type `exit` to leave. rmapi now holds a token for the whole account in its config
   file. Treat that file as a password: never print it, copy it or commit it.
3. Send the sheet. It goes into the folder `/Terms` (`tablet_folder` in the config) as a new document.

```bash
python3 src/term_lessons.py --config ~/.config/term-lessons.toml send NAME
```

If it says `401 Unauthorized`, run the same line once more: a second try worked for the author. It
looks in `/Terms` first and sends nothing when the sheet is there. If the person moved the sheet to
another folder, it does not see it, and sends a second copy. If it says `missing token`, do part 2.

Verify: `rmapi -ni ls /Terms`
Expected: a line that ends with NAME. Then the person syncs the tablet and opens it.

### 8. Put the terms on the phone (optional)

Omalauncher is an Android launcher whose widgets are small text files. `src/terms.owl` is a face: a
whole page left of the home screen with one term, large. A tap shows its meaning, its picture and its
question; `next` gives the next term.

1. Write the file that the widget reads. It holds only terms that are on a sheet, because those were
   read in step 5.

   ```bash
   python3 src/term_lessons.py --config ~/.config/term-lessons.toml feed
   ```

2. Install Omalauncher from Google Play, and its Linux when it offers it. The person does this.
3. Get `~/term-lessons/terms.json` and `src/terms.owl` to the phone. Any way works. One that needs no
   server: send both files to the phone, open the share sheet and pick **Linux**. They land in the
   `~/Downloads` of the phone's Linux.
4. In a terminal on the phone, put them in place:

   ```bash
   mkdir -p ~/term-lessons
   mv ~/Downloads/terms.json ~/term-lessons/
   mv ~/Downloads/terms.owl ~/.config/omalauncher/widgets/
   ```

For terms that update by themselves, serve `terms.json` over https on a computer that the phone can
reach, and use the `http` line in `terms.owl` in place of the `file` line. Keep it on a private
network: the `ask` texts name the person's projects.

Verify: `owl-check ~/.config/omalauncher/widgets/terms.owl` in the phone's terminal
Expected: no error. Then swipe right from the first page: a term shows.

## Adapt it

| Setting | Where | Example |
|---|---|---|
| Your projects | config, key `projects` | `projects = ["acme-web: a small web shop"]` |
| The model | config, key `model_command` | any program that reads stdin and prints the answer |
| Terms from a page, pages of a sheet | config, keys `terms_per_page`, `terms_per_sheet` | `terms_per_page = 4` |
| The tablet folder | config, key `tablet_folder` | `tablet_folder = "/Learning"` |
| The way it teaches | `src/prompt.txt` | "Write for a nurse who learns statistics." |
| A new section | the comment above `SECTIONS` in `src/term_lessons.py` names the four places | `"confused": "Do not confuse it with."` |
| The page size | `@page` in `src/sheet.html` | `size: A5;` |
| The phone | `src/terms.owl` | show `term.eli5` in place of `term.picture` |

To build a version of your own, read "Make your own version" in `README.md`. Change the logic as you
like. One part earns its place: `on_page`. Without it, nothing stands between a fluent mistake and
the person's memory. If a version drops it, say so on the sheet.

## Done when

- `./check.sh` prints `check: ok`.
- `~/term-lessons/NAME.pdf` opens, each term on a new page, and the person has read the lessons.
- If they wanted the tablet: NAME is in `/Terms` on it.
- If they wanted the phone: the face shows a term.

## Undo

Delete `~/term-lessons`, `~/.config/term-lessons.toml` and this clone. On the tablet, delete the
folder `/Terms` by hand. To end the access of rmapi, remove its device in the reMarkable account, and
delete its config file. On the phone, delete `~/.config/omalauncher/widgets/terms.owl` and
`~/term-lessons`.

## Safety

- Reads: the pages you name, its config, and its own folder.
- Writes: `lessons.json`, the sheets and `terms.json` in its own folder. `send` adds a new document
  to one folder of the tablet.
- Sends: the text of each page, the terms you have and your `projects` lines go to the model you
  configured. Public pages only.
- Never: it never replaces, moves or deletes anything on the tablet, never writes over a sheet, and
  never asks for a password. The model gets no tools with the default `model_command`, so text on a
  page that tries to steer it can change only a lesson, which you read before you print it.
