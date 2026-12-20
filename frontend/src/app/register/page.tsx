"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { registerUser, usesHttpApi } from "@/lib/api";
import styles from "@/app/login/login.module.css";

export default function RegisterPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await registerUser(email, password);
      router.replace("/dashboard");
    } catch (registrationError) {
      setError(
        registrationError instanceof Error
          ? registrationError.message
          : "Account creation failed.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  if (!usesHttpApi) {
    return (
      <main className={styles.page}>
        <section className={styles.card}>
          <h1>Demo mode</h1>
          <p>Account registration is available when the production API is enabled.</p>
          <Link className={styles.button} href="/dashboard">Open demo workspace</Link>
        </section>
      </main>
    );
  }

  return (
    <main className={styles.page}>
      <section className={styles.card}>
        <span className="eyebrow">KNOWFLOW AI</span>
        <h1>Create your account</h1>
        <p>Start a private workspace for your documents and research.</p>
        <form className={styles.form} onSubmit={submit}>
          <label htmlFor="register-email">Email</label>
          <input
            id="register-email"
            type="email"
            autoComplete="email"
            maxLength={254}
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <label htmlFor="register-password">Password</label>
          <input
            id="register-password"
            type="password"
            autoComplete="new-password"
            minLength={12}
            maxLength={256}
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <small className={styles.passwordHint}>Use at least 12 characters.</small>
          {error && <p className={styles.error} role="alert">{error}</p>}
          <button className={styles.button} type="submit" disabled={submitting}>
            {submitting ? "Creating account…" : "Create account"}
          </button>
        </form>
        <p className={styles.authLink}>
          Already registered? <Link href="/login">Sign in</Link>
        </p>
      </section>
    </main>
  );
}
