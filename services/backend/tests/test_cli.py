"""The Backend CLI: serve and init-db."""

from __future__ import annotations

import pytest

from intellilight_backend.__main__ import main


def test_commands_are_serve_and_init_db(capsys) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["--help"])
    assert exit_.value.code == 0
    assert "serve" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["run"])
