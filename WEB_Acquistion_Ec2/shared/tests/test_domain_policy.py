import json

from shared.domain_policy import (
    ACTION_PACING_FLOOR_SECONDS,
    allow_off_hours,
    host_from_url,
    match_domain_policy,
    parse_domain_policies,
    resolve_action_pacing,
    working_hours_override,
)


def test_exact_host_beats_wildcard():
    policies = parse_domain_policies(
        json.dumps(
            {
                "*.snapon.com": {"min_action_interval_seconds": 8},
                "kiatechinfo.snapon.com": {"min_action_interval_seconds": 6},
            }
        )
    )
    assert match_domain_policy("kiatechinfo.snapon.com", policies)["min_action_interval_seconds"] == 6
    min_s, _ = resolve_action_pacing(
        "shop.snapon.com",
        policies_json=json.dumps(
            {"*.snapon.com": {"min_action_interval_seconds": 8, "max_action_interval_seconds": 9}}
        ),
    )
    assert min_s == 8


def test_pacing_floor_without_signoff():
    policies = json.dumps(
        {"example.com": {"min_action_interval_seconds": 1, "max_action_interval_seconds": 2}}
    )
    minimum, maximum = resolve_action_pacing("example.com", policies_json=policies)
    assert minimum == ACTION_PACING_FLOOR_SECONDS
    assert maximum >= minimum


def test_pacing_below_floor_with_signoff():
    policies = json.dumps(
        {
            "example.com": {
                "min_action_interval_seconds": 1,
                "max_action_interval_seconds": 2,
                "pacing_below_floor_signed_off": True,
            }
        }
    )
    minimum, maximum = resolve_action_pacing("example.com", policies_json=policies)
    assert minimum == 1.0
    assert maximum == 2.0


def test_missing_policy_uses_defaults():
    minimum, maximum = resolve_action_pacing("unknown.example", policies_json="{}")
    assert minimum == ACTION_PACING_FLOOR_SECONDS
    assert maximum == 6.0


def test_allow_off_hours_requires_explicit_override():
    policies = json.dumps(
        {"special.example": {"working_hours_override": {"allow_off_hours": True}}}
    )
    assert allow_off_hours("special.example", policies) is True
    assert allow_off_hours("other.example", policies) is False


def test_host_from_url_and_parse_errors():
    assert host_from_url("") == ""
    assert host_from_url("kiatechinfo.snapon.com") == "kiatechinfo.snapon.com"
    assert host_from_url("https://KiaTechInfo.Snapon.com/x") == "kiatechinfo.snapon.com"
    assert parse_domain_policies("") == {}
    assert parse_domain_policies("{") == {}
    assert parse_domain_policies("[1]") == {}
    assert parse_domain_policies('{"ok": {"allowed": true}, "1": "skip"}')["ok"]["allowed"] is True


def test_working_hours_override_and_clamp():
    policies = json.dumps(
        {
            "x.example": {
                "working_hours_override": "bad",
                "min_action_interval_seconds": -1,
                "max_action_interval_seconds": 1,
            }
        }
    )
    assert allow_off_hours("x.example", policies) is False
    assert working_hours_override("x.example", policies) == {}
    policies2 = json.dumps(
        {"x.example": {"working_hours_override": {"timezone": "UTC"}}}
    )
    assert working_hours_override("x.example", policies2)["timezone"] == "UTC"
    minimum, maximum = resolve_action_pacing(
        "x.example",
        policies_json=json.dumps(
            {
                "x.example": {
                    "min_action_interval_seconds": None,
                    "max_action_interval_seconds": 3,
                    "pacing_below_floor_signed_off": True,
                }
            }
        ),
    )
    assert minimum == ACTION_PACING_FLOOR_SECONDS
    assert maximum == ACTION_PACING_FLOOR_SECONDS
    parse_domain_policies.cache_clear()
