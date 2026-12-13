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

- **ERROR** missing title or description
- **WARN** longer than 250 lines (`--max-lines`)
- **WARN** no `Replaces:` / `Removes:` / `Supersedes:` declaration
- **WARN** duplicate titles
- **WARN** description overlap with another skill (`--overlap`, Jaccard)

Run on 58 production skills (December 2026), it reported 0 errors and
64 warnings: 58 skills with no replacement declaration, 5 overlapping
description pairs, and one 635-line skill. That is the normal state of a
skill folder nobody governs.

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

12 tests, standard library only, Python 3.9+.

## 中文說明

這是一套給 AI agent skills 維護者用的小工具，核心原則是減法：
任何新增都要指名它取代或刪除了什麼。`skill_audit.py` 檢查
SKILL.md 集合的膨脹、重疊與缺漏；`corpus_stats.py` 用三遍閱讀法
的紀律統計寫作者語料，所有比率都附分母，長度看分佈不看平均，
查不到的詞只算「樣本裡沒有」，不算「他不會用」。

## License

MIT. See [LICENSE](LICENSE).
