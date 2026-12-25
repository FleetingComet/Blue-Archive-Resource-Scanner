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


def assign_names(
    scanned: Iterable[str], known: Iterable[str], threshold: float = 0.8
) -> dict[str, str]:
    """Pair scanned names with known names, as ``{known: scanned}``.

    Each name is used at most once. Exact matches go first, so a scanned item
    can never also supply the count of a similarly named item that was not
    scanned ("Beginner ..." for "Superior ..."). A misspelled name only goes to
    its single closest known name; if that one is taken, it stays unmatched.
    """
    known = list(dict.fromkeys(known))
    known_set = set(known)
    pairs: dict[str, str] = {}
    fuzzy: list[tuple[float, str, str]] = []
    for name in scanned:
        if name in known_set:
            pairs[name] = name
            continue
        match = process.extractOne(
            name, known, scorer=fuzz.ratio, score_cutoff=threshold * 100
        )
        if match:
            target, score, _ = match
            fuzzy.append((score, target, name))

    # The closest spelling gets the first pick.
    fuzzy.sort(key=lambda row: row[0], reverse=True)
    for _, target, name in fuzzy:
        pairs.setdefault(target, name)
    return pairs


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
