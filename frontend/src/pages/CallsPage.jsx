import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";
import { EMPTY_FILTERS, filterCalls, prioritizeCalls, representativeOptions } from "../callFilter";
import { callsToCsv, downloadCsv } from "../csvExport";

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

const SENTIMENT_BADGES = {
  positive: { label: "Olumlu", className: "bg-emerald-100 text-emerald-900" },
  neutral: { label: "Nötr", className: "bg-slate-200 text-slate-800" },
  negative: { label: "Gergin", className: "bg-amber-100 text-amber-950" },
  angry: { label: "Öfkeli", className: "bg-red-100 text-red-800" },
};

export function SignalBadges({ call }) {
  const sentiment = SENTIMENT_BADGES[call?.sentiment];
  if (!call?.knockoutFailed && !sentiment && !call?.escalationRisk) {
    return null;
  }
  return (
    <span className="mt-1 flex flex-col items-start gap-1">
      {call?.knockoutFailed ? (
        <span className="flex w-fit rounded-full bg-red-200 px-2.5 py-1 text-xs font-semibold text-red-950">
          Kritik İhlal
        </span>
      ) : null}
      {sentiment ? (
        <span className={`flex w-fit rounded-full px-2.5 py-1 text-xs font-medium ${sentiment.className}`}>
          {sentiment.label}
        </span>
      ) : null}
      {call?.escalationRisk ? (
        <span className="flex w-fit rounded-full bg-orange-200 px-2.5 py-1 text-xs font-semibold text-orange-950">
          Eskalasyon Riski
        </span>
      ) : null}
    </span>
  );
}

const POLL_MS = 15000;

function mergeSummaryCalls(previous, incoming, summary) {
  if (!summary) {
    return incoming;
  }
  const prior = new Map(previous.map((call) => [call.callId, call]));
  return incoming.map((call) => {
    const count = call.manualOverrideCount;
    if (typeof count === "number") {
      return { ...call, isManuallyOverridden: count > 0 };
    }
    const old = prior.get(call.callId);
    if (!old?.isManuallyOverridden) {
      return call;
    }
    return { ...call, isManuallyOverridden: true };
  });
}

export default function CallsPage() {
  const { user } = useOutletContext();
  const location = useLocation();
  const [calls, setCalls] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [retryingId, setRetryingId] = useState("");
  const [deletingId, setDeletingId] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const filteredCalls = useMemo(() => filterCalls(calls, filters), [calls, filters]);
  const representatives = useMemo(() => representativeOptions(calls), [calls]);
  const priorityCalls = useMemo(() => prioritizeCalls(calls), [calls]);

  const loadCalls = useCallback(async ({ summary = false, keepError = false } = {}) => {
    const token = await user.getIdToken();
    const path = summary ? "/api/calls?summary=true" : "/api/calls";
    const items = await apiRequest(path, { token });
    if (!keepError) {
      setPageError("");
    }
    setCalls((current) => mergeSummaryCalls(current, items, summary));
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

  function updateFilter(key, value) {
    setFilters((current) => ({ ...current, [key]: value }));
  }

  function clearFilters() {
    setFilters(EMPTY_FILTERS);
  }

  function exportCalls() {
    downloadCsv("cagrilar.csv", callsToCsv(filteredCalls));
  }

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

      {!loading && priorityCalls.length > 0 ? (
        <section className="mt-6" aria-label="Öncelikli İnceleme Sırası">
          <h2 className="text-sm font-semibold text-slate-800">Öncelikli İnceleme Sırası</h2>
          <ol className="mt-2 flex flex-wrap gap-2">
            {priorityCalls.map((item) => (
              <li key={item.call.callId}>
                <Link
                  to={`/calls/${item.call.callId}`}
                  className="flex min-w-44 flex-col rounded-md border border-slate-200 bg-white px-3 py-2 text-sm shadow-sm hover:border-slate-400"
                >
                  <span className="font-medium text-slate-900">{item.call.callId}</span>
                  <span className="text-xs font-medium text-slate-700">{item.reason}</span>
                  <span className="text-xs text-slate-500">
                    {item.call.representativeName || item.call.representativeId || "Temsilci yok"}
                    {item.call.callDate ? ` · ${formatCallDate(item.call.callDate)}` : ""}
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {loading ? <p className="mt-6 text-slate-600">Yükleniyor</p> : null}

      {!loading && !pageError && calls.length === 0 ? (
        <p className="mt-6 text-slate-600">Henüz çağrı yok.</p>
      ) : null}

      {!loading && calls.length > 0 ? (
        <div className="mt-6 flex flex-wrap items-end gap-3">
          <label className="flex min-w-56 flex-1 flex-col text-sm font-medium text-slate-800">
            Ara
            <input
              id="call-query"
              type="search"
              value={filters.query}
              onChange={(event) => updateFilter("query", event.target.value)}
              placeholder="Çağrı veya temsilci"
              className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal"
            />
          </label>
          <label className="flex flex-col text-sm font-medium text-slate-800" htmlFor="call-status">
            Durum
            <select
              id="call-status"
              value={filters.status}
              onChange={(event) => updateFilter("status", event.target.value)}
              className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal"
            >
              <option value="all">Tümü</option>
              <option value="completed">Tamamlandı</option>
              <option value="queue">Beklemede / İşleniyor</option>
              <option value="roleReview">Rol İncelemesi</option>
              <option value="failed">Başarısız</option>
              <option value="mismatch">Rubrik–CSAT Uyumsuzluğu</option>
              <option value="knockout">Kritik İhlal</option>
              <option value="escalation">Eskalasyon Riski</option>
            </select>
          </label>
          <label className="flex flex-col text-sm font-medium text-slate-800" htmlFor="call-representative">
            Temsilci
            <select
              id="call-representative"
              value={filters.representativeId}
              onChange={(event) => updateFilter("representativeId", event.target.value)}
              className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal"
            >
              <option value="">Tüm temsilciler</option>
              {representatives.map((item) => (
                <option key={item.representativeId} value={item.representativeId}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-sm font-medium text-slate-800" htmlFor="call-date-from">
            Başlangıç
            <input
              id="call-date-from"
              type="date"
              value={filters.dateFrom}
              onChange={(event) => updateFilter("dateFrom", event.target.value)}
              className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal"
            />
          </label>
          <label className="flex flex-col text-sm font-medium text-slate-800" htmlFor="call-date-to">
            Bitiş
            <input
              id="call-date-to"
              type="date"
              value={filters.dateTo}
              onChange={(event) => updateFilter("dateTo", event.target.value)}
              className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal"
            />
          </label>
          <button
            type="button"
            onClick={clearFilters}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800"
          >
            Filtreleri Temizle
          </button>
          <button
            type="button"
            onClick={exportCalls}
            disabled={filteredCalls.length === 0}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 disabled:opacity-60"
          >
            CSV indir
          </button>
        </div>
      ) : null}

      {!loading && calls.length > 0 && filteredCalls.length === 0 ? (
        <div className="mt-6">
          <p className="text-slate-600">Bu süzgece uyan çağrı yok.</p>
          <button
            type="button"
            onClick={clearFilters}
            className="mt-3 rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800"
          >
            Filtreleri Temizle
          </button>
        </div>
      ) : null}

      {!loading && filteredCalls.length > 0 ? (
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
              {filteredCalls.map((call) => {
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
                      <SignalBadges call={call} />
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
