"""
Calculations on provider data, shared by the fetchers and the display.
"""

from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple


def total_contributions(weeks: List[Dict[str, Any]]) -> int:
    """Sum all contributions in the given weeks."""
    return sum(_daily_counts(weeks))


def calculate_streaks(weeks: List[Dict[str, Any]]) -> Tuple[int, int]:
    """
    Return the current and the longest streak, in days.

    The last day in the data is today. A day without contributions so far
    does not end the current streak, because the day is not over yet.
    """
    counts = _daily_counts(weeks)

    longest = run = 0
    for count in counts:
        run = run + 1 if count > 0 else 0
        longest = max(longest, run)

    if counts and counts[-1] == 0:
        counts = counts[:-1]
    current = 0
    for count in reversed(counts):
        if count <= 0:
            break
        current += 1

    return current, longest


def language_percentages(
        languages: Iterable[Optional[str]]) -> Dict[str, float]:
    """
    Turn one language name per repository into percentages.

    Repositories without a language are ignored. Names that differ only in
    case are merged under their most common spelling.
    """
    spellings: Dict[str, Counter] = defaultdict(Counter)
    for language in languages:
        if language:
            spellings[language.lower()][language] += 1

    total = sum(sum(names.values()) for names in spellings.values())
    return {
        names.most_common(1)[0][0]: sum(names.values()) / total * 100
        for names in spellings.values()
    }


def _daily_counts(weeks: List[Dict[str, Any]]) -> List[int]:
    return [day.get('contributionCount', 0)
            for week in weeks
            for day in week.get('contributionDays', [])]
