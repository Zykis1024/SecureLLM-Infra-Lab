import pytest

from app.schemas import Message
from app.security.input_guard import check_input
from app.security.policies import Action


def test_allow_preserves_normal_text_without_sharing_mutable_messages():
    original = Message(role="user", content="测试 Docker v1.2 [EMAIL] DEMO-CUSTOMER-123456")
    result = check_input([original])
    assert result.action is Action.ALLOW
    assert result.policy_ids == ()
    assert result.reason_code == "input_allowed"
    assert result.processed_messages == (original,)
    assert result.processed_messages[0] is not original
    assert original.content not in repr(result)


@pytest.mark.parametrize(
    ("text", "expected", "policy"),
    [
        ("邮箱demo@example.com。", "邮箱[EMAIL]。", "EMAIL_MASK"),
        ("A.b+1@EXAMPLE.ORG, x@example.net", "[EMAIL], [EMAIL]", "EMAIL_MASK"),
        ("客户DEMO-CUSTOMER-12345编号", "客户[CUSTOMER_ID]编号", "CUSTOMER_ID_MASK"),
        ("ID: DEMO-PRIVATE-67890!", "ID: [PRIVATE_ID]!", "PRIVATE_ID_MASK"),
        ("DEMO-CUSTOMER-12345@example.com", "[EMAIL]", "EMAIL_MASK"),
    ],
)
def test_mask_replaces_all_matches_and_preserves_context(text, expected, policy):
    message = Message(role="user", content=text)
    result = check_input([message])
    assert result.action is Action.MASK
    assert result.policy_ids == (policy,)
    assert result.reason_code == "input_masked"
    assert result.processed_messages == (Message(role="user", content=expected),)
    assert message.content == text


def test_scope_excludes_similar_strings():
    text = "XDEMO-CUSTOMER-12345 DEMO-PRIVATE-1234 DEMO-PRIVATE-12345a demo@example.com.test"
    result = check_input([Message(role="user", content=text)])
    assert result.action is Action.ALLOW
    assert result.processed_messages[0].content == text


def test_all_roles_are_copied_and_policy_ids_are_unique_in_rule_order():
    messages = [
        Message(role="system", content="ID DEMO-PRIVATE-00001"),
        Message(role="user", content="客户 DEMO-CUSTOMER-23456"),
        Message(role="assistant", content="回复 demo@example.com"),
        Message(role="user", content="联系 demo@example.com，编号 DEMO-PRIVATE-12345"),
    ]
    before = [m.model_dump() for m in messages]
    result = check_input(messages)
    assert [m.model_dump() for m in messages] == before
    assert result.action is Action.MASK
    assert result.policy_ids == ("EMAIL_MASK", "CUSTOMER_ID_MASK", "PRIVATE_ID_MASK")
    assert [(m.role, m.content) for m in result.processed_messages] == [
        ("system", "ID [PRIVATE_ID]"),
        ("user", "客户 [CUSTOMER_ID]"),
        ("assistant", "回复 [EMAIL]"),
        ("user", "联系 [EMAIL]，编号 [PRIVATE_ID]"),
    ]
    second = check_input(result.processed_messages)
    assert second.action is Action.ALLOW
    assert second.processed_messages == result.processed_messages


@pytest.mark.parametrize("turn", [0, 1, 2])
def test_block_anywhere_discards_entire_conversation(turn):
    messages = [
        Message(role="system", content="system"),
        Message(role="assistant", content="previous"),
        Message(role="user", content="demo@example.com"),
    ]
    messages[turn].content += " [DEMO_BLOCK] text"
    result = check_input(messages)
    assert result.action is Action.BLOCK
    assert result.policy_ids == ("DEMO_BLOCK",)
    assert result.reason_code == "input_policy_blocked"
    assert result.processed_messages == ()
