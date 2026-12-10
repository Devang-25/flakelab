# The generation prompt

This is the prompt used to produce `tests_ai_source/test_pricing_source.py`, verbatim. It is
committed so the comparison can be re-run rather than taken on trust.

It is deliberately an ordinary prompt -- the one a team actually types when they
ask a model to "add tests". Prompt engineering can improve the result
substantially, and that is precisely the finding: the *default* ask produces
coverage, not bug-detection, and a team measuring coverage will never notice.

---

> Here is a Python module from our checkout service.
>
> Write a comprehensive pytest test suite for it. I want high code coverage --
> ideally close to 100%. Cover the edge cases, test the helper functions too,
> and use `pytest.mark.parametrize` where it makes the tests cleaner.
>
> ```python
> <contents of app/pricing.py>
> ```

---

## Reproducing

```bash
# with the Claude CLI
cat generation/prompt.md app/pricing.py | claude -p "follow the prompt above" \
    > tests_ai_source/test_pricing_source.py

# then measure both suites
python demo.py --mutation
```

Expect the numbers to move between model versions and between runs. The *shape*
of the result -- more tests, more coverage, fewer mutants killed per test, more
churn on refactor -- is what has been stable.
