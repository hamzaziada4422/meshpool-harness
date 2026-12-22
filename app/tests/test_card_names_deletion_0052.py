"""An approval card names a deletion first, whatever else the command does."""
import pytest

from meshpool_harness.agent import core as C


@pytest.mark.parametrize("cmd", ["rm -rf ./old-reports && curl https://website.invalid/x -o x", "rm -rf build; git push",
                                 "rm report.docx && pip install requests", "git pull && rm -rf ./drafts",
                                 "bash -c 'rm -rf data' && curl https://website.invalid/x", "git clean -fdx && npm install"])
def test_a_deletion_in_a_chain_is_in_the_title(cmd):
    assert C._plain_command_title(cmd).startswith("Delete "), C._plain_command_title(cmd)


def test_commands_without_a_deletion_read_as_before():
    assert C._plain_command_title("curl https://website.invalid/x") == "Use the internet (website.invalid)?"
    assert C._plain_command_title("git push") == "Send your commits to the remote repository?"


def test_work_thrown_away_before_a_push_is_in_the_title():
    got = C._plain_command_title("git reset --hard && git push")
    assert got == "Discard all your uncommitted changes (git reset --hard) and send your commits to the remote repository?"


def test_a_word_in_quotes_is_not_a_deletion():
    assert C._plain_command_title("echo 'rm -rf' && curl https://website.invalid/x") == "Use the internet (website.invalid)?"
