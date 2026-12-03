"""Run doctests on a file and return the report."""
import os
import subprocess
import sys
from tools.safe import is_path_safe


def run_doctests(path):
    """Run verbose doctests and return (exit_code, report).

    The exit code is 0 only when every test passed. Both normal output and
    error output are captured, even when tests fail.
    """
    command = [sys.executable, '-m', 'doctest', '--verbose', path]
    environment = dict(os.environ, PYTHONUTF8='1')
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, encoding='utf-8',
            errors='replace', env=environment, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return 1, 'Doctests timed out after 60 seconds'
    return result.returncode, result.stdout + result.stderr


def doctests(path):
    """Return the verbose doctest report for a file, including failures.

    >>> doctests('../outside.py')
    'Unsafe path'
    """
    if not is_path_safe(path):
        return 'Unsafe path'
    return run_doctests(path)[1]
