"""Task 11 tests: 10-scenario end-to-end evaluation benchmark."""

from app.evaluation import run_10_scenario_evaluation


def test_ten_scenario_evaluation_suite():
    """Verify all 10 evaluation scenarios pass against real clean datasets."""
    summary = run_10_scenario_evaluation()
    assert summary["total_scenarios"] == 10
    assert summary["passed"] == 10
    assert summary["pass_rate_pct"] == 100.0
