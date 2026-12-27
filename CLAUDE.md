# casbin-query

Turns a Casbin model and policy into a SQLAlchemy `WHERE` condition, so that list endpoints return
only the rows a user may access. The maintainer speaks Korean. Code, comments and docs are in English.

## The one rule

`get_filter_for_user` must select exactly the rows for which `enforcer.enforce` returns `True`. If a
policy has no exact translation, raise `UnsupportedPolicyError`. Never guess: a row too many is a data
leak. A row for which `enforce` raises has no right answer. It must not appear because of the condition
that raises.

## Layout

- `src/casbin_query/_expr.py`: the expression tree (`And`, `Or`, `Not`, `Cond`) and its three-valued
  evaluation in Python.
- `src/casbin_query/_planner.py`: matcher + policy + request → expression. Knows nothing about SQL.
- `src/casbin_query/sqlalchemy.py`: which columns exist, which values compare, expression → SQL.
- `src/casbin_query/_batch.py`: `batch_enforce`. Uses the expression on Python objects.
- `src/casbin_query/_validate.py`: the planner without a request, visiting every branch.
- `src/casbin_query/fastapi.py`: one dependency factory.

A new ORM is a new module like `sqlalchemy.py`: a `Resource` subclass and a renderer. The planner should
not need to change.

## Decisions

- **Names follow PyCasbin only.** Getters are `get_..._for_user`, policy functions are `verb_policy`,
  and `batch_enforce` keeps its name. Arguments are in the order of `enforce`, with the model class in
  the place of the object.
- **Not in scope:** middleware and route decorators (fastapi-authz and casbin-fastapi-decorator exist),
  authentication, storing policies.
- **NOT is pushed down to the columns** when rendering, so that indexes work and each comparison
  handles NULL itself.
- **Relationships become `IN (SELECT ...)`, not `EXISTS`.** Under `OR`, PostgreSQL ran `EXISTS` once per
  row, and a count took about four times as long. Joins with extra conditions fall back to `EXISTS`.
- **Subqueries use `correlate(None)`**, so they still work when the caller joins the same table.
- **Values are checked against the column type** (`_Scalar.convert`), because databases equate `'5'`
  with `5`, and drivers round `1.5` for an integer column.
- `casbin` (1.x) and `pycasbin` (2.x) install the same module. The code must work with both.

## Work on it

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e . --group dev
pytest                          # SQLite
CASBIN_QUERY_POSTGRES_URL=postgresql+psycopg://user:password@localhost/scratch pytest
CASBIN_QUERY_ROUNDS=1000 pytest tests/test_same_answer.py
ruff check . && ruff format . && mypy
```

The PostgreSQL tests drop and create their tables. Use an empty database.

Every new condition needs an entry in `CONDITIONS` in `tests/test_same_answer.py`, which compares it
with Casbin. Cases where SQL and Python disagree go in `tests/test_edges.py`.

## Next

1. 0.1: publish on PyPI. First check Apache's trademark policy for the name.
2. 0.2: Django ORM (a prototype took about 40 lines), and React components fed by the same expression.
3. Later: MySQL (needs an answer for collations), `keyMatch2`, comparing two columns.
