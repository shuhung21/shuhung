# Subtract — AI agent skill governance by subtraction

Two small, dependency-free tools for people who maintain AI-agent skills
(`SKILL.md` files) and keep watching the folder grow.

The rule behind both tools: **every addition must name what it replaces.**
A skill that cannot say what it removes is probably bloat. A voice claim
that cannot show its denominator is probably a vibe.

## Tools

### `skill_audit.py` — audit a skill collection

```bash
python3 skill_audit.py path/to/skills
python3 skill_audit.py path/to/skills --out report.md
python3 skill_audit.py path/to/skills --strict   # fail CI on warnings too
```

Checks:

- **ERROR** missing title or description (a `# heading` plus paragraph,
  or YAML frontmatter `name:` / `description:`). The description used
  for the overlap check comes from the first available source:
  frontmatter `description:`, then `description:` in a sibling
  `skill.yaml`, then the first paragraph after the title. Trigger
  descriptions are what runtimes match on; body paragraphs often open
  with shared boilerplate that makes unrelated skills look alike, so
  the body is only a fallback
- **WARN** longer than 250 lines (`--max-lines`)
- **WARN** no `Replaces:` / `Removes:` / `Supersedes:` declaration
- **WARN** duplicate titles
- **WARN** description overlap with another skill (`--overlap`, Jaccard)
- **WARN** description fell back to the body first paragraph (no
  frontmatter or skill.yaml trigger text to match on)
- **WARN** frontmatter description states no trigger conditions
  (no "use when / use for / when ..." wording; frontmatter is the
  format whose description field is the trigger)

Run on 58 production skills (December 2026), it reported 0 errors and
64 warnings: 58 skills with no replacement declaration, 5 overlapping
description pairs, and one 635-line skill. That is the normal state of a
skill folder nobody governs.

### Why these thresholds

A threshold without a rationale gets deleted, so here are the
measurements behind the defaults (December 2026, 59 production
skills, 1,711 pairs):

- **Overlap 0.35.** Comparing trigger descriptions, the highest
  non-duplicate pair scored 0.137; true duplicates (the same skill
  under two names) score 1.00. The default 0.35 sits inside that
  gap: far above anything merely adjacent, far below an actual
  duplicate. Comparing body paragraphs instead breaks the gap —
  shared boilerplate pushed unrelated pairs to 0.59 — which is why
  the description source priority above exists.
- **250 lines.** Skill lengths in the same corpus: median 79 lines,
  p95 at 204. 250 is roughly 3.2x the median and above the p95, so
  it flags only the genuinely bloated tail, not normal variation.

Both numbers are flags, not verdicts: `--overlap` and `--max-lines`
exist so a collection can re-derive them from its own distribution.

### Ratchet: refuse to get worse

One audit is a snapshot; governance is the comparison. Record
today's numbers once, then let later audits fail loudly if the
collection regresses:

```bash
python3 skill_audit.py path/to/skills --baseline baseline.json
python3 skill_audit.py path/to/skills --ratchet baseline.json
```

The ratchet fails (exit 1) when errors or warnings increase, when
one skill's counts grow, when a new overlap pair appears, when a
skill's description source is downgraded (frontmatter → skill.yaml
→ body → missing; this guards the blind spot where removing a
frontmatter description silently falls back to body text and every
count stays the same), or when
a threshold is loosened past the baseline — `--max-lines` raised,
or `--overlap` raised so fewer pairs flag. Improvements pass and
are listed; recording a new baseline after an improvement is how
the bar tightens. Counts are exact, with no tolerance, and an
unreadable baseline is an error (exit 2), never a silent pass.
This replaces comparing two audit reports by eye. The mechanism is
adapted from the ratchet in `constraint-driven-development` in
addyosmani/agent-skills (MIT).

Try the bundled example, which contains one clean skill and one that
overlaps it:

```bash
python3 skill_audit.py examples/skills
```

### `corpus_stats.py` — learn a voice from a writer's own posts

```bash
python3 corpus_stats.py posts.jsonl
python3 corpus_stats.py posts.txt --terms "really,result,finally"
```

Built for three-pass reading: first pass for logic, second for
differences and what the first pass missed, third for finer logic.
The report enforces three guardrails:

1. The text-bearing count is printed beside every sample size.
2. Length is reported as a distribution, never an average.
3. A term count of 0 is reported as absence from the sample,
   never as proof the writer does not use it.

Input: `.jsonl` with a `text` field, or plain text with posts
separated by a line containing only `---`.

## Method

The thinking behind the tools — subtraction governance and three-pass
corpus reading — is documented in [docs/method.md](docs/method.md).

## Tests

```bash
python3 -m unittest discover -s tests
```

36 tests, standard library only, Python 3.9+. The overlap check is
covered by gate fixtures: identical descriptions must flag, disjoint
descriptions must pass, and two skills sharing body boilerplate but
not trigger text must pass — a check never seen to fail on a
deliberate violation is decoration. The ratchet has the same
treatment: same numbers pass, a new warning fails, a loosened
threshold fails even when the numbers look unchanged, and an
improvement passes. The trigger contract is covered the same way:
removing a frontmatter description so the audit falls back to body
text must warn and must fail the ratchet as a source downgrade,
while a frontmatter description stating its trigger conditions
passes clean.

## 中文說明

這是一套給 AI agent skills 維護者用的小工具，核心原則是減法：
任何新增都要指名它取代或刪除了什麼。`skill_audit.py` 檢查
SKILL.md 集合的膨脹、重疊與缺漏，並可用 `--baseline`／`--ratchet`
把今天的掃描數字存成基準，之後結果變差或門檻被調鬆就直接報錯，
取代人工比對兩份報告；`corpus_stats.py` 用三遍閱讀法
的紀律統計寫作者語料，所有比率都附分母，長度看分佈不看平均，
查不到的詞只算「樣本裡沒有」，不算「他不會用」。

## License

MIT. See [LICENSE](LICENSE).
