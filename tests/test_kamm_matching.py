from gs_pms.importers.kamm_matching import match_kamm_apartment


def test_explicit_apartment_code_matches_unambiguously():
    result = match_kamm_apartment("Apartment 76 - One Bedroom")

    assert result.matched is True
    assert result.apartment_code == "76"


def test_generic_category_label_alone_is_not_matched():
    """One-bedroom/Love/Presidential categories are shared by multiple units -
    the mapping isn't confirmed, so this must never guess."""
    result = match_kamm_apartment("One Bedroom Apartment")

    assert result.matched is False
    assert result.apartment_code is None
    assert result.candidate_codes == []


def test_multiple_codes_present_is_ambiguous_not_matched():
    result = match_kamm_apartment("Either unit 76 or unit 77, TBD")

    assert result.matched is False
    assert set(result.candidate_codes) == {"76", "77"}


def test_number_substring_inside_unrelated_digits_does_not_false_match():
    # "92" must not match inside "1992" or "7692".
    result = match_kamm_apartment("Booked in 1992, confirmation 7692001")

    assert result.matched is False
    assert result.candidate_codes == []


def test_none_fragments_are_ignored():
    result = match_kamm_apartment(None, "Love Apartment", None)

    assert result.matched is False
