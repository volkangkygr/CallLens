import { useEffect, useState } from "react";
import {
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signOut,
} from "firebase/auth";
import { auth } from "./firebase";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

function signInMessage(code) {
  if (code === "auth/invalid-email") {
    return "Geçerli bir e-posta girin.";
  }
  if (code === "auth/too-many-requests") {
    return "Çok fazla deneme yapıldı. Bir süre sonra tekrar deneyin.";
  }
  if (
    code === "auth/invalid-credential" ||
    code === "auth/wrong-password" ||
    code === "auth/user-not-found" ||
    code === "auth/invalid-login-credentials"
  ) {
    return "E-posta veya parola hatalı.";
  }
  return "Giriş yapılamadı. Lütfen tekrar deneyin.";
}

export default function App() {
  const [user, setUser] = useState(undefined);
  const [profile, setProfile] = useState(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    return onAuthStateChanged(auth, async (nextUser) => {
      setUser(nextUser);
      if (!nextUser) {
        setProfile(null);
        return;
      }
      try {
        const token = await nextUser.getIdToken();
        const response = await fetch(`${apiBase}/api/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok) {
          setProfile(null);
          setError(body.detail ?? "Oturum doğrulanamadı. Lütfen tekrar giriş yapın.");
          return;
        }
        setError("");
        setProfile(body);
      } catch {
        setProfile(null);
        setError("Bağlantı kurulamadı.");
      }
    });
  }, []);

  async function handleSignIn(event) {
    event.preventDefault();
    setError("");
    if (!email.trim() || !password) {
      setError("E-posta ve parola gerekli.");
      return;
    }
    setSubmitting(true);
    try {
      await signInWithEmailAndPassword(auth, email.trim(), password);
    } catch (signInError) {
      setError(signInMessage(signInError.code));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSignOut() {
    setError("");
    await signOut(auth);
  }

  if (user === undefined) {
    return (
      <main className="grid min-h-screen place-items-center bg-slate-100 text-slate-700">
        <p>Yükleniyor</p>
      </main>
    );
  }

  if (user && profile) {
    return (
      <main className="grid min-h-screen place-items-center bg-slate-100 px-4">
        <section className="w-full max-w-md rounded-lg bg-white p-8 shadow-sm">
          <h1 className="text-2xl font-semibold text-slate-900">CallLens</h1>
          <p className="mt-4 text-slate-700">{profile.email}</p>
          <p className="mt-1 text-slate-900">{profile.companyName}</p>
          <button
            type="button"
            onClick={handleSignOut}
            className="mt-6 rounded-md bg-slate-900 px-4 py-2 text-white"
          >
            Çıkış Yap
          </button>
        </section>
      </main>
    );
  }

  return (
    <main className="grid min-h-screen place-items-center bg-slate-100 px-4">
      <form
        onSubmit={handleSignIn}
        className="w-full max-w-md rounded-lg bg-white p-8 shadow-sm"
      >
        <h1 className="text-2xl font-semibold text-slate-900">CallLens</h1>
        <p className="mt-2 text-sm text-slate-600">
          Şirket değerlendirici hesabınızla giriş yapın.
        </p>
        <label className="mt-6 block text-sm font-medium text-slate-800" htmlFor="email">
          E-posta
        </label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
        />
        <label className="mt-4 block text-sm font-medium text-slate-800" htmlFor="password">
          Parola
        </label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
        />
        {error ? (
          <p className="mt-4 text-sm text-red-700" role="alert">
            {error}
          </p>
        ) : null}
        <button
          type="submit"
          disabled={submitting}
          className="mt-6 w-full rounded-md bg-slate-900 px-4 py-2 text-white disabled:opacity-60"
        >
          Giriş Yap
        </button>
      </form>
    </main>
  );
}
