"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { emptyProfile, ProfileForm } from "@/components/ProfileForm";
import { Profile, setToken, signup } from "@/lib/api";

const field = "w-full rounded-lg border border-steel-deep bg-paper px-3 py-2 focus:border-ink focus:outline-none";

export default function SignupPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [profile, setProfile] = useState<Profile>(emptyProfile);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const { token } = await signup(email, password, name, { ...profile, address_line: profile.address_line || null });
      setToken(token);
      router.replace("/");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Couldn't create your account.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="w-full max-w-xl space-y-6">
      <div>
        <h1 className="font-display text-3xl font-extrabold tracking-tight">Create your account</h1>
        <p className="mt-1 text-ink-soft">Tell us how you eat once. Genie checks every order against it.</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label htmlFor="name" className="mb-1 block text-sm font-medium">
            Name
          </label>
          <input id="name" autoComplete="name" className={field} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div>
          <label htmlFor="email" className="mb-1 block text-sm font-medium">
            Email
          </label>
          <input id="email" type="email" required autoComplete="email" className={field} value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div>
          <label htmlFor="password" className="mb-1 block text-sm font-medium">
            Password
          </label>
          <input
            id="password"
            type="password"
            required
            minLength={8}
            autoComplete="new-password"
            className={field}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <p className="mt-1 text-xs text-ink-soft">At least 8 characters.</p>
        </div>
      </div>
      <ProfileForm value={profile} onChange={setProfile} />
      {err && <p className="rounded bg-chilli-soft px-3 py-2 text-sm text-chilli">{err}</p>}
      <button type="submit" disabled={busy} className="w-full rounded-xl bg-turmeric py-2.5 font-semibold disabled:opacity-50">
        {busy ? "Creating account…" : "Create account"}
      </button>
      <p className="text-sm text-ink-soft">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-ink underline underline-offset-2">
          Sign in
        </Link>
      </p>
    </form>
  );
}
