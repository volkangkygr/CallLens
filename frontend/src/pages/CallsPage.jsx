import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";

const STATUS_BADGES = {
  Pending: { label: "Beklemede", className: "bg-slate-200 text-slate-800" },
  Processing: { label: "İşleniyor", className: "bg-sky-100 text-sky-900" },
  "Role Review": { label: "Rol İncelemesi", className: "bg-amber-100 text-amber-950" },
  Failed: { label: "Başarısız", className: "bg-red-100 text-red-800" },
  Deleting: { label: "Siliniyor", className: "bg-orange-100 text-orange-950" },
};

export function callBadge(call) {
  if (call.processingStatus === "Completed") {
    if (call.evaluationStatus === "Final") {
      return { label: "Kesin", className: "bg-emerald-100 text-emerald-900" };
    }
    if (call.evaluationStatus === "Provisional") {
      return { label: "Geçici", className: "bg-yellow-100 text-yellow-950" };
    }
    return null;
  }
  return STATUS_BADGES[call.processingStatus] ?? null;
}

export function sameIdentity(name, id) {
  const label = typeof name === "string" ? name.trim() : "";
  const key = typeof id === "string" ? id.trim() : "";
  return label !== "" && label === key;
}

export function scoreLabel(score) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return "Henüz yok";
  }
  return score.toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

export function scoreWithAi(call) {
  const current = scoreLabel(call.currentScore);
  if (!call.isManuallyOverridden || typeof call.originalScore !== "number") {
    return current;
  }
  return `${current} (AI: ${scoreLabel(call.originalScore)})`;
}

function formatCallDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) {
    return value;
  }
  return `${match[3]}.${match[2]}.${match[1]}`;
}

export function csatSummary(call) {
  if (!call.csatCount || typeof call.csatScore !== "number") {
    return "Henüz yok";
  }
  const votes = call.csatCount === 1 ? "1 oy" : `${call.csatCount} oy`;
  return `${scoreLabel(call.csatScore)} / 5 (${votes})`;
}

export function MismatchBadge({ call }) {
  if (!call.csatMismatchFlag) {
    return null;
  }
  return (
    <span className="mt-1 flex w-fit rounded-full bg-rose-100 px-2.5 py-1 text-xs font-medium text-rose-950">
      Rubrik–CSAT Uyumsuzluğu
    </span>
  );
}

const POLL_MS = 15000;

export default function CallsPage() {
  const { user } = useOutletContext();
  const location = useLocation();
  const [calls, setCalls] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [retryingId, setRetryingId] = useState("");
  const [deletingId, setDeletingId] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const loadCalls = useCallback(async ({ summary = false, keepError = false } = {}) => {
    const token = await user.getIdToken();
    const path = summary ? "/api/calls?summary=true" : "/api/calls";
    const items = await apiRequest(path, { token });
    if (!keepError) {
      setPageError("");
    }
    setCalls(items);
  }, [user]);

  useEffect(() => {
    let active = true;
    const notice = location.state?.pageError;
    const keepError = typeof notice === "string" && notice.length > 0;
    if (keepError) {
      setPageError(notice);
    }
    loadCalls({ keepError })
      .catch((error) => {
        if (active) {
          setPageError(error.message || "Çağrılar yüklenemedi.");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [loadCalls]);

  useEffect(() => {
    let active = true;
    const timer = setInterval(() => {
      if (!active || document.visibilityState !== "visible") {
        return;
      }
      loadCalls({ summary: true }).catch(() => {});
    }, POLL_MS);

    function onVisibility() {
      if (!active || document.visibilityState !== "visible") {
        return;
      }
      loadCalls().catch((error) => {
        setPageError(error.message || "Çağrılar yüklenemedi.");
      });
    }

    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadCalls]);

  async function refreshCalls() {
    setRefreshing(true);
    try {
      await loadCalls();
    } catch (error) {
      setPageError(error.message || "Çağrılar yüklenemedi.");
    } finally {
      setRefreshing(false);
    }
  }

  async function resumeDelete(callId) {
    setDeletingId(callId);
    setPageError("");
    try {
      const token = await user.getIdToken();
      await apiRequest(`/api/calls/${callId}`, { token, method: "DELETE" });
      await loadCalls();
    } catch (error) {
      setPageError(error.message || "Silme tamamlanamadı. Çağrı erişilemez durumda kaldı. Silmeyi sürdürebilirsiniz.");
    } finally {
      setDeletingId("");
    }
  }

  async function retryCall(callId) {
    setRetryingId(callId);
    setPageError("");
    try {
      const token = await user.getIdToken();
      await apiRequest(`/api/calls/${callId}/retry`, { token, method: "POST" });
      await loadCalls();
    } catch (error) {
      setPageError(error.message || "İşlem tamamlanamadı. Lütfen tekrar deneyin.");
    } finally {
      setRetryingId("");
    }
  }

  return (
    <section>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Çağrılar</h1>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={refreshCalls}
            disabled={refreshing}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 disabled:opacity-60"
          >
            Yenile
          </button>
          <Link
            to="/calls/upload"
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white"
          >
            Çağrı Yükle
          </Link>
        </div>
      </div>

      {pageError ? (
        <p className="mt-4 text-sm text-red-700" role="alert">
          {pageError}
        </p>
      ) : null}

      {loading ? <p className="mt-6 text-slate-600">Yükleniyor</p> : null}

      {!loading && !pageError && calls.length === 0 ? (
        <p className="mt-6 text-slate-600">Henüz çağrı yok.</p>
      ) : null}

      {!loading && calls.length > 0 ? (
        <div className="mt-6 overflow-x-auto rounded-lg bg-white shadow-sm">
          <table className="min-w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Çağrı</th>
                <th className="px-4 py-3 font-medium">Temsilci</th>
                <th className="px-4 py-3 font-medium">Tarih</th>
                <th className="px-4 py-3 font-medium">Durum</th>
                <th className="px-4 py-3 font-medium">Puan</th>
                <th className="px-4 py-3 font-medium">Müşteri CSAT</th>
              </tr>
            </thead>
            <tbody>
              {calls.map((call) => {
                const badge = callBadge(call);
                return (
                  <tr key={call.callId} className="border-b border-slate-100 last:border-0">
                    <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-900">
                      {call.processingStatus === "Deleting" ? (
                        call.callId
                      ) : (
                        <Link className="underline" to={`/calls/${call.callId}`}>
                          {call.callId}
                        </Link>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-800">
                      {call.representativeName}
                      {sameIdentity(call.representativeName, call.representativeId) ? null : (
                        <span className="mt-0.5 block text-xs text-slate-500">
                          {call.representativeId}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{formatCallDate(call.callDate)}</td>
                    <td className="px-4 py-3">
                      {badge ? (
                        <span
                          className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${badge.className}`}
                        >
                          {badge.label}
                        </span>
                      ) : null}
                      {call.isManuallyOverridden ? (
                        <span className="mt-1 flex w-fit rounded-full bg-violet-100 px-2.5 py-1 text-xs font-medium text-violet-950">
                          Manuel Düzenlendi
                        </span>
                      ) : null}
                      <MismatchBadge call={call} />
                      {call.processingStatus === "Pending" &&
                      call.processingStage === "evaluation" ? (
                        <span className="mt-1 block text-xs text-slate-500">Transkript hazır</span>
                      ) : null}
                      {call.processingStatus === "Failed" && call.errorMessage ? (
                        <p className="mt-1 max-w-xs text-xs text-red-700">{call.errorMessage}</p>
                      ) : null}
                      {call.processingStatus === "Role Review" && call.errorMessage ? (
                        <p className="mt-1 max-w-xs text-xs text-amber-950">{call.errorMessage}</p>
                      ) : null}
                      {call.processingStatus === "Deleting" ? (
                        <button
                          type="button"
                          className="mt-2 rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 disabled:opacity-60"
                          onClick={() => resumeDelete(call.callId)}
                          disabled={deletingId === call.callId}
                        >
                          {deletingId === call.callId ? "Siliniyor" : "Silmeyi sürdür"}
                        </button>
                      ) : null}
                      {call.processingStatus === "Failed" ? (
                        <button
                          type="button"
                          className="mt-2 rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 disabled:opacity-60"
                          onClick={() => retryCall(call.callId)}
                          disabled={retryingId === call.callId}
                        >
                          {retryingId === call.callId ? "Deneniyor" : "Yeniden dene"}
                        </button>
                      ) : null}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-700">{scoreWithAi(call)}</td>
                    <td className="px-4 py-3 text-slate-700">{csatSummary(call)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
