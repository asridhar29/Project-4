"""Check and apply unified diffs with Git's own patch support."""
import re
import subprocess
from pathlib import Path


def run_git_apply(diff, *options):
    """Run "git apply" with the diff on standard input.

    The diff is sent as bytes so Windows never changes its line endings.
    """
    command = ['git', '-c', 'core.quotepath=off', 'apply', *options, '-']
    return subprocess.run(command, input=diff.encode('utf-8'), capture_output=True)


def explain(result):
    """Turn git's error output into one readable line."""
    text = result.stderr.decode('utf-8', errors='replace').strip()
    return ' '.join(text.split()) or 'git could not read the diff'


def check_diff(path, diff):
    """Return None if the diff patches this existing file, else a message.

    Nothing is changed. The diff must name only this file, and may not
    create, delete, or rename files, change modes, or be binary.

    >>> check_diff('nothing.txt', 'not a diff')
    'Error: nothing.txt does not exist, so it cannot be patched'
    """
    target = Path(path)
    if not target.is_file():
        return f'Error: {path} does not exist, so it cannot be patched'
    try:
        target.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return f'Error: {path} is not a readable UTF-8 text file'
    if not diff.endswith('\n'):
        diff += '\n'
    # First ask git which files the diff touches and what it does to them.
    listing = run_git_apply(diff, '--numstat', '--summary')
    if listing.returncode != 0:
        return f'Error: invalid diff for {path}: {explain(listing)}'
    lines = listing.stdout.decode('utf-8', errors='replace').splitlines()
    summary = [line for line in lines if line.startswith(' ')]
    counts = [line for line in lines if re.match(r'^(\d+|-)\t(\d+|-)\t', line)]
    if summary:
        return f'Error: diff for {path} may only edit lines ({summary[0].strip()})'
    if len(counts) != 1:
        return f'Error: the diff for {path} must change exactly one file'
    added, removed, name = counts[0].split('\t', 2)
    if added == '-':
        return f'Error: binary patches are not supported ({name})'
    if name != Path(path).as_posix():
        return f'Error: diff is for {name}, but the file requested is {path}'
    # Finally check that every hunk fits the current file.
    attempt = run_git_apply(diff, '--check')
    if attempt.returncode != 0:
        return f'Error: the diff does not apply to {path}: {explain(attempt)}'
    return None


def apply_diff(diff):
    """Apply a diff that check_diff already approved. Raises ValueError on failure."""
    if not diff.endswith('\n'):
        diff += '\n'
    result = run_git_apply(diff)
    if result.returncode != 0:
        raise ValueError(f'could not apply the diff: {explain(result)}')
