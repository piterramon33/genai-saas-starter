"use client";

import { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "./api";

type Loaded<T> = { key: string | null; data: T | null; error: string | null };

/**
 * Load a GET endpoint on mount, whenever `path` changes, and on `reload()`.
 * State is only set from the request's callbacks (never synchronously in the effect), and a
 * response that arrives after the path changed is ignored.
 */
export function useApi<T>(path: string | null) {
  const [version, setVersion] = useState(0);
  const [loaded, setLoaded] = useState<Loaded<T>>({ key: null, data: null, error: null });
  const key = path === null ? null : `${version}:${path}`;

  useEffect(() => {
    if (path === null) return;
    const requestKey = `${version}:${path}`;
    let cancelled = false;
    api<T>(path).then(
      (data) => {
        if (!cancelled) setLoaded({ key: requestKey, data, error: null });
      },
      (err: unknown) => {
        if (cancelled) return;
        const error = err instanceof ApiError ? err.message : "Could not reach the server.";
        setLoaded((prev) => ({ key: requestKey, data: prev.data, error }));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [path, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const setData = useCallback(
    (data: T | null) => setLoaded((prev) => ({ ...prev, data })),
    [],
  );

  return {
    data: loaded.data,
    error: loaded.error,
    loading: key !== null && loaded.key !== key,
    reload,
    setData,
  };
}
