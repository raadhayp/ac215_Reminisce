"""Entity resolution on names: Unicode letters survive normalization."""

from reminisce_common.names import Candidate, normalize, resolve


def test_normalize_keeps_unicode_letters():
    assert normalize("  Zoë   O'Brien ") == "zoë o'brien"
    assert normalize("Ｊｏｓé") == "josé"  # NFKC folds full-width letters
    assert normalize("STRASSE") == normalize("straße")  # casefold, not lower
    assert normalize("李 小龙") == "李 小龙"
    assert normalize("राम") == "राम"  # combining vowel signs are kept inside the word


def test_normalize_is_never_empty_for_a_non_empty_name():
    for name in ["李小龙", "Ольга", "محمد", "?!", "👵"]:
        assert normalize(name), name
    assert normalize("   ") == ""


def test_two_non_latin_names_stay_two_people():
    people = [Candidate("1", "李小龙"), Candidate("2", "王芳")]
    assert resolve("李小龙", people).person_id == "1"
    assert resolve("王芳", people).person_id == "2"
    assert resolve("张伟", people).person_id is None


def test_cyrillic_first_name_and_honorific():
    people = [Candidate("1", "Ольга Петрова"), Candidate("2", "Ann Lee")]
    assert resolve("Grandma Ольга", people).person_id == "1"
