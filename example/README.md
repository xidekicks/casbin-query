# Example

A blog where everyone sees something else. Published posts are for all members, drafts only for their
author, and archived posts for nobody. Members can edit their own posts.

- [api/main.py](api/main.py): the policy, and a FastAPI app that lists only what a user may read.
- [web/src/App.tsx](web/src/App.tsx): a React app that shows only the buttons a user may press.

From the root of the repository:

```sh
mise run example
```

Open <http://localhost:5173> and switch between Ann, Bob and a guest. The button in the corner explains
why each permission was given. Or ask the API as Ann:

```sh
curl -H 'X-User: 1' localhost:8000/posts
curl -H 'X-User: 1' localhost:8000/me/conditions
```
