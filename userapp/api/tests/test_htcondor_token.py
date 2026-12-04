"""HTCONDOR_TOKEN is written where htcondordb's client looks for tokens."""

import os
import stat

import pytest

from userapp import htcondor_token


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv(htcondor_token.TOKEN_ENV, raising=False)
    for knob in htcondor_token.TOKEN_DIRECTORY_KNOBS:
        monkeypatch.delenv(knob, raising=False)
    return monkeypatch


def test_nothing_without_a_token():
    assert htcondor_token.install_htcondor_token() is None
    for knob in htcondor_token.TOKEN_DIRECTORY_KNOBS:
        assert knob not in os.environ


def test_blank_token_is_unset(clean_env):
    clean_env.setenv(htcondor_token.TOKEN_ENV, "  \n")
    assert htcondor_token.install_htcondor_token() is None


def test_token_written_privately_and_knobs_point_at_it(clean_env):
    clean_env.setenv(htcondor_token.TOKEN_ENV, "  eyJhbGciOi.payload.sig\n")
    directory = htcondor_token.install_htcondor_token()

    for knob in htcondor_token.TOKEN_DIRECTORY_KNOBS:
        assert os.environ[knob] == directory
    assert stat.S_IMODE(os.stat(directory).st_mode) == 0o700

    (name,) = os.listdir(directory)
    path = os.path.join(directory, name)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    with open(path) as file:
        assert file.read() == "eyJhbGciOi.payload.sig\n"


def test_overrides_an_existing_directory(clean_env):
    clean_env.setenv(htcondor_token.TOKEN_ENV, "tok")
    clean_env.setenv("_CONDOR_SEC_TOKEN_DIRECTORY", "/elsewhere")
    directory = htcondor_token.install_htcondor_token()
    assert os.environ["_CONDOR_SEC_TOKEN_DIRECTORY"] == directory
