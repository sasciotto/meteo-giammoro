from pathlib import Path


def test_diagnostics_are_hourly_not_started_after_every_weather_cycle():
    workflow = Path(".github/workflows/update-diagnostics.yml").read_text(encoding="utf-8")
    assert 'cron: "11 * * * *"' in workflow
    assert "workflow_dispatch:" in workflow
    assert "workflow_run:" not in workflow
    assert "jobs:" in workflow
    assert "timeout-minutes: 5" in workflow
    assert "python nowcast_calibration.py --verification verification.json" in workflow
    assert "python solar_validation.py --history solar_history.json" in workflow


def test_meteo_still_updates_independently():
    workflow = Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    assert "Verifica se serve un nuovo ciclo" in workflow
    assert "Prepara sito con previsione" in workflow
    assert "Pubblica GitHub Pages" in workflow
