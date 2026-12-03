"""Tests for the startup checks, AGENTS.md loading, and tool round trips."""
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
from groq.types.chat import ChatCompletionMessage
import chat
from chat import Chat, is_git_root, load_agents_file, main


# ----- startup: Git root check -----

def test_not_a_git_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert is_git_root() is False


def test_git_directory_is_accepted(repo):
    assert (Path('.git')).is_dir()
    assert is_git_root() is True


def test_git_file_is_accepted(tmp_path, monkeypatch):
    work = tmp_path / 'work'
    work.mkdir()
    subprocess.run(['git', 'init', '-q', f'--separate-git-dir={tmp_path / "gitdata"}',
                    str(work)], check=True)
    monkeypatch.chdir(work)
    assert (work / '.git').is_file()    # a file, not a folder
    assert is_git_root() is True


def test_subfolder_of_a_repo_is_rejected(repo, monkeypatch):
    Path('inner').mkdir()
    monkeypatch.chdir('inner')
    assert is_git_root() is False


def test_main_outside_git_stops_before_the_model(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'argv', ['chat', 'hello'])
    with patch('chat.Groq') as groq:
        with pytest.raises(SystemExit) as stopped:
            main()
    assert stopped.value.code == 1
    assert 'Git repository' in capsys.readouterr().out
    groq.assert_not_called()


def test_main_inside_git_runs(repo, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['chat'])
    with patch('chat.repl') as loop:
        main()
    loop.assert_called_once()


# ----- AGENTS.md -----

def test_agents_file_is_read_with_cat(repo, monkeypatch):
    Path('AGENTS.md').write_text('Always write doctests.\n', encoding='utf-8')
    calls = []
    real_cat = chat.cat

    def spy(path):
        calls.append(path)
        return real_cat(path)

    monkeypatch.setattr(chat, 'cat', spy)
    conversation = Chat()
    load_agents_file(conversation)
    assert calls == ['AGENTS.md']
    assert len(conversation.messages) == 1
    assert 'Always write doctests.' in conversation.messages[0]['content']


def test_no_agents_file_adds_nothing(repo):
    conversation = Chat()
    load_agents_file(conversation)
    assert conversation.messages == []


def test_main_adds_agents_file_before_question(repo, monkeypatch):
    Path('AGENTS.md').write_text('Be brief.\n', encoding='utf-8')
    monkeypatch.setattr(sys, 'argv', ['chat', 'hi'])
    with patch.object(Chat, 'send_message', return_value='ok') as send:
        main()
    send.assert_called_once_with('hi')


# ----- tool schemas and a full round trip -----

def test_all_four_tools_registered_with_matching_parameters():
    import inspect
    names = {spec['function']['name']: spec['function'] for spec in chat.tool_specs}
    for name in ['doctests', 'write_file', 'write_files', 'rm']:
        assert name in chat.functions
        assert name in names
        spec_parameters = set(names[name]['parameters']['properties'])
        function_parameters = set(inspect.signature(chat.functions[name]).parameters)
        assert spec_parameters <= function_parameters


def fake_client(*messages):
    """Make a pretend Groq client that returns the given messages in order."""
    client = MagicMock()
    client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=message)]) for message in messages
    ]
    return client


def test_model_requests_write_file_round_trip(repo):
    arguments = {'path': 'hello.txt', 'contents': 'Hi there\n',
                 'commit_message': 'add hello'}
    request = ChatCompletionMessage(
        role='assistant', content=None,
        tool_calls=[{'id': 'call-77', 'type': 'function', 'function': {
            'name': 'write_file', 'arguments': json.dumps(arguments)}}],
    )
    answer = ChatCompletionMessage(role='assistant', content='Done.')
    conversation = Chat()
    with patch('chat.Groq', return_value=fake_client(request, answer)):
        reply = conversation.send_message('please write hello.txt')
    assert reply == 'Done.'
    assert Path('hello.txt').read_text(encoding='utf-8') == 'Hi there\n'
    assert repo.git.log('-1', '--format=%s') == '[docchat] add hello'
    roles = [message['role'] for message in conversation.messages]
    assert roles == ['user', 'assistant', 'tool', 'assistant']
    # The request stays in the history before its result, and the ids match.
    assert conversation.messages[1]['tool_calls'][0]['id'] == 'call-77'
    assert conversation.messages[2]['tool_call_id'] == 'call-77'
    assert 'Committed' in conversation.messages[2]['content']


def test_tool_error_is_sent_back_to_the_model(repo):
    request = ChatCompletionMessage(
        role='assistant', content=None,
        tool_calls=[{'id': 'call-1', 'type': 'function', 'function': {
            'name': 'write_file', 'arguments': '{"bogus": "x.txt"}'}}],
    )
    answer = ChatCompletionMessage(role='assistant', content='Sorry.')
    conversation = Chat()
    with patch('chat.Groq', return_value=fake_client(request, answer)):
        conversation.send_message('go')
    assert conversation.messages[2]['tool_call_id'] == 'call-1'
    assert conversation.messages[2]['content'].startswith('Tool error')
