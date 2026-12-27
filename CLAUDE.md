# casbin-query

Turns a Casbin model and policy into a SQLAlchemy `WHERE` condition, so that list endpoints return
only the rows a user may access. The maintainer speaks Korean. Code, comments and docs are in English.

## The one rule

`get_filter_for_user` must select exactly the rows for which `enforcer.enforce` returns `True`. If a
policy has no exact translation, raise `UnsupportedPolicyError`. Never guess: a row too many is a data
leak. A row for which `enforce` raises has no right answer. It must not appear because of the condition
that raises.

## Layout

One folder is one package.

- `packages/python`: the PyPI package `casbin-query`.
- `packages/typescript`: the npm package `casbin-query`. `src/evaluate.ts` mirrors
  `_evaluate.py`, and `src/devtools/` explains its answers.
- `example/api`, `example/web`: the one app that shows how to use both. Extend it, do not add another.
- `apps/`: only for things we deploy, such as a documentation site.

A framework is a module inside its language, so both sides read the same: `casbin_query.fastapi` in
Python, `casbin-query/react` in TypeScript.

Inside `packages/python/src/casbin_query/`:

- `_expression.py`: `Condition`, `And`, `Or`. `negate` flips operators, so there is no `Not`.
- `_evaluate.py`: answers an expression for one Python object: yes, no, or unknown.
- `_matcher.py`: matcher + names -> expression about the row. Knows nothing about SQL.
- `_roles.py`: `g(...)` when one of its arguments belongs to the row.
- `_policy.py`: reads the enforcer and combines its rules by the policy effect.
- `_serialize.py`: expression -> JSON for the browser.
- `_validate.py`: the matcher with every request value unknown, visiting every branch.
- `sqlalchemy/_rows.py`: which attributes a model has. `_column_types.py`: which values compare.
  `_render.py`: expression -> SQL.

A new ORM is a new folder like `sqlalchemy/`. The rest should not need to change.

## Style

- **No comments.** If code needs one, rename, split a function, or write a test whose name says it.
  Reasons that code cannot show go under "Decisions" here.
- Docstrings only on public modules and functions, because editors show them to users.
- **Names follow PEP 8**, and ruff's `N` rules check them. Beyond PEP 8: functions start with a verb,
  and only functions that return a `bool` start with `is_`, `has_` or `needs_`. `all_of` and `any_of`
  are named after the built-ins, and the effects (`_allow_override`) after Casbin's own terms.
- Operators are written as they look (`"=="`, `"not in"`), and `match` replaces chains of `if`.

## Decisions

- **Names follow Casbin, as each language knows it.** Python follows PyCasbin: getters are
  `get_..._for_user`, policy functions are `verb_policy`, and `batch_enforce` keeps its name. Arguments
  are in the order of `enforce`, with the model class in the place of the object. TypeScript follows
  Casbin.js: `Authorizer`, `can`, `cannot`. Not `Enforcer`, because a browser enforces nothing.
- **Not in scope:** middleware and route decorators (fastapi-authz and casbin-fastapi-decorator exist),
  authentication, storing policies.
- **There is no NOT in an expression.** Each comparison has an opposite, so indexes work and each one
  handles NULL itself. Unknown stays unknown when it is negated.
- **Relationships become `IN (SELECT ...)`, not `EXISTS`.** Under `OR`, PostgreSQL ran `EXISTS` once per
  row, and a count took about four times as long. Joins with extra conditions fall back to `EXISTS`.
- **`~func.coalesce(found, false())`** for `not in` on a list: `NOT IN` alone is NULL if the subquery
  returns a NULL.
- **Prefixes use `substr`, not `LIKE`.** `LIKE` ignores case on some databases.
- **Types that convert values are refused.** A lower-casing type makes `'A'` and `'a'` equal in SQL only.
- **Subqueries use `correlate(None)`**, so they still work when the caller joins the same table.
- **Values are checked against the column type** (`_column_types.py`), because databases equate `'5'`
  with `5`, and drivers round `1.5` for an integer column.
- **One repository for both languages**, because the server and the browser must read the same rules the
  same way, and one pull request can change and test both.
- **mise installs the tools and runs the tasks, for every language.** No Turborepo: it pays off with many
  packages and slow builds, and its support for uv is experimental. mise's own monorepo mode is
  experimental too, so tasks are plain entries in the root `mise.toml`. They stay short, so that the
  repository also works without mise.
- **The browser gets one user's conditions, never the policy.** PyCasbin's own
  `casbin_js_get_permission_for_user` sends every rule to everyone.
- **Dates and decimals are marked in the JSON** (`{"moment": ...}`, `{"decimal": ...}`), because JSON has
  neither. The browser compares them as integers. Integers over 2^53 are refused.
- **Field names are never guessed.** They match, or the server renames them with `rename`.
- **Mistakes show in the devtools, not in the console.** `package.json` exports them for the
  `development` condition only, and an empty component by default. The panel lives in a shadow root, so
  that styles do not leak in or out.
- `casbin` (1.x) and `pycasbin` (2.x) install the same module. The code must work with both.

## Work on it

```sh
mise run install
mise run check                  # lint and test, before every push
mise run format
mise run example
```

`mise run cases` writes `packages/typescript/tests/cases.json`: random policies with the answers of the
database. The TypeScript tests must give the same answers. Run it after a change to the expressions or
to the test data.

Python dependencies are in the `pyproject.toml` files, versions in `uv.lock`. Useful by hand:

```sh
uv add --package casbin-query some-library
CASBIN_QUERY_POSTGRES_URL=postgresql+psycopg://user:password@localhost/scratch uv run pytest
CASBIN_QUERY_ROUNDS=1000 uv run pytest packages/python/tests/test_same_answer.py
```

The PostgreSQL tests drop and create their tables. Use an empty database.

Every new condition needs an entry in `CONDITIONS` in `packages/python/tests/test_same_answer.py`, which compares it
with Casbin. Cases where SQL and Python disagree go in `packages/python/tests/test_edges.py`.

## Next

1. 0.1: publish on PyPI and npm. First check Apache's trademark policy for the name.
2. 0.2: Django ORM (a prototype took about 40 lines).
3. Later: MySQL (needs an answer for collations), `keyMatch2`, comparing two columns.
