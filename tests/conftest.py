"""Shared test helpers: a throwaway Git repository for every test."""
import git
import pytest


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Make a temporary Git repo with one commit, and work inside it."""
    monkeypatch.chdir(tmp_path)
    repository = git.Repo.init(tmp_path)
    with repository.config_writer() as settings:
        settings.set_value('user', 'name', 'Test User')
        settings.set_value('user', 'email', 'test@example.com')
        settings.set_value('core', 'autocrlf', 'false')
    (tmp_path / 'README.md').write_text('start\n', encoding='utf-8')
    repository.git.add('--all')
    repository.git.commit('-m', 'start')
    yield repository
    repository.close()


def commit_count(repository):
    """Return how many commits the repository has."""
    return int(repository.git.rev_list('--count', 'HEAD'))


def last_message(repository):
    """Return the newest commit message."""
    return repository.git.log('-1', '--format=%s')


def last_files(repository):
    """Return the sorted file names changed by the newest commit."""
    names = repository.git.show('--name-only', '--format=', 'HEAD')
    return sorted(names.split())
