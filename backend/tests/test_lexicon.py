import pytest

from app.agent.lexicon import is_affirmative, is_negative


@pytest.mark.parametrize("text", ["yes", "Yes!", "y", "yeah", "yep", "confirm", "Confirmed.", "go ahead", "place it",
                                  "place the order", "ok", "okay", "sure", "haan", "haa", "han", "ha", "ji", "haan ji",
                                  "theek hai", "thik hai", "kar do", "order kar do", "chalega", "done", "yes please",
                                  "haan kar do", "yes, go ahead", "kar do na", "haan bhai order kar do",
                                  "yes i am okay with that", "Yes, I'm fine with it", "yes go for it", "I agree",
                                  "that works", "yes place the order", "ok with me"])
def test_affirmative(text):
    assert is_affirmative(text) and not is_negative(text)


@pytest.mark.parametrize("text", ["no", "nahi", "nahin", "mat karo", "cancel", "ruko", "wait", "no wait", "not yet",
                                  "don't", "stop", "i am not okay with that", "not okay"])
def test_negative(text):
    assert is_negative(text) and not is_affirmative(text)


@pytest.mark.parametrize("text", ["yes but change it to two", "haan lekin paneer badlo", "ok swap the paneer",
                                  "yes instead make it veg", "what is in it?", "", "make it two", "yes?",
                                  "i am with my friend", "yes i am okay with that but make it one"])
def test_not_a_clean_yes(text):
    assert not is_affirmative(text)


@pytest.mark.parametrize("text", ["yes नहीं", "ok मत करो", "yes 2", "yes ruko", "haan ❌", "yes, nein"])
def test_fail_closed_on_unknown_or_mixed(text):
    assert not is_affirmative(text)


@pytest.mark.parametrize("text", ["हाँ", "हां", "जी हाँ", "हाँ कर दो", "ठीक है"])
def test_devanagari_yes(text):
    assert is_affirmative(text)


@pytest.mark.parametrize("text", ["नहीं", "मत करो", "रुको"])
def test_devanagari_no(text):
    assert is_negative(text) and not is_affirmative(text)


@pytest.mark.parametrize("text,lang", [
    ("order something spicy under 300", "english"),
    ("I want paneer tikka from Bengaluru", "english"),
    ("kuch spicy veg chahiye 300 ke andar", "hinglish"),
    ("mujhe prawn curry chahiye", "hinglish"),
    ("10 paneer biryani office ke liye", "hinglish"),
    ("मुझे पनीर चाहिए", "hindi"),
])
def test_detect_language(text, lang):
    from app.agent.lexicon import detect_language

    assert detect_language(text) == lang


@pytest.mark.parametrize("text", ["Yes, place the order", "Yes, go ahead"])
def test_web_confirm_buttons_send_a_clean_yes(text):
    # web/lib/confirm.ts sends exactly these; if they stop parsing as yes the buttons silently break.
    assert is_affirmative(text)


@pytest.mark.parametrize("text", ["I'm done", "I am done with this", "done for now", "i am done", "ok i am done"])
def test_done_meaning_stop_is_not_a_yes(text):
    assert not is_affirmative(text)


def test_done_on_its_own_is_still_a_yes():
    assert is_affirmative("done") and is_affirmative("Done!")
