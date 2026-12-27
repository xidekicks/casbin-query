# Blog API

A list of posts where everyone sees something else. Published posts are for all members, drafts only
for their author, and archived posts for nobody.

From the root of the repository:

```sh
uv sync --all-packages --all-extras
uv run fastapi dev examples/blog-api/main.py
```

Then ask as Ann (1), Bob (2) or a guest (3):

```sh
curl -H 'X-User: 1' localhost:8000/posts
curl -H 'X-User: 1' localhost:8000/me/conditions
```
