# casbin-query

**One Casbin policy for your lists and your buttons.**

Casbin tells you if a user can read a row. This tells you *which* rows they can read.

```python
enforcer.enforce(user, post, "read")  # may this user read this post?

select(Post).where(get_filter_for_user(enforcer, user, Post, "read"))  # which posts?
```

And in React, for each of them:

```tsx
<Can I="update" a="Post" this={post}>
  <EditButton />
</Can>
```

| | |
|---|---|
| [packages/python](packages/python) | SQLAlchemy filters and a FastAPI helper. **Start here.** |
| [packages/typescript](packages/typescript) | React components for the same policy |
| [examples/blog-api](examples/blog-api), [blog-web](examples/blog-web) | A small app that uses both |

> **Status: alpha.** Not on PyPI or npm yet.

## Develop

[mise](https://mise.jdx.dev) installs the tools and runs the tasks:

```sh
mise trust && mise install
mise run install
mise run check
mise run example
```

`mise tasks` lists them all. They are short [uv](https://docs.astral.sh/uv/) and
[pnpm](https://pnpm.io) commands in [mise.toml](mise.toml), so you can also run them by hand.

## License

Apache-2.0. This is an independent project. It is not affiliated with or endorsed by the Apache
Software Foundation or the Casbin project.
