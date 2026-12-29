import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "scripts"))


@pytest.fixture(autouse=True)
def home_directory_is_isolated(tmp_path, monkeypatch):
    isolated_home_directory = tmp_path / "isolated-home"
    isolated_home_directory.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(isolated_home_directory))
