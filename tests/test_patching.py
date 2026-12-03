"""Tests for unified-diff patching in write_file and write_files."""
import difflib
from pathlib import Path
from conftest import commit_count, last_files, last_message
from tools.write_file import write_file
from tools.write_files import write_files

LINES = [f'line {number}\n' for number in range(1, 21)]
LINES[0] = 'Café ☕ line 1\n'          # non-ASCII text must survive
ORIGINAL = ''.join(LINES)


def make_diff(path, old, new, name=None, context=1):
    """Build a unified diff the way a model would, for the given file name."""
    name = name or path
    pieces = difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True),
        f'a/{name}', f'b/{name}', n=context)
    return ''.join(pieces)


def edited(changes):
    """Return ORIGINAL with some lines replaced; changes maps index -> text."""
    new_lines = list(LINES)
    for index, text in changes.items():
        new_lines[index] = text
    return ''.join(new_lines)


def setup_file(repo, name='data.txt', contents=ORIGINAL):
    write_file(name, contents, f'add {name}')
    return commit_count(repo)


def nothing_changed(repo, count, name='data.txt', contents=ORIGINAL):
    assert Path(name).read_text(encoding='utf-8') == contents
    assert commit_count(repo) == count
    assert repo.git.status('--porcelain') == ''


# ----- successful patches -----

def test_patch_one_hunk_preserves_other_lines(repo):
    count = setup_file(repo)
    new = edited({4: 'line five changed\n'})
    result = write_file('data.txt', commit_message='change five',
                        diff=make_diff('data.txt', ORIGINAL, new))
    assert Path('data.txt').read_bytes() == new.encode('utf-8')
    assert commit_count(repo) == count + 1
    assert last_message(repo) == '[docchat] change five'
    assert last_files(repo) == ['data.txt']
    assert 'Committed' in result


def test_patch_with_multiple_hunks(repo):
    count = setup_file(repo)
    new = edited({1: 'second line\n', 9: 'tenth line\n', 18: 'nineteenth\n'})
    diff = make_diff('data.txt', ORIGINAL, new)
    assert diff.count('\n@@ ') + diff.startswith('@@ ') >= 3   # really 3 hunks
    write_file('data.txt', commit_message='three edits', diff=diff)
    assert Path('data.txt').read_text(encoding='utf-8') == new
    assert commit_count(repo) == count + 1


def test_patch_keeps_unchanged_surrounding_lines(repo):
    setup_file(repo)
    new = edited({10: 'ELEVEN\n'})
    write_file('data.txt', commit_message='one line',
               diff=make_diff('data.txt', ORIGINAL, new, context=3))
    lines = Path('data.txt').read_text(encoding='utf-8').splitlines(keepends=True)
    assert lines[:10] == LINES[:10]
    assert lines[10] == 'ELEVEN\n'
    assert lines[11:] == LINES[11:]


def test_diff_without_final_newline_still_works(repo):
    setup_file(repo)
    new = edited({2: 'three\n'})
    diff = make_diff('data.txt', ORIGINAL, new).rstrip('\n')
    write_file('data.txt', commit_message='no newline', diff=diff)
    assert Path('data.txt').read_text(encoding='utf-8') == new


def test_patching_python_returns_doctest_report(repo):
    broken = 'def one():\n    """\n    >>> one()\n    1\n    """\n    return 2\n'
    fixed = broken.replace('return 2', 'return 1')
    setup_file(repo, 'one.py', broken)
    result = write_file('one.py', commit_message='fix one',
                        diff=make_diff('one.py', broken, fixed))
    assert 'Doctest report for one.py (passed)' in result


# ----- failed patches change nothing -----

def test_diff_that_does_not_match_the_file(repo):
    count = setup_file(repo)
    wrong_base = ORIGINAL.replace('line 5', 'something else')
    diff = make_diff('data.txt', wrong_base, wrong_base.replace('line 6', 'x'))
    result = write_file('data.txt', commit_message='bad', diff=diff)
    assert result.startswith('Error') and 'does not apply' in result
    nothing_changed(repo, count)


def test_text_that_is_not_a_diff(repo):
    count = setup_file(repo)
    result = write_file('data.txt', commit_message='bad', diff='please change line 5')
    assert result.startswith('Error')
    nothing_changed(repo, count)


def test_mismatched_filename(repo):
    count = setup_file(repo)
    setup_file(repo, 'other.txt')
    count = commit_count(repo)
    new = edited({3: 'changed\n'})
    diff = make_diff('data.txt', ORIGINAL, new, name='other.txt')
    result = write_file('data.txt', commit_message='wrong name', diff=diff)
    assert result.startswith('Error') and 'other.txt' in result
    nothing_changed(repo, count)
    assert Path('other.txt').read_text(encoding='utf-8') == ORIGINAL


def test_diff_for_two_files_is_rejected(repo):
    setup_file(repo, 'a.txt')
    setup_file(repo, 'b.txt')
    count = commit_count(repo)
    new = edited({3: 'changed\n'})
    diff = make_diff('a.txt', ORIGINAL, new) + make_diff('b.txt', ORIGINAL, new)
    result = write_file('a.txt', commit_message='two files', diff=diff)
    assert result.startswith('Error')
    nothing_changed(repo, count, 'a.txt')
    nothing_changed(repo, count, 'b.txt')


def test_unsafe_path_with_diff(repo):
    count = commit_count(repo)
    diff = make_diff('../x.txt', 'a\n', 'b\n')
    assert write_file('../x.txt', commit_message='bad', diff=diff) == 'Unsafe path'
    assert commit_count(repo) == count


def test_patching_a_missing_file(repo):
    count = commit_count(repo)
    result = write_file('ghost.txt', commit_message='bad',
                        diff=make_diff('ghost.txt', 'a\n', 'b\n'))
    assert result.startswith('Error') and 'does not exist' in result
    assert not Path('ghost.txt').exists()
    assert commit_count(repo) == count


def test_creation_diff_is_rejected(repo):
    count = setup_file(repo)
    diff = '--- /dev/null\n+++ b/data.txt\n@@ -0,0 +1 @@\n+hello\n'
    assert write_file('data.txt', commit_message='bad', diff=diff).startswith('Error')
    nothing_changed(repo, count)


def test_deletion_diff_is_rejected(repo):
    setup_file(repo, 'small.txt', 'one\n')
    count = commit_count(repo)
    diff = '--- a/small.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-one\n'
    assert write_file('small.txt', commit_message='bad', diff=diff).startswith('Error')
    nothing_changed(repo, count, 'small.txt', 'one\n')


def test_rename_diff_is_rejected(repo):
    setup_file(repo, 'small.txt', 'one\n')
    count = commit_count(repo)
    diff = ('diff --git a/small.txt b/moved.txt\nsimilarity index 100%\n'
            'rename from small.txt\nrename to moved.txt\n')
    assert write_file('small.txt', commit_message='bad', diff=diff).startswith('Error')
    nothing_changed(repo, count, 'small.txt', 'one\n')
    assert not Path('moved.txt').exists()


def test_binary_diff_is_rejected(repo):
    Path('pic.bin').write_bytes(bytes([0, 1, 2, 255]))
    repo.git.add('pic.bin')
    repo.git.commit('-m', 'add binary')
    Path('pic.bin').write_bytes(bytes([0, 9, 9, 255]))
    diff = repo.git.diff('--binary', 'pic.bin')
    repo.git.checkout('pic.bin')
    count = commit_count(repo)
    result = write_file('pic.bin', commit_message='bad', diff=diff)
    assert result.startswith('Error')
    assert Path('pic.bin').read_bytes() == bytes([0, 1, 2, 255])
    assert commit_count(repo) == count


def test_contents_and_diff_together_are_rejected(repo):
    count = setup_file(repo)
    diff = make_diff('data.txt', ORIGINAL, edited({0: 'x\n'}))
    result = write_files([{'path': 'data.txt', 'contents': 'x', 'diff': diff}], 'both')
    assert result.startswith('Error')
    nothing_changed(repo, count)


# ----- batches -----

def test_batch_mixes_whole_files_and_patches(repo):
    setup_file(repo)
    count = commit_count(repo)
    new = edited({7: 'patched\n'})
    result = write_files([
        {'path': 'fresh.txt', 'contents': 'brand new\n'},
        {'path': 'data.txt', 'diff': make_diff('data.txt', ORIGINAL, new)},
        {'path': 'tool.py', 'contents': 'x = 1\n'},
    ], 'mixed batch')
    assert Path('fresh.txt').read_text(encoding='utf-8') == 'brand new\n'
    assert Path('data.txt').read_text(encoding='utf-8') == new
    assert commit_count(repo) == count + 1
    assert last_files(repo) == ['data.txt', 'fresh.txt', 'tool.py']
    assert 'Doctest report for tool.py' in result


def test_batch_with_invalid_last_entry_changes_nothing(repo):
    count = setup_file(repo)
    good = edited({7: 'patched\n'})
    bad_diff = make_diff('data.txt', ORIGINAL.replace('line 3', 'zzz'), good)
    result = write_files([
        {'path': 'fresh.txt', 'contents': 'would be created\n'},
        {'path': 'sub/deeper.py', 'contents': 'x = 1\n'},
        {'path': 'ok.txt', 'contents': 'fine'},
        {'path': 'data.txt', 'diff': bad_diff},
    ], 'should fail')
    assert result.startswith('Error')
    assert not Path('fresh.txt').exists()
    assert not Path('sub').exists()
    assert not Path('ok.txt').exists()
    nothing_changed(repo, count)


def test_batch_with_valid_patch_then_unsafe_path_changes_nothing(repo):
    count = setup_file(repo)
    new = edited({7: 'patched\n'})
    result = write_files([
        {'path': 'data.txt', 'diff': make_diff('data.txt', ORIGINAL, new)},
        {'path': '../escape.txt', 'contents': 'no'},
    ], 'should fail')
    assert result == 'Unsafe path'
    nothing_changed(repo, count)


def test_batch_with_two_patches_to_different_files(repo):
    setup_file(repo, 'a.txt')
    setup_file(repo, 'b.txt')
    count = commit_count(repo)
    new_a = edited({0: 'A\n'})
    new_b = edited({19: 'B\n'})
    write_files([
        {'path': 'a.txt', 'diff': make_diff('a.txt', ORIGINAL, new_a)},
        {'path': 'b.txt', 'diff': make_diff('b.txt', ORIGINAL, new_b)},
    ], 'two patches')
    assert Path('a.txt').read_text(encoding='utf-8') == new_a
    assert Path('b.txt').read_text(encoding='utf-8') == new_b
    assert commit_count(repo) == count + 1


# ----- extra checks added while verifying patching -----

def test_diff_with_different_old_and_new_names(repo):
    count = setup_file(repo)
    setup_file(repo, 'other.txt')
    count = commit_count(repo)
    diff = ('--- a/data.txt\n+++ b/other.txt\n@@ -1,3 +1,3 @@\n'
            ' line 1\n-line 2\n+changed\n line 3\n')
    result = write_file('data.txt', commit_message='bad', diff=diff)
    assert result.startswith('Error')
    nothing_changed(repo, count)
    assert Path('other.txt').read_text(encoding='utf-8') == ORIGINAL


def test_diff_header_that_points_outside_the_folder(repo):
    count = setup_file(repo)
    diff = make_diff('data.txt', ORIGINAL, edited({3: 'x\n'})).replace(
        '+++ b/data.txt', '+++ b/../escape.txt')
    assert write_file('data.txt', commit_message='bad', diff=diff).startswith('Error')
    nothing_changed(repo, count)
    assert not Path('../escape.txt').exists()


def test_empty_diff_is_rejected(repo):
    count = setup_file(repo)
    result = write_files([{'path': 'data.txt', 'diff': ''}], 'empty')
    assert result.startswith('Error')
    nothing_changed(repo, count)
