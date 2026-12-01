"""Bound tool presentations; original records and explicit CLI drill-down stay intact."""
import json

LIMIT = 1999  # leave room for the CLI newline


def text_limit(text, more, limit=LIMIT):
    if len(text) <= limit: return text
    marker = '\n[truncated; more: ' + more + ']'
    budget = max(0, limit - len(marker))
    return text[:budget].rstrip() + marker


def read_result(value, more):
    """Keep small results byte-compatible; label every shortened result as incomplete."""
    def encoded(v): return json.dumps(v, indent=2, ensure_ascii=False)
    if len(encoded(value)) <= LIMIT: return value
    if isinstance(value, str):
        for width in (1500, 750, 375):
            short = text_limit(value, more, width)
            if len(encoded(short)) <= LIMIT: return short
    def shrink(v, width, count):
        if isinstance(v, str): return text_limit(v, 'see full record', width)
        if isinstance(v, list): return [shrink(x, width, count) for x in v[:count]]
        if isinstance(v, dict): return {k: shrink(x, width, count) for k, x in list(v.items())[:20]}
        return v
    for width, count in ((500, 5), (250, 3), (125, 2), (64, 1)):
        short = shrink(value, width, count)
        # A list stays a list (callers index it); the last element marks what was cut.
        result = {**short, 'truncated': True, 'more': more} if isinstance(short, dict) else (
            short + [{'truncated': True, 'more': more}] if isinstance(short, list) else {'items': short, 'truncated': True, 'more': more})
        if len(encoded(result)) <= LIMIT: return result
    return [{'truncated': True, 'more': more}] if isinstance(value, list) else {'truncated': True, 'more': more}
