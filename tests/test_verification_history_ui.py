from pathlib import Path
import subprocess

import site_prepare


def test_verification_history_ui_uses_cumulative_v2_metrics_and_keeps_legacy_separate():
    js = Path("verification_history_ui.js").read_text(encoding="utf-8")
    assert "verificationHistoryEnhancer" in js
    assert "cumulative_event_metrics" in js
    assert "cumulative_by_horizon" in js
    assert "legacy_baseline" in js
    assert "non indica un miglioramento dimostrato" in js
    assert "[30, 60, 120]" in js
    assert "horizonCard(horizon" in js
    assert "row.false_negative" in js


def test_site_prepare_embeds_verification_history_enhancer():
    scripts = site_prepare._dashboard_scripts()
    assert "verificationHistoryEnhancer" in scripts
    assert "verification_history_ui.js" not in scripts


def test_horizon_cards_preserve_undefined_metrics_and_separate_horizons():
    subprocess.run(["node", "tests/verification_horizons_browser.test.js"], check=True, timeout=15)
