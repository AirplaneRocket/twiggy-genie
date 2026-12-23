"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { logout, setToken } from "@/lib/api";

export function Wordmark() {
  return (
    <Link href="/" className="font-display text-xl font-extrabold tracking-tight">
      twiggy<span className="text-turmeric">.</span>
    </Link>
  );
}

export function AppHeader({ email }: { email?: string }) {
  const router = useRouter();
  async function signOut() {
    try {
      await logout();
    } catch {
      /* token may already be gone */
    }
    setToken(null);
    window.sessionStorage.clear();
    router.replace("/login");
  }
  return (
    <header className="flex items-center justify-between border-b border-steel-deep px-4 py-3 sm:px-6">
      <Wordmark />
      <nav className="flex items-center gap-4 text-sm">
        {email && <span className="hidden text-ink-soft sm:inline">{email}</span>}
        <Link href="/profile" className="hover:underline">
          Profile
        </Link>
        <button type="button" onClick={signOut} className="hover:underline">
          Sign out
        </button>
      </nav>
    </header>
  );
}
