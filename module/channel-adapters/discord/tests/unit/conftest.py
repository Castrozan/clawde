import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "scripts"))
sys.path.append(
    str(pathlib.Path(__file__).resolve().parents[4] / "scripts" / "harness")
)
sys.path.append(
    str(pathlib.Path(__file__).resolve().parents[4] / "scripts" / "agent-wrapper")
)


@pytest.fixture(autouse=True)
def home_directory_is_isolated(tmp_path, monkeypatch):
    isolated_home_directory = tmp_path / "isolated-home"
    isolated_home_directory.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(isolated_home_directory))
