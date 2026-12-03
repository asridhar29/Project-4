"""Delete files that Git tracks and record the deletion in a commit."""
import glob
import os
from pathlib import Path
import git
from tools.gitutil import PREFIX, check_path, commit_files


def rm(path):
    """Delete every tracked file matching a path or glob, then commit.

    Only files Git already tracks are deleted, so a mistake can be undone
    with Git. If nothing matches, nothing changes.

    >>> rm('../outside.txt')
    'Unsafe path'
    """
    if not check_path(path):
        return 'Unsafe path'
    matches = []
    for name in sorted(glob.glob(path, recursive=True)):
        if check_path(name) and os.path.isfile(name):
            matches.append(Path(name).as_posix())
    if not matches:
        return 'No files matched'
    try:
        repo = git.Repo('.')
    except git.GitError:
        return 'Error: the current folder is not a Git repository'
    try:
        listing = repo.git.ls_files('-z', '--', *matches)
        tracked = [name for name in listing.split('\0') if name]
        if not tracked:
            return 'No tracked files matched'
        for name in tracked:
            os.remove(name)
        # "git add --all" notices the missing files and stages their deletion.
        commit_files(repo, tracked, f'rm {path}')
    except (OSError, git.GitError) as error:
        return f'Error: {error}'
    finally:
        repo.close()
    return f'Committed: {PREFIX}rm {path}\nDeleted: ' + ', '.join(tracked)
