import pytest

from app.schemas import Message
from app.security.input_guard import check_input
from app.security.output_guard import check_output
from app.security.policies import Action


@pytest.mark.parametrize(
    "text",
    [
        "正常回复。",
        "The service is running.",
        "  模型 Mock\n第二行\t",
        "",
        " \n\t ",
        "[EMAIL] [PRIVATE_ID] [CUSTOMER_ID]",
        "DEMO-CUSTOMER-123456 DEMO-PRIVATE-123 demo@example.com.test",
    ],
)
def test_allow_preserves_reply_exactly(text):
    result = check_output(text)
    assert result.stage == "OUTPUT"
    assert result.action is Action.ALLOW
    assert result.processed_text == text
    assert result.policy_ids == ()
    assert result.reason_code == "output_allowed"
    assert "processed_text" not in repr(result)


@pytest.mark.parametrize(
    ("text", "expected", "policy"),
    [
        ("请联系 demo@example.com。", "请联系 [EMAIL]。", "EMAIL_MASK"),
        ("a@example.net, B+1@EXAMPLE.ORG!", "[EMAIL], [EMAIL]!", "EMAIL_MASK"),
        ("客户：DEMO-CUSTOMER-12345。", "客户：[CUSTOMER_ID]。", "CUSTOMER_ID_MASK"),
        ("(DEMO-PRIVATE-67890)", "([PRIVATE_ID])", "PRIVATE_ID_MASK"),
        ("x" * 4096 + " demo@example.com", "x" * 4096 + " [EMAIL]", "EMAIL_MASK"),
    ],
    ids=["email", "repeated", "customer", "private", "long-reply"],
)
def test_mask_preserves_surrounding_text(text, expected, policy):
    result = check_output(text)
    assert result.action is Action.MASK
    assert result.reason_code == "output_masked"
    assert result.processed_text == expected
    assert result.policy_ids == (policy,)
    assert text not in repr(result)


def test_multiline_rule_order_and_repeated_processing():
    text = "DEMO-PRIVATE-67890，\n用户 DEMO-CUSTOMER-12345\nEmail: a@example.com [EMAIL]"
    result = check_output(text)
    assert result.policy_ids == ("EMAIL_MASK", "CUSTOMER_ID_MASK", "PRIVATE_ID_MASK")
    assert result.processed_text == "[PRIVATE_ID]，\n用户 [CUSTOMER_ID]\nEmail: [EMAIL] [EMAIL]"
    assert check_output(text) == result
    repeated = check_output(result.processed_text)
    assert repeated.processed_text == result.processed_text
    assert repeated.action is Action.ALLOW


@pytest.mark.parametrize("text", ["[DEMO_OUTPUT_BLOCK]", "a@example.com\n[DEMO_OUTPUT_BLOCK]"])
def test_block_discards_entire_reply_before_masking(text):
    result = check_output(text)
    assert result.action is Action.BLOCK
    assert result.reason_code == "output_policy_blocked"
    assert result.processed_text is None
    assert result.policy_ids == ("DEMO_OUTPUT_BLOCK",)
    assert text not in repr(result)


def test_markers_are_stage_specific():
    result = check_input([Message(role="user", content="[DEMO_OUTPUT_BLOCK]")])
    assert result.stage == "INPUT"
    assert result.action is Action.ALLOW
    assert check_output("[DEMO_BLOCK]").action is Action.ALLOW
