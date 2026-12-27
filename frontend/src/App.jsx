import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  BrowserRouter,
  Navigate,
  Outlet,
  Route,
  Routes,
  useNavigate,
  useOutletContext,
} from "react-router-dom";
import {
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signOut,
} from "firebase/auth";
import { auth } from "./firebase";
import { apiRequest } from "./api";
import { resetCatalog } from "./catalog";
import AppShell from "./components/AppShell";
import CallsPage from "./pages/CallsPage";
import QuestionsPage from "./pages/QuestionsPage";
import RepresentativesPage from "./pages/RepresentativesPage";
import PublicCsatPage from "./pages/PublicCsatPage";
import { CallLensLogo } from "./components/CallLensLogo";

const CallDetailPage = lazy(() => import("./pages/CallDetailPage"));
const PerformancePage = lazy(() => import("./pages/PerformancePage"));
const UploadCallPage = lazy(() => import("./pages/UploadCallPage"));

function PageLoading() {
  return (
    <div className="p-6">
      <p className="sr-only">Sayfa yükleniyor</p>
    </div>
  );
}

function PageSuspense() {
  const shellContext = useOutletContext();
  return (
    <Suspense fallback={<PageLoading />}>
      <Outlet context={shellContext} />
    </Suspense>
  );
}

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
  const authUidRef = useRef(null);

  useEffect(() => {
    return onAuthStateChanged(auth, async (nextUser) => {
      if (!nextUser) {
        authUidRef.current = null;
        resetCatalog();
        setUser(null);
        setProfile(null);
        return;
      }
      const accountChanged = authUidRef.current !== nextUser.uid;
      if (accountChanged) {
        resetCatalog();
        authUidRef.current = nextUser.uid;
      }
      setUser(nextUser);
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
      <main className="grid min-h-screen place-items-center bg-canvas">
        <div>
          <CallLensLogo variant="full" theme="light" size={36} />
          <p className="sr-only">Yükleniyor</p>
        </div>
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
            <Route element={<PageSuspense />}>
              <Route path="/calls" element={<CallsPage />} />
              <Route path="/calls/upload" element={<UploadCallPage />} />
              <Route path="/calls/:callId" element={<CallDetailPage />} />
              <Route path="/questions" element={<QuestionsPage />} />
              <Route path="/representatives" element={<RepresentativesPage />} />
              <Route path="/performance" element={<PerformancePage />} />
              <Route path="*" element={<Navigate to="/calls" replace />} />
            </Route>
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
    <main className="login-shell">
      <div className="login-brand">
        <CallLensLogo variant="full" theme="dark" size={40} />
        <h1 className="mt-6">Her görüşmede kaliteyi görünür kılın</h1>
        <p className="mt-3 max-w-md text-sm text-[var(--sidebar-muted)]">
          Türkçe çağrı kayıtlarını transkript, rubrik ve müşteri geri bildirimiyle denetleyin.
        </p>
        <div className="login-wave" aria-hidden="true">
          {Array.from({ length: 7 }, (_, index) => (
            <span key={index} />
          ))}
        </div>
      </div>
      <div className="login-panel">
        <form onSubmit={handleSubmit} className="login-form-card">
          <CallLensLogo variant="icon" theme="light" size={36} className="mb-1" />
          <h2 className="text-xl font-semibold text-ink">Giriş</h2>
          <p className="mt-1 text-sm text-muted">Şirket değerlendirici hesabınızla giriş yapın.</p>
          <label className="mt-6 block text-xs font-medium text-ink" htmlFor="email">
            E-posta
          </label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            value={email}
            onChange={(event) => onEmailChange(event.target.value)}
            className="field mt-1"
          />
          <label className="mt-4 block text-xs font-medium text-ink" htmlFor="password">
            Parola
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => onPasswordChange(event.target.value)}
            className="field mt-1"
          />
          {error ? (
            <p className="mt-4 text-sm text-danger" role="alert">
              {error}
            </p>
          ) : null}
          <button type="submit" disabled={submitting} className="btn-primary mt-6 w-full">
            Giriş Yap
          </button>
        </form>
      </div>
    </main>
  );
}
