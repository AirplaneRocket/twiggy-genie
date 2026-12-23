"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, getToken, me, User } from "./api";

/**
 * Load the signed-in user. Only a missing or rejected token (401) sends them to /login;
 * a network error keeps them signed in and reports `offline` so the page can offer a retry.
 */
export function useUser() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [offline, setOffline] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    let live = true;
    me()
      .then((u) => {
        if (!live) return;
        setUser(u);
        setOffline(false);
      })
      .catch((e) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setOffline(true);
      });
    return () => {
      live = false;
    };
  }, [router, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { user, setUser, offline, retry };
}

export function OfflineNotice({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 px-4 text-center">
      <p className="font-display text-2xl font-bold">Can&apos;t reach Twiggy right now</p>
      <p className="text-ink-soft">You&apos;re still signed in. Check your connection and try again.</p>
      <button type="button" onClick={onRetry} className="rounded-xl bg-turmeric px-5 py-2 font-semibold">
        Try again
      </button>
    </div>
  );
}
