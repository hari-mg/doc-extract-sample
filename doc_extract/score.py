"""The accuracy report's counting (SPEC section 6)."""
from math import sqrt

from .values import squash, tidy


def _blank(value):
    return value is None or not squash(value)


def score(items, runs=3):
    """Count one value of one document per item, over all its runs.

    An item is {"shape", "key": the right answer or None, "runs": [{"value", "state"}], "doc": optional}.
    A value is right only if every run is right. `missed` lists, by place, the items where a wrong value
    was marked Sure. Items that name their document are also counted by whole document. A mistake in the
    answer key, or an item that was never run, is refused: it would flatter the result.
    """
    out = dict(total=0, right=0, wrong=0, missing=0, invented=0, total_shown=0, right_shown=0,
               missed=[], sure=0, need_person=0)
    documents = {}  # name -> [every value right, no value needs a person]
    for place, item in enumerate(items):
        shape, shown = item["shape"], not _blank(item["key"])
        key = tidy(shape, item["key"]) if shown else None
        if shown and key is None:
            raise ValueError(f"item {place}: the answer key {item['key']!r} is not a value of shape {shape}")
        if len(item["runs"]) != runs:
            raise ValueError(f"item {place}: {len(item['runs'])} runs, not {runs}")
        # Where the page is blank, anything written at all is wrong.
        bad = [run for run in item["runs"]
               if (tidy(shape, run["value"]) != key if shown else not _blank(run["value"]))]
        out["total"] += 1
        out["total_shown"] += shown
        if not bad:
            out["right"] += 1
            out["right_shown"] += shown
        elif not shown:
            out["invented"] += 1
        elif any(not _blank(run["value"]) for run in bad):
            out["wrong"] += 1
        else:
            out["missing"] += 1
        if any(run["state"] == "Sure" for run in bad):
            out["missed"].append(place)
        always_sure = all(run["state"] == "Sure" for run in item["runs"])
        out["sure"] += always_sure
        out["need_person"] += not always_sure
        if "doc" in item:
            whole = documents.setdefault(item["doc"], [True, True])
            whole[0] &= not bad
            whole[1] &= always_sure
    out["documents"] = len(documents)
    out["documents_right"] = sum(right for right, _ in documents.values())
    out["documents_no_person"] = sum(alone for _, alone in documents.values())
    return out


def share_range(right, total, z=1.96):
    """The 95% range of a share (Wilson), so a result is never a bare percentage."""
    if not total:
        return 0.0, 1.0
    share = right / total
    scale = 1 + z * z / total
    centre = (share + z * z / (2 * total)) / scale
    half = z * sqrt(share * (1 - share) / total + z * z / (4 * total * total)) / scale
    return max(0.0, centre - half), 1.0 if right == total else min(1.0, centre + half)


def most_missed(sure):
    """With no missed error among `sure` values, the true share could still be about this (rule of three)."""
    return 1.0 if sure < 3 else 3 / sure
