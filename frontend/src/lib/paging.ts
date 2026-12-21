// Paged lists — every list Cradle's API returns comes a page at a time.
//
// DERIVED FROM docs/decisions/CRADLE-DECISIONS.md #78 and
// docs/guides/FRONTEND-CONFORMANCE.md (rule F12).
//
// A list endpoint takes `?limit=` and `?cursor=` and answers
// `{ items, next_cursor, total? }`; `next_cursor: null` means there is no more.
// Never read a list endpoint as an array and never stop at the first page
// without offering the next: a screen that does shows a silently short list.
// `usePagedList` follows the cursor for you — "Load more" calls `loadMore`.

import { useInfiniteQuery, type UseInfiniteQueryResult, type InfiniteData } from "@tanstack/react-query";
import { apiRequest } from "./api";
import { useAuth } from "../store/auth";

/** One page of a list endpoint. `total` is sent only where a screen shows a count. */
export interface Page<T> {
  items: T[];
  next_cursor: string | null;
  total?: number;
}

export type ListParams = Record<string, string | number | undefined | null>;

/** `path` with the list's parameters and the page's cursor in its query string. */
export function pagePath(path: string, params: ListParams = {}, cursor?: string | null): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries({ ...params, cursor })) {
    if (value !== undefined && value !== null && value !== "") query.set(name, String(value));
  }
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

export interface PagedList<T> {
  /** Every item of the pages loaded so far, in the server's order. */
  items: T[];
  /** How many there are in all, where the endpoint says. */
  total: number | undefined;
  hasMore: boolean;
  loadMore: () => void;
  query: UseInfiniteQueryResult<InfiniteData<Page<T>>>;
}

/**
 * A list endpoint, a page at a time. `key` identifies the list in the query
 * cache (include anything that changes it, such as a search); `params` are sent
 * with every page. Search is the caller's: debounce it, and pass it in `params`.
 */
export function usePagedList<T>(
  key: readonly unknown[],
  path: string,
  params: ListParams = {},
  options: { enabled?: boolean; refetchInterval?: number } = {},
): PagedList<T> {
  const token = useAuth((s) => s.token);
  const query = useInfiniteQuery({
    queryKey: [...key, params, token],
    queryFn: ({ pageParam }) => apiRequest<Page<T>>(pagePath(path, params, pageParam), {}, token),
    initialPageParam: null as string | null,
    getNextPageParam: (last: Page<T>) => last.next_cursor,
    enabled: !!token && (options.enabled ?? true),
    refetchInterval: options.refetchInterval,
  });
  const pages = query.data?.pages ?? [];
  return {
    items: pages.flatMap((p) => p.items),
    total: pages[0]?.total,
    hasMore: query.hasNextPage,
    loadMore: () => void query.fetchNextPage(),
    query,
  };
}
