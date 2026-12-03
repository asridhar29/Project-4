# Docchat: a coding agent (Project 4)

Docchat is a terminal assistant that can read files, run doctests, and **edit
code and record every edit as a Git commit**. It started as the Project 3
solution (chat loop, conversation history, and the `calculate`, `ls`, `cat`,
`grep` tools) and now adds four editing tools, a repair loop, and patching.

## Install

You need Python 3.11+ and Git. In a terminal, from this folder:

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (on Mac/Linux: source .venv/bin/activate)
python -m pip install -r requirements.txt
python -m pip install -e .
```

`pip install -e .` installs the `chat` command so it uses your latest code.

## Run

```bash
python demo.py     # scripted demo, no API key needed
chat               # interactive session
chat "What files are here?"   # one question
```

`chat` must be started from the **root folder of a Git repository** (the folder
that contains `.git`, which may be a folder or a file). Otherwise it prints an
error and stops before contacting the model.

To ask the model questions, copy `.env.example` to `.env` and put your Groq key
in it. `.env` is ignored by Git. In the chat you can also run tools by hand
without a key, for example `/ls .` or `/calculate "6 * 7"`, and
`/repair totals.py` to start the repair loop (this one does use the model).

If the repository root has an `AGENTS.md`, it is read with the `cat` tool and
added to the conversation as project instructions.

## The tools

All tools live in `tools/` (one function per file) and are listed in
`tool_specs` / `functions` in `chat.py`. Every tool that takes a path first
runs the shared `is_path_safe` check: absolute paths and `..` are rejected
(`Unsafe path`). The write tools also refuse anything inside `.git`.

| Tool | What it does |
| --- | --- |
| `doctests(path)` | Runs `python -m doctest --verbose path` and returns the full report, including failures. |
| `write_file(path, contents, commit_message)` | Writes a UTF-8 file, makes one commit, and returns the doctest report if it is a `.py` file. |
| `write_files(files, commit_message)` | Same, for a list of `{path, contents}` entries, in **one** commit. |
| `rm(path)` | Deletes tracked files matching a path or glob and commits. No match means nothing changes. |

Commit messages are `[docchat] <commit_message>` (and `[docchat] rm <path>` for
`rm`). Each call stages **only** the files it changed. All entries in a batch
are checked before any file is touched, so a bad entry changes nothing.

### Patching

`write_file` takes an optional `diff` (then `contents` may be left out), and a
`write_files` entry may have `diff` instead of `contents`. A diff is a unified
diff for an existing UTF-8 file and may have several hunks. It is checked with
`git apply` first: it must apply cleanly, name only the requested file, and not
create, delete, rename, or binary-patch anything. A batch can mix whole-file
writes and patches; if any entry fails, no file or commit changes.

### Repair loop

`repair(chat, path, max_rounds=5)` in `tools/repair.py`:

1. Runs the doctests. If they pass, returns `True` without calling the model.
2. Saves the original doctest examples and answers (read with `ast`, which
   never runs the file).
3. Sends the filename and failure report to the agent, which edits with its tools.
4. If the agent changed or removed an original test, the file is restored to
   how it was before that attempt (Git history is kept) and `False` is returned.
5. Otherwise it re-runs the doctests; passing means `True`. After `max_rounds`
   failed attempts it returns `False`. With `max_rounds=0` it only runs the tests.

## Run the tests

```bash
python -m pytest tests                          # the new tests (takes a few minutes)
python -m pytest --doctest-modules chat.py tools   # doctests inside the code
```

The tests use throwaway Git repositories and fake model replies, so they need
no API key. On Windows, the starter's own `tools/grep.py` doctest fails because
it creates a symbolic link, which Windows only allows with extra privileges.
That failure is unrelated to the editing tools.

## A real example of an agent edit

This was produced by running `repair` in a separate throwaway repository with a
**scripted** model reply (no live API call): the reply asks for `write_file`,
and the real `Chat`, `write_file`, doctests, and Git do the rest.

`totals.py` started with a bug and this doctest failure:

```
Failed example:
    total([1, 2, 3])
Expected:
    6
Got:
    3
```

The agent's `write_file` call was executed, and the result sent back to the
model (with the matching `tool_call_id`) ended with:

```
Committed: [docchat] Fix total() to sum the numbers
Doctest report for totals.py (passed):
...
2 passed.
Test passed.
```

`git show` of the commit it recorded (`f2ecdc6`):

```
[docchat] Fix total() to sum the numbers
-    return len(numbers)
+    return sum(numbers)
```
