"""آزمونِ «راهِ تماسِ ساختگی روی صحنه نه» (instai/motion_plan/contacts.py و استفاده‌اش در role.write_plan)."""
import pytest

from instai.motion_plan.contacts import true_contacts


def test_an_invented_site_phone_or_handle_never_reaches_the_screen():
    """آزمون: سایت و شمارهٔ ساختگی حذف و شناسهٔ ساختگی با شناسهٔ خودِ کانال عوض می‌شود؛ گفتهٔ روایت می‌ماند."""
    scenes = [{"type": "title", "title": "قسمتِ تازه | www.madeup.com"}, {"type": "list", "items": ["زنگ بزنید 09121234567", "سایتِ nasa.gov را ببینید"]},
              {"type": "social_cta", "title": "دنبال کنید", "handle": "@example", "button": "دنبال کردن"}]
    out = true_contacts(scenes, handle="instai_fa", channel="اینستای", known="در سایتِ nasa.gov نوشته است")
    assert out[0]["title"] == "قسمتِ تازه" and out[1]["items"] == ["زنگ بزنید", "سایتِ nasa.gov را ببینید"]
    assert out[2] == {"type": "social_cta", "title": "دنبال کنید", "handle": "@instai_fa", "button": "دنبال کردن"}


def test_a_channel_without_a_handle_shows_its_name():
    """آزمون: کانالِ بی‌شناسه نامِ خودش را روی کارتِ پایانی دارد، نه «@example»؛ متنِ سالم دست نمی‌خورد."""
    card = {"type": "social_cta", "title": "قسمتِ بعد", "handle": "@example"}
    assert true_contacts(card, channel="ماجراهای نیما")["handle"] == "ماجراهای نیما"
    assert true_contacts(card)["handle"] == ""
    same = {"type": "stat", "value": "12.5", "label": "درصد", "source": "nasa.gov"}
    assert true_contacts(same) == same


@pytest.mark.django_db
def test_the_role_applies_it_to_the_answer_of_the_model():
    """آزمون: نقشِ نویسندهٔ طرح جوابِ مدل را از این صافی رد می‌کند."""
    from unittest import mock

    from instai.motion_plan import role
    from instai.remotion import kit as kitmod

    kit = kitmod.style_kit("whiteboard_explainer")
    answer = mock.Mock(data={"scenes": [{"type": "title", "duration": 3, "title": "سه نکته"}, {"type": "social_cta", "duration": 3, "title": "دنبال کنید", "handle": "@someone_else"}]}, model="m", attempts=1)
    with mock.patch.object(role, "call_json", return_value=answer):
        plan, info = role.write_plan("سه نکته دربارهٔ خواب", seconds=6.0, kit=kit, style=kit["key"], series={"channel": "خوابِ خوب", "handle": "khab_khoob"})
    assert info["origin"] == "ai" and plan["scenes"][-1]["handle"] == "@khab_khoob"
