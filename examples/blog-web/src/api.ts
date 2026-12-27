import type { Conditions } from "casbin-query";
import { useEffect, useState } from "react";

export interface Post {
  id: number;
  title: string;
  author_id: number;
  status: string;
}

export interface Blog {
  conditions: Conditions;
  posts: Post[];
}

async function ask<Answer>(path: string, userId: number): Promise<Answer> {
  const response = await fetch(path, { headers: { "X-User": String(userId) } });
  return response.json();
}

async function loadBlog(userId: number): Promise<Blog> {
  const [conditions, { posts }] = await Promise.all([
    ask<Conditions>("/me/conditions", userId),
    ask<{ posts: Post[] }>("/posts", userId),
  ]);
  return { conditions, posts };
}

export function useBlog(userId: number): Blog | undefined {
  const [blog, setBlog] = useState<Blog>();
  useEffect(() => {
    let isCurrent = true;
    setBlog(undefined);
    loadBlog(userId).then((loaded) => isCurrent && setBlog(loaded));
    return () => {
      isCurrent = false;
    };
  }, [userId]);
  return blog;
}
