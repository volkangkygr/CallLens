import { useEffect, useState } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";
import {
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signOut,
} from "firebase/auth";
import { auth } from "./firebase";
import { apiRequest } from "./api";
import AppShell from "./components/AppShell";
import CallDetailPage from "./pages/CallDetailPage";
import CallsPage from "./pages/CallsPage";
import PerformancePage from "./pages/PerformancePage";
import QuestionsPage from "./pages/QuestionsPage";
import RepresentativesPage from "./pages/RepresentativesPage";
import PublicCsatPage from "./pages/PublicCsatPage";
import UploadCallPage from "./pages/UploadCallPage";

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
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/csat/:token" element={<PublicCsatPage />} />
        <Route path="*" element={<ReviewerApp />} />
      </Routes>
    </BrowserRouter>
  );
}

function ReviewerApp() {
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
        const body = await apiRequest("/api/auth/me", { token });
        setError("");
        setProfile(body);
      } catch (requestError) {
        setProfile(null);
        setError(requestError.message || "Oturum doğrulanamadı. Lütfen tekrar giriş yapın.");
      }
    });
  }, []);

  async function handleSignIn(event) {
    event.preventDefault();
    setError("");
    if (!email.trim() || !password) {
      setError("E-posta ve parola gerekli.");
      return false;
    }
    setSubmitting(true);
    try {
      await signInWithEmailAndPassword(auth, email.trim(), password);
      return true;
    } catch (signInError) {
      setError(signInMessage(signInError.code));
      return false;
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

  return (
    <>
      {user && profile ? (
        <Routes>
          <Route
            element={
              <AppShell
                companyName={profile.companyName}
                onSignOut={handleSignOut}
                user={user}
              />
            }
          >
            <Route path="/calls" element={<CallsPage />} />
            <Route path="/calls/upload" element={<UploadCallPage />} />
            <Route path="/calls/:callId" element={<CallDetailPage />} />
            <Route path="/questions" element={<QuestionsPage />} />
            <Route path="/representatives" element={<RepresentativesPage />} />
            <Route path="/performance" element={<PerformancePage />} />
            <Route path="*" element={<Navigate to="/calls" replace />} />
          </Route>
        </Routes>
      ) : (
        <Routes>
          <Route
            path="*"
            element={
              <LoginForm
                email={email}
                password={password}
                error={error}
                submitting={submitting}
                onEmailChange={setEmail}
                onPasswordChange={setPassword}
                onSubmit={handleSignIn}
              />
            }
          />
        </Routes>
      )}
    </>
  );
}

function LoginForm({
  email,
  password,
  error,
  submitting,
  onEmailChange,
  onPasswordChange,
  onSubmit,
}) {
  const navigate = useNavigate();

  async function handleSubmit(event) {
    const signedIn = await onSubmit(event);
    if (signedIn) {
      navigate("/calls", { replace: true });
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-slate-100 px-4">
      <form
        onSubmit={handleSubmit}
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
          onChange={(event) => onEmailChange(event.target.value)}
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
          onChange={(event) => onPasswordChange(event.target.value)}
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
