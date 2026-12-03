"""Write one UTF-8 file and record it in a Git commit."""
from tools.write_files import write_files


def write_file(path, contents, commit_message):
    """Write one file, commit it, and return the doctest report if it is Python.

    This is write_files with a list of one file.

    >>> write_file('../outside.txt', 'no', 'bad path')
    'Unsafe path'
    """
    return write_files([{'path': path, 'contents': contents}], commit_message)
