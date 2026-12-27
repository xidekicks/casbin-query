# casbin-query

**Turn Casbin policies into SQLAlchemy filters. List only the rows a user can access.**

Casbin tells you if a user can read a row. This tells you *which* rows they can read.

```python
enforcer.enforce(user, post, "read")  # may this user read this post?

select(Post).where(get_filter_for_user(enforcer, user, Post, "read"))  # which posts?
```

| | |
|---|---|
| [packages/python](packages/python) | The Python package: SQLAlchemy filters and a FastAPI helper. **Start here.** |
| [examples/blog-api](examples/blog-api) | A small FastAPI app that uses it |

> **Status: alpha.** Not on PyPI yet. A TypeScript package with React components is planned.

## Develop

[mise](https://mise.jdx.dev) installs the tools and runs the tasks:

```sh
mise trust && mise install
mise run install
mise run check
mise run example
```

`mise tasks` lists them all. They are short [uv](https://docs.astral.sh/uv/) commands in
[mise.toml](mise.toml), so you can also run them by hand without mise.

## License

Apache-2.0. This is an independent project. It is not affiliated with or endorsed by the Apache
Software Foundation or the Casbin project.
