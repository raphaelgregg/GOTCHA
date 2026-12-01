"""A linha de comando só expõe o servidor em 127.0.0.1."""

from pathlib import Path

import pytest
import uvicorn

from gotcha import cli


def test_server_binds_only_to_localhost(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw))
    monkeypatch.setattr("sys.argv", ["gotcha", "--no-browser", "--data-dir", str(tmp_path), "--port", "9999"])
    cli.main()
    assert seen["host"] == "127.0.0.1" and seen["port"] == 9999


def test_there_is_no_option_to_listen_on_other_interfaces(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("sys.argv", ["gotcha", "--host", "0.0.0.0", "--data-dir", str(tmp_path)])
    with pytest.raises(SystemExit):
        cli.main()


def test_data_dir_can_be_set_by_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GOTCHA_DATA_DIR", str(tmp_path / "dados"))
    assert cli.default_data_dir() == tmp_path / "dados"
