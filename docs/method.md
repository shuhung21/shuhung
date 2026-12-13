# Method

## Subtraction governance

Skill folders grow by addition because adding feels like progress.
Each new skill quietly overlaps an older one, triggers blur, and the
agent starts picking the wrong playbook. Nobody deletes anything,
because nothing records what a skill was meant to replace.

The subtraction rule fixes the record, not the taste:

1. Every skill declares `Replaces:`, `Removes:` or `Supersedes:` —
   the older prompt, rule or skill it makes unnecessary.
2. A skill with no declaration is a warning, not a crime. It asks
   the maintainer one question: what does this remove?
3. Overlap is measured on descriptions, because descriptions are
   what routing decisions read. Two skills whose descriptions
   overlap will compete for the same requests.
4. Length is a budget. A 635-line skill is not automatically wrong,
   but it must argue for its size against a stated limit.

Replaces: governing a skill folder by folder size, file count and
memory of what was added when.

## Three-pass corpus reading

Learning a writer's voice from their own posts fails in predictable
ways: counting photos as posts, averaging a bimodal length
distribution into a shape the writer never uses, and treating a
spoken catchphrase as a written habit without counting it.

Read the same corpus three times:

1. **First pass — logic.** What kinds of posts exist, what role the
   writer plays in each, and how each kind is shaped.
2. **Second pass — differences.** What the first pass missed:
   categories that behave differently, habits that appear in one
   category and vanish in another.
3. **Third pass — finer logic.** Endings, anchors, time direction,
   and the exact conditions under which a habit appears.

`corpus_stats.py` supplies the counts each pass needs, with the
denominator always attached: text-bearing posts, not raw posts;
length distribution, not average length; term frequency per 100
text posts, with 0 reported as absence from the sample.

Replaces: learning a voice from a handful of memorable posts and
sprinkling catchphrases by quota.

## When the model is wrong

When a draft built from these counts still does not sound like the
writer, do not edit the draft. Switch the model: reclassify the
post, reread that category, and rebuild. Small edits inside a wrong
model converge to polished text that belongs to nobody.
