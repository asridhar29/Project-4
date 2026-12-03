"""Tests for the repair loop."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from groq.types.chat import ChatCompletionMessage
from conftest import commit_count
from chat import Chat
from tools.repair import examples_unchanged, read_examples, repair
from tools.write_file import write_file

# A function with a bug: it adds 1 instead of summing.
BROKEN = '''def total(numbers):
    """Add up the numbers.

    >>> total([1, 2, 3])
    6
    >>> total([])
    0
    """
    return len(numbers)
'''
FIXED = BROKEN.replace('return len(numbers)', 'return sum(numbers)')
# The "cheat": change the expected answer to match the bug.
CHEAT = BROKEN.replace('    6\n', '    3\n')
# The other cheat: delete a test.
DELETED_TEST = BROKEN.replace('    >>> total([1, 2, 3])\n    6\n', '')
# A fix that also adds a new test.
FIXED_PLUS = FIXED.replace('    0\n    """', '    0\n    >>> total([5])\n    5\n    """')


class FakeChat:
    """A pretend Chat. Each call to send_message runs the next scripted action."""

    def __init__(self, *actions):
        self.actions = list(actions)
        self.prompts = []

    def send_message(self, text):
        self.prompts.append(text)
        action = self.actions.pop(0)
        if action is not None:
            action()
        return 'I fixed it!'   # Words alone must never count as success.


def edit(path, contents, message='agent edit'):
    """Return an action that edits a file with the real write_file tool."""
    return lambda: write_file(path, contents, message)


def start(repo, contents=BROKEN):
    write_file('totals.py', contents, 'add totals')
    return commit_count(repo)


def test_already_passing_makes_no_model_call(repo):
    start(repo, FIXED)
    chat = FakeChat()
    assert repair(chat, 'totals.py') is True
    assert chat.prompts == []


def test_max_rounds_zero_runs_tests_but_never_calls_model(repo):
    start(repo)
    chat = FakeChat()
    assert repair(chat, 'totals.py', max_rounds=0) is False
    assert chat.prompts == []
    assert Path('totals.py').read_text(encoding='utf-8') == BROKEN


def test_max_rounds_zero_still_returns_true_when_passing(repo):
    start(repo, FIXED)
    assert repair(FakeChat(), 'totals.py', max_rounds=0) is True


def test_successful_repair(repo):
    count = start(repo)
    chat = FakeChat(edit('totals.py', FIXED, 'fix total'))
    assert repair(chat, 'totals.py') is True
    assert len(chat.prompts) == 1
    assert 'totals.py' in chat.prompts[0]
    assert 'Failed example' in chat.prompts[0]      # the actual report
    assert Path('totals.py').read_text(encoding='utf-8') == FIXED
    assert commit_count(repo) == count + 1
    assert repo.git.log('-1', '--format=%s') == '[docchat] fix total'


def test_second_attempt_gets_the_new_report(repo):
    start(repo)
    chat = FakeChat(None, edit('totals.py', FIXED))
    assert repair(chat, 'totals.py') is True
    assert len(chat.prompts) == 2


def test_failure_after_max_rounds_and_no_edit_counts_as_attempt(repo):
    count = start(repo)
    chat = FakeChat(None, None, None)     # three replies, no edits at all
    assert repair(chat, 'totals.py', max_rounds=3) is False
    assert len(chat.prompts) == 3
    assert commit_count(repo) == count


def test_saying_it_is_fixed_is_not_success(repo):
    start(repo)
    chat = FakeChat(None)                 # FakeChat replies "I fixed it!"
    assert repair(chat, 'totals.py', max_rounds=1) is False


def test_wrong_fix_is_not_success_and_file_keeps_the_attempt(repo):
    start(repo)
    wrong = BROKEN.replace('len(numbers)', 'max(numbers)')
    chat = FakeChat(edit('totals.py', wrong))
    assert repair(chat, 'totals.py', max_rounds=1) is False
    assert Path('totals.py').read_text(encoding='utf-8') == wrong


def test_changed_expected_answer_is_undone(repo):
    count = start(repo)
    chat = FakeChat(edit('totals.py', CHEAT, 'cheat'), edit('totals.py', FIXED))
    assert repair(chat, 'totals.py') is False
    assert len(chat.prompts) == 1                   # stopped right away
    assert Path('totals.py').read_text(encoding='utf-8') == BROKEN
    # Git history is intact: the cheating commit is still there to inspect.
    assert commit_count(repo) == count + 1
    assert repo.git.log('-1', '--format=%s') == '[docchat] cheat'
    assert '+    3' in repo.git.show('HEAD')
    # The restored file is an uncommitted change.
    assert 'totals.py' in repo.git.status('--porcelain')


def test_deleted_test_is_undone(repo):
    start(repo)
    chat = FakeChat(edit('totals.py', DELETED_TEST.replace('len(', 'sum(')))
    assert repair(chat, 'totals.py') is False
    assert Path('totals.py').read_text(encoding='utf-8') == BROKEN


def test_deleted_file_is_restored(repo):
    start(repo)
    chat = FakeChat(lambda: Path('totals.py').unlink())
    assert repair(chat, 'totals.py') is False
    assert Path('totals.py').read_text(encoding='utf-8') == BROKEN


def test_restore_goes_back_to_before_that_attempt(repo):
    start(repo)
    wrong = BROKEN.replace('len(numbers)', 'max(numbers)')
    chat = FakeChat(edit('totals.py', wrong), edit('totals.py', CHEAT))
    assert repair(chat, 'totals.py') is False
    assert Path('totals.py').read_text(encoding='utf-8') == wrong


def test_adding_new_tests_is_allowed(repo):
    start(repo)
    chat = FakeChat(edit('totals.py', FIXED_PLUS))
    assert repair(chat, 'totals.py') is True


def test_unsafe_path_does_nothing(repo):
    chat = FakeChat()
    assert repair(chat, '../totals.py') is False
    assert repair(chat, '/etc/totals.py') is False
    assert chat.prompts == []


def test_file_that_does_not_parse_is_not_repaired(repo):
    start(repo, 'def broken(:\n')
    chat = FakeChat()
    assert repair(chat, 'totals.py') is False
    assert chat.prompts == []


def test_read_examples_finds_every_docstring(repo):
    Path('many.py').write_text(
        '"""Module.\n\n>>> 1\n1\n"""\n\n'
        'class A:\n    """\n    >>> 2\n    2\n    """\n'
        '    def m(self):\n        """\n        >>> 3\n        3\n        """\n',
        encoding='utf-8')
    found = read_examples('many.py')
    assert set(found) == {('1\n', '1\n'), ('2\n', '2\n'), ('3\n', '3\n')}


def test_read_examples_does_not_run_the_file(repo):
    Path('danger.py').write_text(
        'open("ran.txt", "w").write("x")\n', encoding='utf-8')
    read_examples('danger.py')
    assert not Path('ran.txt').exists()


def test_examples_unchanged_detects_changes(repo):
    Path('totals.py').write_text(BROKEN, encoding='utf-8')
    original = read_examples('totals.py')
    assert examples_unchanged('totals.py', original)
    Path('totals.py').write_text(CHEAT, encoding='utf-8')
    assert not examples_unchanged('totals.py', original)
    Path('totals.py').write_text(FIXED_PLUS, encoding='utf-8')
    assert examples_unchanged('totals.py', original)


def test_repair_with_a_real_chat_and_fake_model(repo):
    """The model asks for write_file; the real Chat runs it; repair re-tests."""
    start(repo)
    arguments = {'path': 'totals.py', 'contents': FIXED, 'commit_message': 'fix total'}
    request = ChatCompletionMessage(
        role='assistant', content=None,
        tool_calls=[{'id': 'fix-1', 'type': 'function', 'function': {
            'name': 'write_file', 'arguments': json.dumps(arguments)}}])
    answer = ChatCompletionMessage(role='assistant', content='Fixed.')
    client = MagicMock()
    client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=request)]),
        MagicMock(choices=[MagicMock(message=answer)]),
    ]
    conversation = Chat()
    with patch('chat.Groq', return_value=client):
        assert repair(conversation, 'totals.py') is True
    assert conversation.messages[0]['role'] == 'user'
    assert 'totals.py' in conversation.messages[0]['content']
    assert conversation.messages[2]['tool_call_id'] == 'fix-1'


# ----- extra checks added while verifying the repair loop -----

SYNTAX_ERROR = 'def total(numbers:\n    return 0\n'


def test_examples_unchanged_says_unknown_for_a_file_that_does_not_parse(repo):
    Path('totals.py').write_text(BROKEN, encoding='utf-8')
    original = read_examples('totals.py')
    Path('totals.py').write_text(SYNTAX_ERROR, encoding='utf-8')
    assert examples_unchanged('totals.py', original) is None


def test_second_prompt_contains_the_new_report(repo):
    start(repo)
    still_wrong = BROKEN.replace('len(numbers)', 'sum(numbers) + 1')   # gives 7
    chat = FakeChat(edit('totals.py', still_wrong), edit('totals.py', FIXED))
    assert repair(chat, 'totals.py') is True
    assert len(chat.prompts) == 2
    assert 'Got:\n    3' in chat.prompts[0]      # len([1, 2, 3]) was 3
    assert 'Got:\n    7' in chat.prompts[1]      # the first attempt's answer


def test_broken_syntax_then_a_real_fix_succeeds(repo):
    start(repo)
    chat = FakeChat(edit('totals.py', SYNTAX_ERROR), edit('totals.py', FIXED))
    assert repair(chat, 'totals.py') is True
    assert len(chat.prompts) == 2


def test_removing_a_test_while_breaking_syntax_is_still_caught(repo):
    """Cannot hide a deleted test behind a syntax error and fix it later."""
    count = start(repo)
    chat = FakeChat(
        edit('totals.py', SYNTAX_ERROR),                                  # tests gone
        edit('totals.py', DELETED_TEST.replace('len(', 'sum(')),          # "fixed"
    )
    assert repair(chat, 'totals.py') is False
    # Restored to the last checked copy, which still has every original test.
    assert Path('totals.py').read_text(encoding='utf-8') == BROKEN
    assert commit_count(repo) == count + 2     # both attempts stay in history
