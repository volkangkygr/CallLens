import { useCallback, useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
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

export function scoreLabel(score) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return "Henüz yok";
  }
  return score.toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

function formatCallDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) {
    return value;
  }
  return `${match[3]}.${match[2]}.${match[1]}`;
}

export default function CallsPage() {
  const { user } = useOutletContext();
  const [calls, setCalls] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");

  const loadCalls = useCallback(async () => {
    const token = await user.getIdToken();
    const items = await apiRequest("/api/calls", { token });
    setPageError("");
    setCalls(items);
  }, [user]);

  useEffect(() => {
    let active = true;
    loadCalls()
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

  return (
    <section>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Çağrılar</h1>
        <Link
          to="/calls/upload"
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white"
        >
          Çağrı Yükle
        </Link>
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
              </tr>
            </thead>
            <tbody>
              {calls.map((call) => {
                const badge = callBadge(call);
                return (
                  <tr key={call.callId} className="border-b border-slate-100 last:border-0">
                    <td className="px-4 py-3 font-medium text-slate-900">{call.callId}</td>
                    <td className="px-4 py-3 text-slate-800">
                      {call.representativeName}
                      <span className="mt-0.5 block text-xs text-slate-500">
                        {call.representativeId}
                      </span>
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
                    </td>
                    <td className="px-4 py-3 text-slate-700">{scoreLabel(call.currentScore)}</td>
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
