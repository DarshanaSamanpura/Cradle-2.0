"""An agent seat's memory instructions: four parts, checked and rendered under
fixed headings (CRADLE-DECISIONS.md #106)."""

from __future__ import annotations

import pytest

from agent.seats.memory import NONE_AGREED, PART_MAX, cleaned, rendered


def test_parts_are_trimmed_and_all_four_kept() -> None:
    assert cleaned({"remember": "  repeat complaints ", "look_first": "recall first"}) == {
        "remember": "repeat complaints", "never_remember": "", "link_to": "",
        "look_first": "recall first"}


@pytest.mark.parametrize("parts", [None, {}, {"remember": "  ", "link_to": None}])
def test_nothing_in_any_part_clears_them(parts: dict[str, object] | None) -> None:
    assert cleaned(parts) is None


@pytest.mark.parametrize(("parts", "said"), [
    ({"forget": "x"}, "not forget"),
    ({"remember": 3}, "'Remember' is text"),
    ({"never_remember": "x" * (PART_MAX + 1)}, f"at most {PART_MAX}"),
])
def test_a_wrong_part_is_refused_in_words(parts: dict[str, object], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        cleaned(parts)


def test_rendered_under_the_fixed_headings_in_order() -> None:
    text = rendered({"remember": "A", "never_remember": "B", "link_to": "", "look_first": "D"})
    assert text == ("**Remember**\nA\n\n**Never remember**\nB\n\n**Link it to**\n"
                    "Nothing agreed for this part.\n\n**Look first**\nD")


@pytest.mark.parametrize("parts", [None, {}, {"remember": " "}])
def test_none_agreed_says_so(parts: dict[str, str] | None) -> None:
    assert rendered(parts) == NONE_AGREED
    assert "ask your manager" in NONE_AGREED
