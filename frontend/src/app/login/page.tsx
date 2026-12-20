"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useRouter } from "next/navigation";
import { getOwnerSession, loginOwner, usesHttpApi } from "@/lib/api";
import styles from "./login.module.css";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [checkingSession, setCheckingSession] = useState(usesHttpApi);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!usesHttpApi) return;
    void getOwnerSession()
      .then(() => router.replace("/dashboard"))
      .catch(() => setCheckingSession(false));
  }, [router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await loginOwner(email, password);
      router.replace("/dashboard");
    } catch (loginError) {
      setError(loginError instanceof Error ? loginError.message : "Sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  if (!usesHttpApi) {
    return (
      <main className={styles.page}>
        <section className={styles.card}>
          <h1>Demo mode</h1>
          <p>Owner sign-in is available when the production API is enabled.</p>
          <a className={styles.button} href="/dashboard">Open demo workspace</a>
        </section>
      </main>
    );
  }

  if (checkingSession) {
    return <main className={styles.page} role="status">Checking your session…</main>;
  }

  return (
    <main className={styles.page}>
      <section className={styles.card}>
        <span className="eyebrow">KNOWFLOW AI</span>
        <h1>Sign in</h1>
        <p>Sign in to access your private research workspace.</p>
        <form className={styles.form} onSubmit={submit}>
          <label htmlFor="owner-email">Email</label>
          <input
            id="owner-email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <label htmlFor="owner-password">Password</label>
          <input
            id="owner-password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          {error && <p className={styles.error} role="alert">{error}</p>}
          <button className={styles.button} type="submit" disabled={submitting}>
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className={styles.authLink}>
          New to KnowFlow? <a href="/register">Create an account</a>
        </p>
      </section>
    </main>
  );
}
