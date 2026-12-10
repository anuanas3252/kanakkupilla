from kanakku.kernel.redaction import SAFE_LOG_FIELDS, redact_mapping


def test_safe_log_fields_are_exactly_the_allowlisted_keys():
    assert (
        frozenset(
            {
                "service",
                "correlation_id",
                "route",
                "method",
                "status",
                "duration_ms",
                "module",
                "result",
                "error_code",
                "session_id",
            }
        )
        == SAFE_LOG_FIELDS
    )
    assert isinstance(SAFE_LOG_FIELDS, frozenset)


def test_safe_log_fields_exclude_the_keys_the_formatter_builds_itself():
    formatter_only = {"ts", "level", "logger", "event", "exc_type", "exc_frames"}
    assert not formatter_only & SAFE_LOG_FIELDS


def test_safe_log_fields_name_no_sensitive_data():
    sensitive = {
        "amount",
        "payee",
        "note",
        "body",
        "token",
        "cookie",
        "password",
        "prompt",
    }
    assert not sensitive & SAFE_LOG_FIELDS


def test_redact_mapping_keeps_only_allowed_keys():
    data = {"route": "/x", "payee": "ACME", "amount": "10.00", "status": 200}
    assert redact_mapping(data, frozenset({"route", "status"})) == {
        "route": "/x",
        "status": 200,
    }


def test_redact_mapping_with_the_log_allowlist_drops_money_and_payees():
    data = {"result": "failure", "payee": "ACME", "amount": "10.00"}
    assert redact_mapping(data, SAFE_LOG_FIELDS) == {"result": "failure"}


def test_redact_mapping_returns_a_new_dict_and_leaves_the_input_alone():
    data = {"route": "/x", "payee": "ACME"}
    result = redact_mapping(data, frozenset({"route"}))
    result["added"] = "later"
    assert data == {"route": "/x", "payee": "ACME"}


def test_redact_mapping_with_nothing_allowed_returns_nothing():
    assert redact_mapping({"route": "/x"}, frozenset()) == {}


def test_redact_mapping_of_an_empty_mapping_is_empty():
    assert redact_mapping({}, SAFE_LOG_FIELDS) == {}


def test_redact_mapping_ignores_allowed_keys_that_are_absent():
    assert redact_mapping({"route": "/x"}, frozenset({"route", "status"})) == {
        "route": "/x"
    }


def test_redact_mapping_matches_keys_exactly():
    data = {"Route": "/x", "route ": "/y", "route": "/z"}
    assert redact_mapping(data, frozenset({"route"})) == {"route": "/z"}


def test_redact_mapping_keeps_an_allowed_value_unchanged():
    marker = object()
    assert redact_mapping({"result": marker}, frozenset({"result"}))["result"] is marker
