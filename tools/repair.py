"""Ask the agent to fix failing doctests without letting it change the tests."""
import ast
import doctest
from collections import Counter
from pathlib import Path
from tools.doctests import run_doctests
from tools.safe import is_path_safe


def read_examples(path):
    """Return a Counter of (example, expected answer) pairs from a file's docstrings.

    The file is only parsed with ast, never run, so untrusted code is safe
    to inspect. Raises SyntaxError if the file is not valid Python.
    """
    source = Path(path).read_text(encoding='utf-8')
    tree = ast.parse(source)
    parser = doctest.DocTestParser()
    found = Counter()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            docstring = ast.get_docstring(node, clean=False)
            if docstring:
                for example in parser.get_examples(docstring):
                    found[(example.source, example.want)] += 1
    return found


def examples_unchanged(path, original):
    """Return False if any original example or answer is missing or different.

    Extra new tests are allowed. A file that does not parse right now cannot
    pass its doctests, so it is not treated as a changed test.
    """
    try:
        now = read_examples(path)
    except SyntaxError:
        return True
    except (OSError, UnicodeError):
        return False  # The file was deleted or is unreadable.
    return not (original - now)  # Counter subtraction keeps only what is missing.


def make_prompt(path, report):
    """Build the message that asks the agent to fix the code."""
    return (
        f'The doctests in {path} are failing. Fix the code so they pass, '
        'using your editing tools. Do not change, move, or remove any '
        'doctest example or its expected output.\n\n'
        f'Doctest report for {path}:\n{report}'
    )


def repair(chat, path, max_rounds=5):
    """Try up to max_rounds times to make a file's doctests pass.

    Returns True once the doctests pass. Returns False if they still fail
    after max_rounds attempts, or if the agent changes or removes a test (the
    file is then put back the way it was before that attempt, but the Git
    history is left alone so the attempt can still be inspected).

    >>> repair(None, '../outside.py')
    False
    """
    if not is_path_safe(path):
        return False
    code, report = run_doctests(path)
    if code == 0:
        return True
    if max_rounds <= 0:
        return False
    try:
        original = read_examples(path)
    except (SyntaxError, OSError, UnicodeError):
        return False  # Cannot tell which tests to protect.
    for _ in range(max_rounds):
        before_attempt = Path(path).read_bytes()
        chat.send_message(make_prompt(path, report))
        if not examples_unchanged(path, original):
            Path(path).write_bytes(before_attempt)
            return False
        code, report = run_doctests(path)
        if code == 0:
            return True
    return False
