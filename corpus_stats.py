#!/usr/bin/env python3
"""Corpus statistics for learning a writer's voice from their own posts.

Built for the three-pass reading method: read once for logic, again for
differences and what the first pass missed, a third time for finer logic.
This tool supplies the counts those passes need, with three guardrails
baked into every report:

1. Report the text-bearing count beside every sample size. A corpus of
   500 posts where 300 are bare photos is a corpus of 200.
2. Report length distribution, not the average. A writer who posts one
   line or a long replay needs one of those shapes, not a medium compromise.
3. Absence from a sample is absence, never proof. A term with count 0
   means "not in this sample", not "this writer never says it".

Input formats
-------------
- `.jsonl`: one JSON object per line, text in the `text` field
  (override with --field).
- plain text: posts separated by a line containing only `---`.

Usage
-----
    python3 corpus_stats.py posts.jsonl
    python3 corpus_stats.py posts.txt --terms "真的,結果,難怪"

Standard library only.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

TEXT_CHAR_RE = re.compile(r"[A-Za-z0-9\u4e00-\u9fff]")
WORD_RE = re.compile(r"[a-z][a-z']+")


def load_posts(path, field="text"):
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if str(path).endswith(".jsonl"):
        posts = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                posts.append(line)
                continue
            posts.append(str(obj.get(field, "")) if isinstance(obj, dict) else str(obj))
        return posts
    return [chunk.strip() for chunk in re.split(r"(?m)^---\s*$", raw)]


def is_text_bearing(post):
    return bool(TEXT_CHAR_RE.search(post or ""))


def length_bucket(post):
    lines = len([ln for ln in post.splitlines() if ln.strip()])
    if lines <= 1:
        return "1 line"
    if lines <= 3:
        return "2-3 lines"
    if lines <= 10:
        return "4-10 lines"
    return "11+ lines"


def ending_bucket(post):
    tail = post.rstrip()
    if not tail:
        return "empty"
    if tail.endswith(("...", "…", "‥")):
        return "trails off (...)"
    if tail.endswith(("?", "？")):
        return "question"
    if tail.endswith(("!", "！")):
        return "exclamation"
    if tail.endswith(("。", ".")):
        return "period"
    return "no closing mark"


def term_stats(posts, terms):
    """Posts containing each term, with the text-bearing denominator."""
    denom = len(posts)
    rows = []
    for term in terms:
        hits = sum(1 for p in posts if term in p)
        occurrences = sum(p.count(term) for p in posts)
        per100 = (hits / denom * 100) if denom else 0.0
        rows.append((term, hits, occurrences, per100))
    return rows


def top_words(posts, limit=15):
    counter = Counter()
    for post in posts:
        counter.update(set(WORD_RE.findall(post.lower())))
    return counter.most_common(limit)


def render(posts_all, terms):
    posts = [p for p in posts_all if is_text_bearing(p)]
    total = len(posts_all)
    bearing = len(posts)
    out = [
        "# Corpus stats",
        "",
        f"- Posts in sample: {total}",
        f"- Text-bearing posts: {bearing} ({(bearing / total * 100) if total else 0:.1f}%)",
        "- All rates below use text-bearing posts as the denominator.",
        "",
        "## Length distribution (shape, not average)",
        "",
    ]
    buckets = Counter(length_bucket(p) for p in posts)
    for label in ("1 line", "2-3 lines", "4-10 lines", "11+ lines"):
        n = buckets.get(label, 0)
        pct = (n / bearing * 100) if bearing else 0.0
        out.append(f"- {label}: {n} ({pct:.1f}%)")
    out += ["", "## Endings", ""]
    endings = Counter(ending_bucket(p) for p in posts)
    for label, n in endings.most_common():
        pct = (n / bearing * 100) if bearing else 0.0
        out.append(f"- {label}: {n} ({pct:.1f}%)")
    if terms:
        out += ["", "## Term frequency (with denominator)", ""]
        out.append("| Term | Posts containing | Occurrences | Per 100 text posts |")
        out.append("| --- | ---: | ---: | ---: |")
        for term, hits, occ, per100 in term_stats(posts, terms):
            out.append(f"| {term} | {hits}/{bearing} | {occ} | {per100:.1f} |")
        out.append("")
        out.append(
            "A count of 0 means the term is absent from this sample. "
            "It does not prove the writer never uses it."
        )
    words = top_words(posts)
    if words:
        out += ["", "## Most common Latin words (by post)", ""]
        for word, n in words:
            out.append(f"- {word}: {n}/{bearing} posts")
    out.append("")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="posts file (.jsonl or --- separated text)")
    parser.add_argument("--field", default="text", help="JSONL text field")
    parser.add_argument("--terms", default="", help="comma-separated terms to count")
    parser.add_argument("--out", help="write the report to this file")
    args = parser.parse_args(argv)

    posts = load_posts(args.path, args.field)
    if not posts:
        print("no posts found", file=sys.stderr)
        return 2
    terms = [t.strip() for t in args.terms.split(",") if t.strip()]
    report = render(posts, terms)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"report written to {args.out}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
