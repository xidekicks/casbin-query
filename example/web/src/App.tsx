import { AuthorizerProvider, Can, useAuthorizer } from "casbin-query/react";
import { AuthorizerDevtools } from "casbin-query/react/devtools";
import { useState } from "react";
import { type Post, useBlog } from "./api";

const USERS = [
  { id: 1, name: "Ann" },
  { id: 2, name: "Bob" },
  { id: 3, name: "Guest" },
];

export function App() {
  const [userId, setUserId] = useState(1);
  const blog = useBlog(userId);
  return (
    <AuthorizerProvider conditions={blog?.conditions}>
      <main>
        <nav aria-label="Signed in as">
          {USERS.map(({ id, name }) => (
            <button
              type="button"
              key={id}
              aria-pressed={id === userId}
              onClick={() => setUserId(id)}
            >
              {name}
            </button>
          ))}
        </nav>
        <header>
          <h1>Posts</h1>
          <Can I="create" a="Post">
            <button type="button" className="primary">
              New post
            </button>
          </Can>
        </header>
        {blog && <PostList posts={blog.posts} />}
      </main>
      <AuthorizerDevtools />
    </AuthorizerProvider>
  );
}

function PostList({ posts }: { posts: Post[] }) {
  const { can } = useAuthorizer();
  const editable = posts.filter((post) => can("update", "Post", post));
  if (posts.length === 0) {
    return <p>There is nothing you can read.</p>;
  }
  return (
    <>
      <p>
        You can read {posts.length} and edit {editable.length}.
      </p>
      <ul>
        {posts.map((post) => (
          <li key={post.id}>
            <span>{post.title}</span>
            <small>{post.status}</small>
            <Can I="update" a="Post" this={post} fallback={<small>read only</small>}>
              <button type="button">Edit</button>
            </Can>
          </li>
        ))}
      </ul>
    </>
  );
}
