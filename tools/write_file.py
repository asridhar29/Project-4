"""Write one UTF-8 file, or patch it with a diff, and record it in a Git commit."""
from tools.write_files import write_files


def write_file(path, contents=None, commit_message=None, diff=None):
    """Write one file (or apply a unified diff), commit it, and report doctests.

    Give either contents (the whole new file) or diff (a unified diff that
    edits an existing file). This is write_files with a list of one file.

    >>> write_file('../outside.txt', 'no', 'bad path')
    'Unsafe path'
    """
    entry = {'path': path}
    if contents is not None:
        entry['contents'] = contents
    if diff is not None:
        entry['diff'] = diff
    return write_files([entry], commit_message)
