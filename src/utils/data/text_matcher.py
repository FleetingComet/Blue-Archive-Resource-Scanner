from collections.abc import Iterable, Mapping
from typing import Any

from rapidfuzz import fuzz, process


def closest_candidates(
    query: str,
    choices: Iterable[str],
    limit: int = 5,
    threshold: float = 0.8,
) -> list[str]:
    """The best ``limit`` choices for ``query``, best first.

    Unlike :func:`find_closest` this keeps several candidates: callers that
    have a second signal (e.g. image matching) re-rank them instead of
    trusting one fuzzy answer.
    """
    if not query or not choices or limit <= 0:
        return []
    matches = process.extract(
        query,
        choices,
        scorer=fuzz.ratio,
        score_cutoff=threshold * 100,
        limit=limit,
    )
    return [match[0] for match in matches]


def find_closest(
    query: str, choices: Iterable[str], threshold: float = 0.8
) -> str | None:
    """Return the closest match or None if below threshold."""
    candidates = closest_candidates(query, choices, limit=1, threshold=threshold)
    return candidates[0] if candidates else None


def closest_key(
    query: str | None,
    mapping: Mapping[str, Any],
    threshold: float = 0.6,
) -> Any:
    """Value of the key in ``mapping`` that best matches ``query``, or None.

    A name may belong to several rows (alternate styles share one name), so
    the first fuzzy-matching key wins and its whole value is returned. This is
    the text-only answer used when the picture match is not confident.
    """
    if not query or not mapping:
        return None
    matched = find_closest(query, mapping.keys(), threshold)
    return mapping.get(matched) if matched is not None else None
