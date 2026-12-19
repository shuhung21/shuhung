#!/usr/bin/env python3
"""Audit a collection of AI-agent skills (SKILL.md files) by subtraction.

The rule this tool enforces: every addition must name what it replaces.
A skill that cannot say what it removes is probably bloat.

Checks
------
ERROR  missing title (no `# heading` and no frontmatter `name:`)
ERROR  missing description (no paragraph after the title and no
       frontmatter `description:`)

Both title/description formats are read: a `# heading` followed by a
paragraph, or YAML frontmatter (`name:` / `description:`) at the top
of the file.

The description used for the overlap check comes from the first of
these sources that provides one:

1. frontmatter `description:` in SKILL.md
2. `description:` in a sibling `skill.yaml`
3. the first paragraph after the title

Trigger descriptions (sources 1-2) are what agent runtimes match on,
so they are compared first. Body paragraphs often open with shared
boilerplate, which made unrelated skills look like duplicates; the
body is only a fallback for collections with no trigger text at all.
WARN   file longer than --max-lines (default 250)
WARN   no `Replaces:` / `Removes:` / `Supersedes:` declaration
WARN   duplicate title across skills
WARN   description overlap with another skill (Jaccard >= --overlap)
WARN   description fell back to the body first paragraph (no
       frontmatter or skill.yaml trigger text to match on)
WARN   frontmatter description states no trigger conditions (no
       "use when / use for / when ..." wording, in English or
       Chinese; frontmatter is the format whose description field
       is the trigger, so the contract applies there. skill.yaml
       descriptions are platform capability summaries and are
       guarded by the source-downgrade ratchet instead)

Ratchet
-------
`--baseline FILE` records today's numbers (thresholds, error and
warning totals, per-skill counts, overlap pairs). `--ratchet FILE`
compares a later audit against that record and fails loudly when
the collection got worse: more errors or warnings, a skill whose
counts grew, a new overlap pair, a description source downgraded
(frontmatter -> skill.yaml -> body -> missing), or a threshold
loosened past the baseline (`--max-lines` raised, or `--overlap`
raised so fewer pairs flag). Improvements pass and are reported.
Counts are exact;
there is no tolerance. A missing or unreadable baseline is an
error (exit 2), never a silent pass. This replaces comparing two
audit reports by eye. Mechanism adapted from the ratchet in
addyosmani/agent-skills `constraint-driven-development` (MIT).

Usage
-----
    python3 skill_audit.py path/to/skills [more/paths ...]
    python3 skill_audit.py path/to/skills --out report.md
    python3 skill_audit.py path/to/skills --json
    python3 skill_audit.py path/to/skills --baseline baseline.json
    python3 skill_audit.py path/to/skills --ratchet baseline.json

Exit code is 1 when any ERROR is found (or any WARN with --strict,
or any ratchet violation), so the audit can run in CI. Standard
library only.
"""

import argparse
import json
import re
import sys
from pathlib import Path

STOPWORDS = {
    "the", "and", "for", "with", "when", "user", "use", "using", "used",
    "this", "that", "from", "into", "your", "you", "are", "will", "can",
    "should", "must", "not", "only", "any", "all", "each", "other",
    "skill", "skills", "agent", "help", "helps",
}

REPLACES_RE = re.compile(
    r"^\s*(?:[-*]\s*)?(Replaces|Removes|Supersedes|取代|移除|廢止)\s*[:：]",
    re.IGNORECASE | re.MULTILINE,
)
WORD_RE = re.compile(r"[a-z0-9]+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")

# Trigger wording: a description that says when the skill applies,
# not only what it does. English and Chinese forms both count.
TRIGGER_RE = re.compile(
    r"\buse\s+(when|whenever|for|this)\b|\bwhen(ever)?\b|\btrigger"
    r"|\binvoke\b|\bactivate\b"
    r"|觸發|啟動|適用|使用時|用於|只在|明講|當[^，。；]{0,20}時",
    re.IGNORECASE,
)

# Rank of each description source; a lower rank is a downgrade.
SOURCE_RANK = {"": 0, "body": 1, "skill.yaml": 2, "frontmatter": 3}


def tokenize(text):
    """Latin words (len >= 3, no stopwords) plus CJK bigrams."""
    tokens = set()
    for word in WORD_RE.findall(text.lower()):
        if len(word) >= 3 and word not in STOPWORDS:
            tokens.add(word)
    for run in CJK_RE.findall(text):
        for i in range(len(run) - 1):
            tokens.add(run[i : i + 2])
    return tokens


def parse_frontmatter(lines):
    """Return {name, description} from a leading YAML frontmatter block.

    Only the two keys the audit needs are read; values may be quoted or
    folded across indented continuation lines. Returns {} when there is
    no complete block, so a stray leading `---` never hides the body.
    """
    if not lines or lines[0].strip() != "---":
        return {}
    fields = {}
    current = None
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        match = re.match(r"^(name|description)\s*:\s*(.*)$", line)
        if match:
            current = match.group(1)
            fields[current] = match.group(2).strip().strip("'\"")
        elif current and line[:1] in (" ", "\t") and line.strip():
            fields[current] = (fields[current] + " " + line.strip()).strip()
        elif line.strip():
            current = None
    return {}


def parse_skill_yaml(skill_path):
    """Return the `description:` from a sibling skill.yaml, or "".

    Same deliberately small subset as the frontmatter parser: a
    top-level `description:` key, optionally quoted or folded across
    indented continuation lines. No YAML library, no surprises.
    """
    yaml_path = skill_path.parent / "skill.yaml"
    if not yaml_path.is_file():
        return ""
    try:
        lines = yaml_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    value = None
    for line in lines:
        match = re.match(r"^description\s*:\s*(.*)$", line)
        if match:
            value = match.group(1).strip().strip("'\"")
        elif value is not None and line[:1] in (" ", "\t") and line.strip():
            value = (value + " " + line.strip()).strip()
        elif line.strip():
            if value is not None:
                break
    return value or ""


def parse_skill(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    frontmatter = parse_frontmatter(lines)
    title = ""
    description_lines = []
    seen_title = False
    for line in lines:
        stripped = line.strip()
        if not seen_title:
            if stripped.startswith("# "):
                title = stripped[2:].strip()
                seen_title = True
            continue
        if not stripped:
            if description_lines:
                break
            continue
        if stripped.startswith("#"):
            # Section headings before the first text block are skipped:
            # many real skills go title -> section -> bullets.
            if description_lines:
                break
            continue
        description_lines.append(re.sub(r"^[-*]\s+", "", stripped))
    description = " ".join(description_lines).strip()
    description_source = "body" if description else ""
    yaml_description = parse_skill_yaml(path)
    if yaml_description:
        description = yaml_description
        description_source = "skill.yaml"
    if frontmatter.get("description"):
        description = frontmatter["description"]
        description_source = "frontmatter"
    if not title:
        title = frontmatter.get("name", "")
    return {
        "path": str(path),
        "name": path.parent.name,
        "title": title,
        "description": description,
        "description_source": description_source,
        "lines": len(lines),
        "tokens": tokenize(title + " " + description),
        "declares_replacement": bool(REPLACES_RE.search(text)),
    }


def find_skills(roots):
    found = []
    for root in roots:
        root = Path(root)
        if root.is_file() and root.name == "SKILL.md":
            found.append(root)
        elif root.is_dir():
            found.extend(sorted(root.rglob("SKILL.md")))
        else:
            print(f"warning: skipping {root} (not found)", file=sys.stderr)
    return found


def audit(skills, max_lines=250, overlap_threshold=0.35):
    findings = []  # (level, skill_name, message)
    titles = {}
    for s in skills:
        if not s["title"]:
            findings.append(
                ("ERROR", s["name"], "missing title (no `# heading` or frontmatter `name:`)")
            )
        elif s["title"] in titles:
            findings.append(
                ("WARN", s["name"], f"duplicate title also used by {titles[s['title']]}")
            )
        else:
            titles[s["title"]] = s["name"]
        if not s["description"]:
            findings.append(
                (
                    "ERROR",
                    s["name"],
                    "missing description (no frontmatter or skill.yaml `description:`, no paragraph after title)",
                )
            )
        if s["description"] and s["description_source"] == "body":
            findings.append(
                (
                    "WARN",
                    s["name"],
                    "description fell back to body first paragraph; "
                    "add a frontmatter or skill.yaml trigger description",
                )
            )
        if (
            s["description"]
            and s["description_source"] == "frontmatter"
            and not TRIGGER_RE.search(s["description"])
        ):
            findings.append(
                (
                    "WARN",
                    s["name"],
                    "description states no trigger conditions; "
                    "say when this skill applies (use when / use for ...)",
                )
            )
        if s["lines"] > max_lines:
            findings.append(
                ("WARN", s["name"], f"{s['lines']} lines (limit {max_lines}); split or cut")
            )
        if not s["declares_replacement"]:
            findings.append(
                (
                    "WARN",
                    s["name"],
                    "no Replaces:/Removes: declaration; name what this skill removes",
                )
            )
    for i, a in enumerate(skills):
        for b in skills[i + 1 :]:
            if not a["tokens"] or not b["tokens"]:
                continue
            jaccard = len(a["tokens"] & b["tokens"]) / len(a["tokens"] | b["tokens"])
            if jaccard >= overlap_threshold:
                findings.append(
                    (
                        "WARN",
                        f"{a['name']} + {b['name']}",
                        f"description overlap {jaccard:.2f}; merge, or sharpen triggers",
                    )
                )
    return findings


def _counts_by_skill(skills, findings):
    counts = {
        s["name"]: {
            "lines": s["lines"],
            "errors": 0,
            "warnings": 0,
            "description_source": s["description_source"],
        }
        for s in skills
    }
    pairs = []
    for level, name, message in findings:
        if " + " in name and "overlap" in message:
            pairs.append(name)
            continue
        if name in counts:
            counts[name]["errors" if level == "ERROR" else "warnings"] += 1
    return counts, sorted(pairs)


def build_baseline(skills, findings, max_lines=250, overlap_threshold=0.35):
    """Snapshot today's audit numbers for a later ratchet comparison."""
    counts, pairs = _counts_by_skill(skills, findings)
    return {
        "version": 1,
        "thresholds": {"max_lines": max_lines, "overlap": overlap_threshold},
        "totals": {
            "skills": len(skills),
            "errors": sum(1 for f in findings if f[0] == "ERROR"),
            "warnings": sum(1 for f in findings if f[0] == "WARN"),
        },
        "skills": counts,
        "overlap_pairs": pairs,
    }


def compare_ratchet(baseline, skills, findings, max_lines=250, overlap_threshold=0.35):
    """Return (violations, improvements) of this audit vs a baseline.

    Worse means: a threshold loosened past the baseline, error or
    warning totals grew, one skill's counts grew, a new overlap
    pair appeared, or a skill's description source was downgraded
    (frontmatter -> skill.yaml -> body -> missing). The source
    check guards the blind spot where removing a frontmatter
    description silently falls back to body text and every count
    stays the same. Baselines written before sources were recorded
    skip this check. Anything else is an improvement or neutral.
    """
    violations = []
    improvements = []
    base_thresholds = baseline.get("thresholds", {})
    base_max = base_thresholds.get("max_lines", 250)
    base_overlap = base_thresholds.get("overlap", 0.35)
    if max_lines > base_max:
        violations.append(
            f"max-lines loosened: baseline {base_max} -> {max_lines}; "
            "tightening is silent, loosening must be loud"
        )
    if overlap_threshold > base_overlap:
        violations.append(
            f"overlap threshold loosened: baseline {base_overlap} -> {overlap_threshold}; "
            "a higher threshold flags fewer pairs"
        )
    current = build_baseline(skills, findings, max_lines, overlap_threshold)
    base_totals = baseline.get("totals", {})
    for key in ("errors", "warnings"):
        before = base_totals.get(key, 0)
        after = current["totals"][key]
        if after > before:
            violations.append(f"{key} increased: baseline {before} -> {after}")
        elif after < before:
            improvements.append(f"{key} decreased: baseline {before} -> {after}")
    base_skills = baseline.get("skills", {})
    for name, now in sorted(current["skills"].items()):
        before = base_skills.get(name)
        if before is None:
            if now["errors"] or now["warnings"]:
                violations.append(
                    f"new skill `{name}` arrives with {now['errors']} errors "
                    f"and {now['warnings']} warnings"
                )
            continue
        for key in ("errors", "warnings"):
            if now[key] > before.get(key, 0):
                violations.append(
                    f"`{name}` {key} increased: baseline {before.get(key, 0)} -> {now[key]}"
                )
        before_source = before.get("description_source")
        if before_source is not None:
            before_rank = SOURCE_RANK.get(before_source, 0)
            now_rank = SOURCE_RANK.get(now.get("description_source", ""), 0)
            if now_rank < before_rank:
                violations.append(
                    f"`{name}` description source downgraded: "
                    f"baseline {before_source or 'missing'} -> "
                    f"{now.get('description_source') or 'missing'}"
                )
            elif now_rank > before_rank:
                improvements.append(
                    f"`{name}` description source upgraded: "
                    f"baseline {before_source or 'missing'} -> "
                    f"{now.get('description_source') or 'missing'}"
                )
    new_pairs = sorted(set(current["overlap_pairs"]) - set(baseline.get("overlap_pairs", [])))
    for pair in new_pairs:
        violations.append(f"new overlap pair: {pair}")
    gone_pairs = sorted(set(baseline.get("overlap_pairs", [])) - set(current["overlap_pairs"]))
    for pair in gone_pairs:
        improvements.append(f"overlap pair resolved: {pair}")
    return violations, improvements


def render_markdown(skills, findings, ratchet=None):
    errors = [f for f in findings if f[0] == "ERROR"]
    warns = [f for f in findings if f[0] == "WARN"]
    out = [
        "# Skill audit",
        "",
        f"- Skills audited: {len(skills)}",
        f"- Errors: {len(errors)}",
        f"- Warnings: {len(warns)}",
        "",
        "| Skill | Lines | Declares replacement |",
        "| --- | ---: | --- |",
    ]
    for s in skills:
        out.append(
            f"| {s['name']} | {s['lines']} | {'yes' if s['declares_replacement'] else 'no'} |"
        )
    out.append("")
    if findings:
        out.append("## Findings")
        out.append("")
        for level, name, message in findings:
            out.append(f"- **{level}** `{name}`: {message}")
    else:
        out.append("No findings. Every skill names what it replaces.")
    if ratchet is not None:
        violations, improvements = ratchet
        out.append("")
        out.append("## Ratchet")
        out.append("")
        if violations:
            out.append("**FAIL** — the collection got worse than the baseline:")
            out.append("")
            for v in violations:
                out.append(f"- {v}")
        else:
            out.append("**PASS** — no worse than the baseline.")
        if improvements:
            out.append("")
            out.append("Improvements since the baseline:")
            out.append("")
            for i in improvements:
                out.append(f"- {i}")
    out.append("")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", help="skill folders or SKILL.md files")
    parser.add_argument("--max-lines", type=int, default=250)
    parser.add_argument("--overlap", type=float, default=0.35)
    parser.add_argument("--out", help="write the Markdown report to this file")
    parser.add_argument("--json", action="store_true", help="print JSON instead")
    parser.add_argument("--strict", action="store_true", help="fail on warnings too")
    parser.add_argument(
        "--baseline",
        metavar="FILE",
        help="write today's audit numbers to FILE as a ratchet baseline",
    )
    parser.add_argument(
        "--ratchet",
        metavar="FILE",
        help="fail if this audit is worse than the baseline in FILE",
    )
    args = parser.parse_args(argv)

    skills = [parse_skill(p) for p in find_skills(args.paths)]
    if not skills:
        print("no SKILL.md files found", file=sys.stderr)
        return 2
    findings = audit(skills, args.max_lines, args.overlap)

    ratchet = None
    if args.ratchet:
        try:
            baseline = json.loads(Path(args.ratchet).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"ratchet baseline unreadable: {exc}", file=sys.stderr)
            return 2
        ratchet = compare_ratchet(
            baseline, skills, findings, args.max_lines, args.overlap
        )

    if args.baseline:
        if ratchet is not None and ratchet[0]:
            print(
                "baseline not updated: ratchet failed, keeping the old baseline",
                file=sys.stderr,
            )
        else:
            payload = build_baseline(skills, findings, args.max_lines, args.overlap)
            try:
                Path(args.baseline).write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            except OSError as exc:
                print(f"baseline unwritable: {exc}", file=sys.stderr)
                return 2
            print(f"baseline written to {args.baseline}", file=sys.stderr)

    if args.json:
        payload = {
            "skills": [
                {k: v for k, v in s.items() if k != "tokens"} for s in skills
            ],
            "findings": [
                {"level": lv, "skill": name, "message": msg}
                for lv, name, msg in findings
            ],
        }
        if ratchet is not None:
            payload["ratchet"] = {
                "violations": ratchet[0],
                "improvements": ratchet[1],
                "passed": not ratchet[0],
            }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        report = render_markdown(skills, findings, ratchet)
        if args.out:
            Path(args.out).write_text(report, encoding="utf-8")
            print(f"report written to {args.out}")
        else:
            print(report)

    has_error = any(f[0] == "ERROR" for f in findings)
    has_warn = any(f[0] == "WARN" for f in findings)
    ratchet_failed = ratchet is not None and bool(ratchet[0])
    return 1 if has_error or ratchet_failed or (args.strict and has_warn) else 0


if __name__ == "__main__":
    sys.exit(main())
