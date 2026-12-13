from datetime import datetime, timezone

import pytest

from windmill_factory.schedules import Plan, upcoming
from windmill_factory.usage import within_ceiling


def weekly(**changes):
    values = dict(name="Research", line="discovery", enabled=False, target="",
                  days=[6], time="02:30", timezone="Europe/Berlin")
    return Plan(**(values | changes))


@pytest.mark.parametrize("changes", [
    {"days": [0, 0]}, {"days": [-1]}, {"time": "24:00"}, {"timezone": "Moon/Sun"},
    {"provider": "codex", "model": "--danger"}, {"budget": {"max_tokens": True}},
    {"budget": {"max_cost": -1}}, {"budget": {"other": 1}}, {"line": "portfolio"},
    {"brief": "x"*2001}, {"line": "standard", "brief": "  "}, {"publish": True},
])
def test_bad_plan_cannot_be_saved_even_paused(changes):
    with pytest.raises(ValueError):
        weekly(**changes).validate_fields()


def test_local_time_skips_missing_spring_hour_and_rolls_over_to_next_week():
    plan = weekly()
    assert plan.cron() == "0 30 2 * * SUN"
    now = datetime(2026, 3, 28, tzinfo=timezone.utc)
    assert upcoming(plan, now) == "2026-04-05T00:30:00+00:00"


def test_sprowi_ceiling_is_cumulative_and_fails_closed():
    def allowed(limit, calls, model="gpt-5.5"):
        return within_ceiling(limit, calls, model, "codex")

    call = {"input_tokens": 1000, "output_tokens": 200}
    assert allowed({"max_tokens": 1201}, [call])
    assert not allowed({"max_tokens": 2400}, [call, call])
    assert allowed({"max_cost": .015}, [call])
    assert not allowed({"max_cost": .015}, [call, call])
    assert not allowed({"max_cost": 10}, [call], "unknown")
    assert not allowed({"max_tokens": 2000}, [call, {}])
