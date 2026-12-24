from conftest import make_weeks
from gitfetch.stats import (calculate_streaks, language_percentages,
                            total_contributions)


def test_streaks():
    assert calculate_streaks(make_weeks([1, 1, 1, 0, 2, 3])) == (2, 3)


def test_streak_survives_a_day_that_is_not_over():
    assert calculate_streaks(make_weeks([0, 1, 1, 0])) == (2, 2)


def test_streak_ends_after_a_full_day_without_contributions():
    assert calculate_streaks(make_weeks([1, 1, 0, 0])) == (0, 2)


def test_streaks_without_data():
    assert calculate_streaks([]) == (0, 0)
    assert calculate_streaks(make_weeks([0])) == (0, 0)


def test_total_contributions():
    assert total_contributions(make_weeks([1, 2, 3] * 5)) == 30


def test_language_percentages():
    languages = ["Python", "python", "Python", "Go", None, ""]
    assert language_percentages(languages) == {"Python": 75.0, "Go": 25.0}
    assert language_percentages([None]) == {}
