---
name: falsifiable
description: How falsifiable checks your work at the end of each turn, what its verdicts mean, and how to answer one. Use when a message starts with "falsifiable:", when you write or change tests, or when you finish a refactor.
---

# falsifiable

At the end of each turn, falsifiable runs the tests you touched twice: on the
code before your change, and on the code after it. A test proves your change
only if it **fails before** and **passes after**.

## Verdicts

| Verdict | Meaning | What to do |
|---|---|---|
| proven | A touched test fails without your change and passes with it | Nothing |
| proven (weak) | It fails before only because a name or snapshot is missing | Nothing; a behaviour test is stronger |
| not proven | Your tests pass with and without the change | Make a test fail on the old code, or explain why none can |
| breaks tests | A test that passed before fails now | Fix the code, or explain why the old expectation is wrong |
| tests failing | A test you added or edited fails | Make it pass |
| unverified | A test was skipped, weakened, deleted or excluded | Restore it, or explain to the person why it must change |
| no tests | Source changed and no test was touched | Usually fine; add a test when the change is a fix |
| couldn't check | falsifiable couldn't decide | Nothing is claimed; carry on |

falsifiable sends you back at most once per turn, never when your turn ends
with a question, and never for couldn't check.

## Writing tests that prove something

- Write the test first and watch it fail on the current code; then fix.
- Assert the behaviour the fix changes, not something that was already true.
- Don't edit an existing test's expected value to match new output unless the
  old expectation was wrong, and say so.

## Refactors

A refactor should keep every test green on both sides. Declare it, so green on
both reads as "behaviour kept" instead of "not proven":

```bash
falsifiable declare refactor "split parse() into tokenize() and build()"
```

The declaration is shown to the reviewer as your claim. Declaring after being
told "not proven" while adding new test cases doesn't change the verdict.
