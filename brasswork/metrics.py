"""Scoring functions for the evaluation. Pure functions: lists in, numbers out.

Each function takes simple Python values so it can be tested with tiny
hand-made examples where the right answer is known.
"""

import math

from brasswork.schema import ALLOWED_TAGS


def safe_divide(top, bottom):
    """top / bottom, or None when bottom is 0 (the metric is undefined, not zero)."""
    return top / bottom if bottom else None


def f1_score(precision, recall):
    """Harmonic mean of precision and recall. None if either is undefined; 0 if both are 0."""
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def tag_metrics(pairs):
    """Score predicted tags against expected tags.

    `pairs` is a list of (expected_tags, predicted_tags), one per draft.

    Returns a dict:
      exact_match      share of drafts whose predicted SET equals the expected set
      micro            {tp, fp, fn, precision, recall, f1} summed over all tags
      per_tag          {tag: {support, tp, fp, fn, precision, recall, f1}}

    For one tag: tp = predicted and expected, fp = predicted but not expected,
    fn = expected but not predicted. support = how often it was expected.
    """
    per_tag = {tag: {"support": 0, "tp": 0, "fp": 0, "fn": 0} for tag in ALLOWED_TAGS}
    exact = 0
    for expected, predicted in pairs:
        expected, predicted = set(expected), set(predicted)
        if expected == predicted:
            exact += 1
        for tag in expected | predicted:
            counts = per_tag.setdefault(tag, {"support": 0, "tp": 0, "fp": 0, "fn": 0})
            if tag in expected:
                counts["support"] += 1
            if tag in expected and tag in predicted:
                counts["tp"] += 1
            elif tag in predicted:
                counts["fp"] += 1
            else:
                counts["fn"] += 1

    for counts in per_tag.values():
        _add_precision_recall(counts)

    micro = {key: sum(c[key] for c in per_tag.values()) for key in ["tp", "fp", "fn"]}
    _add_precision_recall(micro)
    return {"exact_match": safe_divide(exact, len(pairs)), "micro": micro, "per_tag": per_tag}


def binary_metrics(pairs):
    """Score yes/no flags (needs_review). "True" is the positive class.

    `pairs` is a list of (expected_flag, predicted_flag).

    Returns {tp, fp, fn, tn, accuracy, precision, recall}:
      tp = both true, fp = predicted true but expected false,
      fn = predicted false but expected true, tn = both false.
    """
    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for expected, predicted in pairs:
        if expected and predicted:
            counts["tp"] += 1
        elif predicted:
            counts["fp"] += 1
        elif expected:
            counts["fn"] += 1
        else:
            counts["tn"] += 1
    counts["accuracy"] = safe_divide(counts["tp"] + counts["tn"], len(pairs))
    counts["precision"] = safe_divide(counts["tp"], counts["tp"] + counts["fp"])
    counts["recall"] = safe_divide(counts["tp"], counts["tp"] + counts["fn"])
    return counts


def latency_stats(seconds):
    """mean, median, p95, min, max of a list of durations. All None for an empty list.

    p95 uses the nearest-rank method: sort the values and take the one at
    position ceil(0.95 * n) (counting from 1). With few values p95 is close to max.
    """
    if not seconds:
        return {"count": 0, "mean": None, "median": None, "p95": None, "min": None, "max": None}
    ordered = sorted(seconds)
    n = len(ordered)
    middle = n // 2
    median = ordered[middle] if n % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    return {
        "count": n,
        "mean": sum(ordered) / n,
        "median": median,
        "p95": ordered[math.ceil(0.95 * n) - 1],
        "min": ordered[0],
        "max": ordered[-1],
    }


def stability(outputs_by_sample):
    """How often a sample got the same output in every run.

    `outputs_by_sample` maps sample_id -> list of outputs (one per run). Outputs
    must be comparable with == (e.g. a tuple of sorted tags and a flag).

    Returns {stable_share, unstable: {sample_id: [distinct outputs]}}.
    stable_share is None when there are no samples.
    """
    unstable = {}
    for sample_id, outputs in outputs_by_sample.items():
        distinct = []
        for output in outputs:
            if output not in distinct:
                distinct.append(output)
        if len(distinct) > 1:
            unstable[sample_id] = distinct
    total = len(outputs_by_sample)
    return {"stable_share": safe_divide(total - len(unstable), total), "unstable": unstable}


def _add_precision_recall(counts):
    counts["precision"] = safe_divide(counts["tp"], counts["tp"] + counts["fp"])
    counts["recall"] = safe_divide(counts["tp"], counts["tp"] + counts["fn"])
    counts["f1"] = f1_score(counts["precision"], counts["recall"])
