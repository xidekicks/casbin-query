# casbin-query

**Turn Casbin policies into SQLAlchemy filters. List only the rows a user can access.**

Casbin tells you if a user can read a row. This tells you *which* rows they can read.

```python
from casbin_query.sqlalchemy import get_filter_for_user

enforcer.enforce(user, post, "read")  # may this user read this post?

select(Post).where(get_filter_for_user(enforcer, user, Post, "read"))  # which posts?
```

Pass the same arguments as to `enforce`, with your model in the place of the object. You get an
ordinary `WHERE` condition, so sorting, paging, counting and joins work as usual. Your Casbin model
and policy stay as they are.

> **Status: alpha.** Version 0.1 supports SQLAlchemy 2 and is tested on PostgreSQL and SQLite.
> It is not on PyPI yet.

## Why

`enforce` answers for one object. To build a list with it, you load rows and throw some away. Then
pages come out short, totals are wrong, and a big table is slow.

casbin-query computes everything that depends on the user and the policy first. What is left are
conditions on the row, and those become SQL:

```text
p, member, r.obj.author_id == r.sub.id,       read, allow
p, member, r.sub.id in r.obj.team.member_ids, read, allow
p, member, r.obj.locked == True,              read, deny
```

```sql
WHERE (post.author_id = 7
       OR post.team_id IN (SELECT team.id FROM team
                           WHERE team.id IN (SELECT team_id FROM team_member ... = 7)))
  AND (post.locked != true OR post.locked IS NULL)
```

## Install

```sh
uv add "casbin-query[sqlalchemy] @ git+https://github.com/xidekicks/casbin-query#subdirectory=packages/python"
```

It works with `pip install` too. Use `casbin-query[fastapi]` for the FastAPI helper. Python 3.11 or later.

## Use

The names follow PyCasbin, and every function takes its arguments in the order of `enforce`.

| Function | What it does |
|---|---|
| `casbin_query.sqlalchemy.get_filter_for_user` | The `WHERE` condition for the rows a user may access |
| `casbin_query.sqlalchemy.validate_policy` | Checks every rule against your models, for example at startup |
| `casbin_query.sqlalchemy.get_conditions_for_user` | What a user may do, as JSON for the browser |
| `casbin_query.batch_enforce` | Checks many loaded objects at once |
| `casbin_query.fastapi.get_filter_for_current_user` | The filter as a FastAPI dependency |

### Lists

```python
readable = get_filter_for_user(enforcer, user, Post, "read")

page = select(Post).where(readable).order_by(Post.id.desc()).limit(20)
total = select(func.count()).select_from(Post).where(readable)
```

It is only an expression, so it works with `AsyncSession`, SQLModel and `aliased(Post)` too.

If your model has a tenant or another request value, pass it where `enforce` takes it:

```python
get_filter_for_user(enforcer, "alice", "tenant1", Post, "read")  # r = sub, dom, obj, act
```

If the policy names objects by a string (`p, alice, /docs/1, read`), pass the column that holds it:

```python
get_filter_for_user(enforcer, "alice", Document.path, "read")
get_filter_for_user(enforcer, "alice", cast(Post.id, String), "read")
```

### Buttons on each row

```python
batch_enforce(enforcer, user, posts, "update")  # [True, False, True]
```

This reads the policy once for the whole list. `enforcer.batch_enforce` evaluates it again for each
object.

### Buttons in React

```python
get_conditions_for_user(enforcer, user, [Post, Comment], ["create", "update"])
```

If your API renames fields, pass the function that does it, such as `rename=to_camel` from
`pydantic.alias_generators`.

Send the result to the browser, where the
[npm package](https://github.com/xidekicks/casbin-query/tree/HEAD/packages/typescript) checks each
object with it.

### At startup

```python
validate_policy(enforcer, Post, Comment)
```

```text
UnsupportedPolicyError: the policy has problems:
  [member, r.obj.autor_id == r.sub.id, read] Post has no column 'autor_id'
```

### FastAPI

```python
Readable = Annotated[
    ColumnElement[bool],
    Depends(get_filter_for_current_user(enforcer, get_current_user, Post, "read")),
]


@app.get("/posts")
def list_posts(db: Database, readable: Readable):
    return db.scalars(select(Post).where(readable)).all()
```

See the [example](https://github.com/xidekicks/casbin-query/tree/HEAD/example) for a complete app. To guard whole routes,
use [fastapi-authz](https://github.com/pycasbin/fastapi-authz) or
[casbin-fastapi-decorator](https://pypi.org/project/casbin-fastapi-decorator/) next to this.

### Lists of related values

For `r.sub.id in r.obj.member_ids`, give the model an association proxy:

```python
class Team(Base):
    members: Mapped[list[User]] = relationship(secondary=team_member)
    member_ids = association_proxy("members", "id")
```

Casbin reads it as a list, and casbin-query turns it into a subquery.

## What is supported

- Models: ACL, RBAC with role inheritance, resource roles (`g2`), domains, ABAC, `eval(p.rule)`.
- Effects: allow-override, deny-override, allow-and-deny, priority.
- Conditions: `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`, `&&`, `||`, `!`, and `keyMatch`.
- To-one relationships of any depth (`r.obj.team.owner_id`), and to-many through association proxies.
- Any function whose arguments do not involve the object.

Everything else raises `UnsupportedPolicyError`: `regexMatch` and your own functions on the object,
comparing two columns, ordering text, column types that convert their values, several policy
definitions (`p2`, `m2`).

## Can I trust it?

The filter must give the answer that `enforce` gives. The tests build random policies for twelve
kinds of models, ask Casbin about every row, and compare. They run on both databases, and every
week against new releases.

Some things look equal in SQL but not in Python, and the filter follows Python:

- `'5'` never equals `5`, although a database may convert one to the other.
- `NULL` follows Python's rules for `None`. Where `enforce` would raise, such as for `None > 4` or
  the owner of a missing team, that condition grants nothing and does not lift a deny.

It relies on string comparison that respects case. **MySQL and case-insensitive collations are not
supported yet**: there, `Admin` and `admin` are equal.

## Speed

A list with four allow rules and one deny rule, two of them across relationships, on PostgreSQL 16
with 500,000 posts:

| | casbin-query | Written by hand |
|---|---|---|
| Page of 20 | 5.5 ms | 3.3 ms |
| Count | 137 ms | 133 ms |
| Filter and sort | 111 ms | 107 ms |

Building the condition takes 0.8 ms of that, or about 0.1 s with 10,000 policy rules. Checking 200
loaded posts takes 3 ms with `batch_enforce` and 86 ms with `enforce`.

## License

Apache-2.0. This is an independent project. It is not affiliated with or endorsed by the Apache
Software Foundation or the Casbin project.
