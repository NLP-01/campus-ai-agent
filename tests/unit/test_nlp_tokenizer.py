from backend.nlp.tokenizer import DEFAULT_ALLOWED_POS, KiwiTokenizer


def test_condition_words_are_retained():
    tokens = KiwiTokenizer().tokenize("안 된다. 못 한다. 이상 이하 초과 미만 다만")
    for word in ("안", "못", "이상", "이하", "초과", "미만", "다만"):
        assert word in tokens


def test_particles_endings_and_punctuation_are_filtered():
    tokens = KiwiTokenizer().tokenize("학생은 휴학을 신청한다!")
    assert "학생" in tokens and "휴학" in tokens and "신청" in tokens
    assert "은" not in tokens and "을" not in tokens and "!" not in tokens


def test_numbers_and_english_are_retained_normalized():
    tokens = KiwiTokenizer().tokenize("2026-1 AI")
    assert "2026-1" in tokens and "ai" in tokens


def test_empty_input_and_custom_pos_filter():
    tokenizer = KiwiTokenizer(allowed_pos={"NNG"})
    assert tokenizer.tokenize("   ") == []
    assert tokenizer.tokenize("휴학은 가능하다") == ["휴학", "가능"]
    assert "MAG" in DEFAULT_ALLOWED_POS


def test_explicit_falsey_kiwi_instance_is_preserved():
    class FalseyKiwi:
        def __bool__(self):
            return False

        def tokenize(self, text):
            return []

    assert KiwiTokenizer(FalseyKiwi()).tokenize("입력") == []
