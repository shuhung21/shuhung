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

Usage
-----
    python3 skill_audit.py path/to/skills [more/paths ...]
    python3 skill_audit.py path/to/skills --out report.md
    python3 skill_audit.py path/to/skills --json

Exit code is 1 when any ERROR is found (or any WARN with --strict),
so the audit can run in CI. Standard library only.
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


def render_markdown(skills, findings):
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
    args = parser.parse_args(argv)

    skills = [parse_skill(p) for p in find_skills(args.paths)]
    if not skills:
        print("no SKILL.md files found", file=sys.stderr)
        return 2
    findings = audit(skills, args.max_lines, args.overlap)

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
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        report = render_markdown(skills, findings)
        if args.out:
            Path(args.out).write_text(report, encoding="utf-8")
            print(f"report written to {args.out}")
        else:
            print(report)

    has_error = any(f[0] == "ERROR" for f in findings)
    has_warn = any(f[0] == "WARN" for f in findings)
    return 1 if has_error or (args.strict and has_warn) else 0


if __name__ == "__main__":
    sys.exit(main())
