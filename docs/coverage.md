# Gateway coverage baseline

Use a disposable Python 3.12 environment with the locked development dependencies
and coverage 7.10.7. Run from the project root.

```sh
python -m coverage run --branch --source=app -m pytest -q
python -m coverage report --fail-under=87
```

The local macOS run returned 1,672 passing tests and 89% combined coverage
(2,354 statements, 232 missed and 584 branches with 46 partial).
This covers the default in-process gateway suite. Separate containers,
child processes and optional engines need their own acceptance checks.
Keep the coverage database outside version control. Changes to the receipt
decoder must retain duplicate field, nesting and finite-number checks.
