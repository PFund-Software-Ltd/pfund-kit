from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from pfund_kit.cli.commands.config import config as config_group
from pfund_kit.config import Configuration


class _FakeConfig:
    filename = "config.yaml"

    def __init__(self) -> None:
        self.data_path: Path | None = None
        self.saved = False

    def save(self) -> None:
        self.saved = True


@pytest.mark.parametrize("arg", ["~/mydata", "'~/mydata'"])
def test_config_set_expands_tilde_even_if_quoted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arg: str
) -> None:
    # CliRunner passes args without a shell, so "~" arrives unexpanded,
    # exactly like a quoted '~/mydata' typed in a real shell.
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    cfg = _FakeConfig()
    result = CliRunner().invoke(
        config_group, ["set", "--data", arg.strip("'")], obj={"config": cfg}
    )
    assert result.exit_code == 0, result.output
    assert cfg.data_path == (tmp_path / "home" / "mydata").resolve()
    assert cfg.saved
    assert not (tmp_path / "~").exists()


def test_config_set_resolves_relative_against_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = _FakeConfig()
    result = CliRunner().invoke(
        config_group, ["set", "--data", "data"], obj={"config": cfg}
    )
    assert result.exit_code == 0, result.output
    assert cfg.data_path == (tmp_path / "data").resolve()
    assert cfg.data_path.is_absolute()


class _ResettableConfig(Configuration):
    DEFAULT_FILES = {}  # noqa: RUF012

    def _initialize_from_data(self) -> None:
        self.theme = self._data.get("theme", "default")

    def to_dict(self) -> dict:
        return {**super().to_dict(), "theme": self.theme}

    def prepare_docker_context(self) -> None:
        pass


def test_config_reset_restores_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    def load_config() -> _ResettableConfig:
        return _ResettableConfig("testproject", source_file=__file__)

    defaults = load_config().to_dict()
    cfg = load_config()
    cfg.theme = "dark"
    cfg.data_path = tmp_path / "custom"
    cfg.save()
    customized = cfg.file_path.read_text()

    # a new process loads the customized file before resetting it
    cfg = load_config()
    assert cfg.theme == "dark"
    result = CliRunner().invoke(
        config_group, ["reset", "--config-file"], obj={"config": cfg}
    )

    assert result.exit_code == 0, result.output
    assert cfg.to_dict() == defaults
    assert load_config().to_dict() == defaults
    assert (cfg.path / "config.yaml.bak").read_text() == customized
