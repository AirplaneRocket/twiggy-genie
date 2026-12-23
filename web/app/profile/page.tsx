"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { ProfileForm } from "@/components/ProfileForm";
import { Profile, saveProfile } from "@/lib/api";
import { OfflineNotice, useUser } from "@/lib/useUser";

export default function ProfilePage() {
  const { user, setUser, offline, retry } = useUser();
  const [edited, setProfile] = useState<Profile | null>(null);
  const profile = edited ?? (user ? { ...user.profile, address_line: user.profile.address_line ?? "" } : null);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!profile || !user) return;
    setBusy(true);
    setStatus(null);
    try {
      // Coordinates follow the city; the server sets them from the city centre.
      const { lat: _lat, lng: _lng, ...rest } = profile;
      void _lat;
      void _lng;
      const saved = await saveProfile({ ...rest, address_line: rest.address_line || null });
      setUser({ ...user, profile: saved });
      setStatus({ ok: true, text: "Profile saved. Genie uses it from your next message." });
    } catch (e) {
      setStatus({ ok: false, text: e instanceof Error ? e.message : "Couldn't save your profile." });
    } finally {
      setBusy(false);
    }
  }

  if (offline) return <OfflineNotice onRetry={retry} />;
  return (
    <div className="flex min-h-screen flex-col">
      <AppHeader email={user?.email} />
      <main className="mx-auto w-full max-w-xl px-4 py-10">
        <h1 className="font-display text-3xl font-extrabold tracking-tight">Your profile</h1>
        <p className="mt-1 mb-6 text-ink-soft">Genie checks every dish and every order against this.</p>
        {profile ? (
          <form onSubmit={onSubmit} className="space-y-6">
            <ProfileForm value={profile} onChange={setProfile} />
            {status && (
              <p className={`rounded px-3 py-2 text-sm ${status.ok ? "bg-leaf/10 text-leaf" : "bg-chilli-soft text-chilli"}`} role="status">
                {status.text}
              </p>
            )}
            <div className="flex items-center gap-4">
              <button type="submit" disabled={busy} className="rounded-xl bg-turmeric px-6 py-2.5 font-semibold disabled:opacity-50">
                {busy ? "Saving…" : "Save profile"}
              </button>
              <Link href="/" className="text-sm hover:underline">
                Back to Genie
              </Link>
            </div>
          </form>
        ) : (
          <p className="text-ink-soft">Loading your profile…</p>
        )}
      </main>
    </div>
  );
}
