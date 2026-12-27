# casbin-query

**Show or hide what a user may do, by the same Casbin policy as your server.**

```tsx
<Can I="update" a="Post" this={post}>
  <EditButton />
</Can>
```

The Python package [`casbin-query`](https://github.com/xidekicks/casbin-query/tree/HEAD/packages/python)
turns your policy into conditions for the current user. This package checks them in the browser, for
each object, without another request.

> **Status: alpha.** Not on npm yet.

## Use

Send the conditions from your server:

```python
@app.get("/me/conditions")
def get_my_conditions(user: CurrentUser):
    return get_conditions_for_user(enforcer, user, [Post, Comment], ["create", "update"])
```

Give them to your app:

```tsx
import { AuthorizerProvider } from "casbin-query/react";

<AuthorizerProvider conditions={conditions}>
  <App />
</AuthorizerProvider>
```

Show or hide with `<Can>`:

```tsx
import { Can } from "casbin-query/react";

<Can I="create" a="Post">
  <NewPostButton />
</Can>
<Can I="update" a="Post" this={post} fallback="read only">
  <EditButton />
</Can>
```

Or ask in code with `useAuthorizer`:

```tsx
import { useAuthorizer } from "casbin-query/react";

const { can, cannot } = useAuthorizer();

const editable = posts.filter((post) => can("update", "Post", post));
<button disabled={cannot("update", "Post", post)}>Edit</button>
```

### Why is my button missing?

Add the devtools next to your app:

```tsx
import { AuthorizerDevtools } from "casbin-query/react/devtools";

<AuthorizerProvider conditions={conditions}>
  <App />
  <AuthorizerDevtools />
</AuthorizerProvider>
```

A small panel lists every permission the page asked for, with the reason for each answer. It points out
mistakes, such as a field that the object does not have, or a condition that the server did not send.

Only development builds contain it. In production, and with a bundler that does not tell the two apart,
the component is empty.

### Without React

Use `createAuthorizer(conditions)` from `casbin-query`.

## Good to know

- **This hides buttons. It does not protect data.** Your server still has to check every request.
- With an object, the answer is about that object. Without one, `can("update", "Post")` asks whether
  there may be any post the user can update.
- Until the conditions or the object have loaded, the answer is no.
- Send every field that a rule reads. If one is missing, the answer is no.
- Fields have the same names as in your Python model. If your API renames them, tell
  `get_conditions_for_user` how, with `rename=to_camel` for example.
- Dates and decimals are compared exactly. Send them as text, the way FastAPI and Pydantic do.
- The browser gets the conditions of the current user only, never the whole policy.

## If you know CASL or Casbin.js

| CASL | Casbin.js | casbin-query |
|---|---|---|
| `AbilityProvider` | | `AuthorizerProvider` |
| `useAbility()` | `new Authorizer()` | `useAuthorizer()` |
| `ability.can("update", post)` | `await authorizer.can("update", "post1")` | `authorizer.can("update", "Post", post)` |
| `<Can I="update" this={post}>` | | `<Can I="update" a="Post" this={post}>` |

## License

Apache-2.0. This is an independent project. It is not affiliated with or endorsed by the Apache
Software Foundation or the Casbin project.
