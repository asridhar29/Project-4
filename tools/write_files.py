"""Write several UTF-8 files and record them in one Git commit."""
import os
from pathlib import Path
import git
from tools.doctests import run_doctests
from tools.gitutil import PREFIX, check_path, commit_files


def check_request(files, commit_message):
    """Check the whole request before any file changes.

    Returns None when everything is fine, or a message describing the problem.

    >>> check_request([{'path': 'a.txt', 'contents': 'hi'}], 'add a')
    >>> check_request([{'path': '../a.txt', 'contents': 'hi'}], 'add a')
    'Unsafe path'
    >>> check_request([], 'add a')
    'Error: files must be a non-empty list'
    >>> check_request([{'path': 'a.txt'}], 'add a')
    "Error: a.txt needs 'contents'"
    """
    if not isinstance(commit_message, str) or not commit_message.strip():
        return 'Error: commit_message is required'
    if not isinstance(files, list) or len(files) == 0:
        return 'Error: files must be a non-empty list'
    seen = set()
    for entry in files:
        if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
            return "Error: each file needs a 'path'"
        path = entry['path']
        if not check_path(path):
            return 'Unsafe path'
        key = os.path.normcase(os.path.abspath(path))
        if key in seen:
            return f'Error: {path} appears twice'
        seen.add(key)
        problem = check_entry(entry)
        if problem:
            return problem
    return None


def check_entry(entry):
    """Check one file entry. Return None or a message."""
    path = entry['path']
    if not isinstance(entry.get('contents'), str):
        return f"Error: {path} needs 'contents'"
    if Path(path).is_dir():
        return f'Error: {path} is a folder'
    for parent in Path(path).parents:
        if parent.exists() and not parent.is_dir():
            return f'Error: {parent} is a file, not a folder'
    return None


def make_report(path):
    """Return a doctest report for one Python file."""
    code, output = run_doctests(path)
    status = 'passed' if code == 0 else 'FAILED'
    return f'Doctest report for {path} ({status}):\n{output}'


def undo(repo, backups):
    """Put every file back the way it was and unstage it."""
    for path, original in backups.items():
        if original is None:
            Path(path).unlink(missing_ok=True)
        else:
            Path(path).write_bytes(original)
    try:
        repo.git.reset('-q', '--', *backups)
    except git.GitError:
        pass  # An empty repository has nothing to unstage.


def write_files(files, commit_message):
    """Write all files, make one commit, and return doctest reports.

    Every entry is a dictionary with a 'path' and its 'contents'. The files
    are checked first, so a bad entry changes nothing. The commit message
    is "[docchat] <commit_message>".

    >>> write_files([{'path': '/etc/x', 'contents': 'no'}], 'bad')
    'Unsafe path'
    """
    problem = check_request(files, commit_message)
    if problem:
        return problem
    paths = [entry['path'] for entry in files]
    try:
        repo = git.Repo('.')
    except git.GitError:
        return 'Error: the current folder is not a Git repository'
    backups = {}
    for path in paths:
        backups[path] = Path(path).read_bytes() if Path(path).is_file() else None
    try:
        for entry in files:
            target = Path(entry['path'])
            target.parent.mkdir(parents=True, exist_ok=True)
            # newline='' keeps the text exactly as given (no Windows \r\n).
            target.write_text(entry['contents'], encoding='utf-8', newline='')
        made_commit = commit_files(repo, paths, commit_message)
    except (OSError, git.GitError) as error:
        undo(repo, backups)
        return f'Error: {error}. No changes were kept.'
    finally:
        repo.close()
    if made_commit:
        lines = [f'Committed: {PREFIX}{commit_message}']
    else:
        lines = ['No changes to commit']
    for path in paths:
        if path.lower().endswith('.py'):
            lines.append(make_report(path))
    return '\n'.join(lines)
