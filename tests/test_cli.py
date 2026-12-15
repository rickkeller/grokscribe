"""The config path is positional. There is no --config flag."""

from typer.testing import CliRunner

from grokscribe.cli import app


def test_config_path_is_positional_and_dash_config_is_refused() -> None:
    runner = CliRunner()
    help_result = runner.invoke(app, ["--help"])
    assert help_result.exit_code == 0
    assert "--config" not in help_result.stdout
    assert "config" in help_result.stdout

    refused = runner.invoke(app, ["--config", "config.yaml"])
    assert refused.exit_code != 0
    assert "No such option" in refused.output
