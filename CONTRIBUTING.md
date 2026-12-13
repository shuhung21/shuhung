# Contributing

Issues and pull requests are welcome.

One house rule, the same rule the tools enforce: **every addition
must name what it replaces.** In your pull request description,
write one line:

```
Replaces: <the behavior, file or workaround this change removes>
```

If a change replaces nothing, say so and argue for the addition.
Pure additions are sometimes right; they just have to argue.

Run the tests before submitting:

```bash
python3 -m unittest discover -s tests
```

Standard library only. New dependencies need the same argument as
new features: what do they remove?
