"""Small Git helpers shared by the editing tools."""
from pathlib import Path
from tools.safe import is_path_safe

PREFIX = '[docchat] '


def check_path(path):
    """Return True for a safe relative path that is not inside .git.

    It uses the shared is_path_safe check, then also blocks the .git folder
    so a tool can never edit Git's own files.

    >>> check_path('notes.txt')
    True
    >>> check_path('../notes.txt')
    False
    >>> check_path('/etc/passwd')
    False
    >>> check_path('.git/config')
    False
    >>> check_path(42)
    False
    """
    if not isinstance(path, str) or path == '':
        return False
    parts = [part.lower() for part in Path(path).parts]
    return is_path_safe(path) and '.git' not in parts


def commit_files(repo, paths, message):
    """Stage only these paths and make one commit.

    Returns True if a commit was made, or False if nothing changed.
    """
    repo.git.add('--all', '--', *paths)
    if not repo.git.status('--porcelain', '--', *paths).strip():
        return False
    # Listing the paths after "--" commits only those files, even if
    # something else happens to be staged.
    repo.git.commit('-m', PREFIX + message, '--', *paths)
    return True
