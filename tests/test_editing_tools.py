"""Tests for doctests, write_file, write_files and rm."""
from pathlib import Path
import pytest
from conftest import commit_count, last_files, last_message
from tools.doctests import doctests
from tools.rm import rm
from tools.write_file import write_file
from tools.write_files import write_files

PASSING = 'def double(x):\n    """\n    >>> double(2)\n    4\n    """\n    return x * 2\n'
FAILING = 'def double(x):\n    """\n    >>> double(2)\n    4\n    """\n    return x + 1\n'

UNSAFE_PATHS = ['../outside.txt', 'docs/../../outside.txt', '/etc/passwd', '.git/config']


# ----- doctests -----

def test_doctests_passing_report(repo):
    Path('good.py').write_text(PASSING, encoding='utf-8')
    report = doctests('good.py')
    assert 'Trying:' in report          # --verbose output was captured
    assert 'double(2)' in report
    assert 'Test passed' in report


def test_doctests_failing_report_includes_failure(repo):
    Path('bad.py').write_text(FAILING, encoding='utf-8')
    report = doctests('bad.py')
    assert 'Failed example' in report
    assert 'Expected:' in report and 'Got:' in report
    assert '1 failed' in report


# ----- write_file -----

def test_write_file_utf8_and_one_commit(repo):
    before = commit_count(repo)
    result = write_file('notes.txt', 'Café ☕\nline two\n', 'add notes')
    assert Path('notes.txt').read_bytes() == 'Café ☕\nline two\n'.encode('utf-8')
    assert commit_count(repo) == before + 1
    assert last_message(repo) == '[docchat] add notes'
    assert last_files(repo) == ['notes.txt']
    assert 'Committed' in result


def test_write_file_creates_folders(repo):
    write_file('pkg/sub/mod.txt', 'hello', 'nested')
    assert Path('pkg/sub/mod.txt').read_text(encoding='utf-8') == 'hello'
    assert last_files(repo) == ['pkg/sub/mod.txt']


def test_write_file_python_returns_doctest_report(repo):
    result = write_file('good.py', PASSING, 'add good')
    assert 'Doctest report for good.py (passed)' in result
    assert 'Test passed' in result
    result = write_file('bad.py', FAILING, 'add bad')
    assert 'Doctest report for bad.py (FAILED)' in result
    assert 'Failed example' in result


def test_write_file_text_has_no_doctest_report(repo):
    assert 'Doctest' not in write_file('a.txt', 'hi', 'text')


def test_write_file_commits_only_its_own_file(repo):
    Path('other.txt').write_text('staged by someone else', encoding='utf-8')
    repo.git.add('other.txt')
    write_file('mine.txt', 'mine', 'only mine')
    assert last_files(repo) == ['mine.txt']
    assert 'other.txt' in repo.git.diff('--cached', '--name-only')


def test_write_file_same_contents_makes_no_commit(repo):
    write_file('a.txt', 'same', 'first')
    before = commit_count(repo)
    result = write_file('a.txt', 'same', 'again')
    assert commit_count(repo) == before
    assert 'No changes to commit' in result


def test_write_file_requires_commit_message(repo):
    before = commit_count(repo)
    assert 'commit_message' in write_file('a.txt', 'x', '  ')
    assert not Path('a.txt').exists()
    assert commit_count(repo) == before


# ----- write_files -----

def test_write_files_two_files_one_commit(repo):
    before = commit_count(repo)
    result = write_files([
        {'path': 'a.py', 'contents': PASSING},
        {'path': 'b.py', 'contents': FAILING},
        {'path': 'c.txt', 'contents': 'plain'},
    ], 'add three')
    assert commit_count(repo) == before + 1
    assert last_message(repo) == '[docchat] add three'
    assert last_files(repo) == ['a.py', 'b.py', 'c.txt']
    assert 'Doctest report for a.py (passed)' in result
    assert 'Doctest report for b.py (FAILED)' in result
    assert 'c.txt (' not in result


def test_write_files_checks_every_path_before_writing(repo):
    before = commit_count(repo)
    result = write_files([
        {'path': 'good.txt', 'contents': 'x'},
        {'path': '../bad.txt', 'contents': 'y'},
    ], 'mixed')
    assert result == 'Unsafe path'
    assert not Path('good.txt').exists()
    assert commit_count(repo) == before


def test_write_files_rejects_bad_requests(repo):
    before = commit_count(repo)
    assert write_files([], 'empty').startswith('Error')
    assert write_files('a.txt', 'msg').startswith('Error')
    assert write_files([{'path': 'a.txt'}], 'no contents').startswith('Error')
    assert write_files([{'path': 'a.txt', 'contents': 'x'},
                        {'path': 'a.txt', 'contents': 'y'}], 'dup').startswith('Error')
    assert commit_count(repo) == before


def test_write_files_failure_leaves_nothing_behind(repo):
    Path('blocker').write_text('i am a file', encoding='utf-8')
    before = commit_count(repo)
    result = write_files([
        {'path': 'new.txt', 'contents': 'x'},
        {'path': 'blocker/child.txt', 'contents': 'y'},
    ], 'cannot work')
    assert result.startswith('Error')
    assert not Path('new.txt').exists()
    assert commit_count(repo) == before


# ----- unsafe paths for every tool -----

@pytest.mark.parametrize('path', UNSAFE_PATHS)
def test_unsafe_paths_rejected_by_every_tool(repo, path):
    before = commit_count(repo)
    if not path.startswith('.git'):   # doctests only reads, so .git is allowed
        assert doctests(path) == 'Unsafe path'
    assert write_file(path, 'x', 'bad') == 'Unsafe path'
    assert write_files([{'path': path, 'contents': 'x'}], 'bad') == 'Unsafe path'
    assert rm(path) == 'Unsafe path'
    assert commit_count(repo) == before
    assert repo.git.status('--porcelain') == ''


# ----- rm -----

def test_rm_deletes_glob_matches_in_one_commit(repo):
    write_files([
        {'path': 'one.tmp', 'contents': '1'},
        {'path': 'two.tmp', 'contents': '2'},
        {'path': 'keep.txt', 'contents': '3'},
    ], 'add files')
    before = commit_count(repo)
    result = rm('*.tmp')
    assert not Path('one.tmp').exists() and not Path('two.tmp').exists()
    assert Path('keep.txt').exists()
    assert commit_count(repo) == before + 1
    assert last_message(repo) == '[docchat] rm *.tmp'
    assert last_files(repo) == ['one.tmp', 'two.tmp']
    assert 'Committed' in result


def test_rm_with_no_match_changes_nothing(repo):
    before = commit_count(repo)
    head = repo.head.commit.hexsha
    assert rm('*.nothing') == 'No files matched'
    assert commit_count(repo) == before
    assert repo.head.commit.hexsha == head
    assert repo.git.status('--porcelain') == ''


def test_rm_leaves_untracked_files_alone(repo):
    Path('loose.txt').write_text('not tracked', encoding='utf-8')
    before = commit_count(repo)
    assert rm('loose.txt') == 'No tracked files matched'
    assert Path('loose.txt').exists()
    assert commit_count(repo) == before


# ----- a failure during the commit leaves nothing behind -----

def test_commit_failure_removes_new_files_and_folders(repo):
    write_file('.gitignore', '*.log\n', 'ignore logs')
    before = commit_count(repo)
    result = write_files([
        {'path': 'ok.txt', 'contents': 'fine'},
        {'path': 'newdir/deeper/x.log', 'contents': 'git refuses to add this'},
    ], 'will fail')
    assert result.startswith('Error')
    assert not Path('ok.txt').exists()
    assert not Path('newdir').exists()          # new folders are removed too
    assert commit_count(repo) == before
    assert repo.git.status('--porcelain') == ''


def test_commit_failure_restores_an_edited_file(repo):
    write_file('.gitignore', '*.log\n', 'ignore logs')
    write_file('keep.txt', 'original', 'add keep')
    before = commit_count(repo)
    result = write_files([
        {'path': 'keep.txt', 'contents': 'edited'},
        {'path': 'bad.log', 'contents': 'ignored'},
    ], 'will fail')
    assert result.startswith('Error')
    assert Path('keep.txt').read_text(encoding='utf-8') == 'original'
    assert not Path('bad.log').exists()
    assert commit_count(repo) == before
    assert repo.git.status('--porcelain') == ''
