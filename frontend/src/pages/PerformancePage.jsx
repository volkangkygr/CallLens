import { useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";

const EMPTY = "Gösterilecek veri yok";

function formatScore(score) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return EMPTY;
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

export default function PerformancePage() {
  const { user } = useOutletContext();
  const [representativeId, setRepresentativeId] = useState("");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    const query = representativeId
      ? `?representativeId=${encodeURIComponent(representativeId)}`
      : "";
    user
      .getIdToken()
      .then((token) => apiRequest(`/api/performance${query}`, { token }))
      .then((body) => {
        if (!active) {
          return;
        }
        setPageError("");
        setReport(body);
      })
      .catch((error) => {
        if (!active) {
          return;
        }
        setReport(null);
        setPageError(error.message || "Performans yüklenemedi.");
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [user, representativeId]);

  const selected = report?.representatives.find(
    (item) => item.representativeId === representativeId,
  );

  return (
    <section>
      <h1 className="text-2xl font-semibold">Performans</h1>
      <p className="mt-2 max-w-3xl text-sm text-slate-600">
        Ortalama ve ölçütler yalnızca kesin değerlendirmelerden hesaplanır. Aynı tarihteki çağrılar ayrı
        gösterilir. Bir sorunun farklı sürümleri birleştirilmez.
      </p>

      <label className="mt-6 block text-sm font-medium text-slate-800" htmlFor="representative">
        Temsilci
      </label>
      <select
        id="representative"
        value={representativeId}
        onChange={(event) => setRepresentativeId(event.target.value)}
        className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
      >
        <option value="">Tüm şirket</option>
        {(report?.representatives ?? []).map((item) => (
          <option key={item.representativeId} value={item.representativeId}>
            {item.name} ({item.representativeId})
          </option>
        ))}
      </select>

      {pageError ? (
        <p className="mt-4 text-sm text-red-700" role="alert">
          {pageError}
        </p>
      ) : null}
      {loading ? <p className="mt-6 text-slate-600">Yükleniyor</p> : null}

      {!loading && report ? (
        <div className="mt-6 flex flex-col gap-6">
          <section className="rounded-lg bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold">Genel özet</h2>
            <dl className="mt-3 grid gap-3 sm:grid-cols-2">
              <div>
                <dt className="text-sm text-slate-500">Şirket ortalaması</dt>
                <dd className="mt-1 text-xl font-semibold">{formatScore(report.companyAverage)}</dd>
                <dd className="text-xs text-slate-500">
                  {report.companyEligibleCallCount} uygun çağrı
                </dd>
              </div>
              {selected ? (
                <div>
                  <dt className="text-sm text-slate-500">Seçili temsilci ortalaması</dt>
                  <dd className="mt-1 text-xl font-semibold">{formatScore(selected.average)}</dd>
                  <dd className="text-xs text-slate-500">{selected.eligibleCallCount} uygun çağrı</dd>
                </div>
              ) : null}
            </dl>
          </section>

          <section className="rounded-lg bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold">Temsilciler</h2>
            {report.representatives.length === 0 ? (
              <p className="mt-3 text-slate-600">{EMPTY}</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="min-w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="py-2 pr-4 font-medium">Temsilci</th>
                      <th className="py-2 pr-4 font-medium">Uygun çağrı</th>
                      <th className="py-2 font-medium">Ortalama</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.representatives.map((item) => (
                      <tr key={item.representativeId} className="border-b border-slate-100 last:border-0">
                        <td className="py-2 pr-4">
                          {item.name}
                          <span className="mt-0.5 block text-xs text-slate-500">
                            {item.representativeId}
                          </span>
                        </td>
                        <td className="py-2 pr-4">{item.eligibleCallCount}</td>
                        <td className="py-2">{formatScore(item.average)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-lg bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold">Çağrı puanları</h2>
            {report.calls.length === 0 ? (
              <p className="mt-3 text-slate-600">{EMPTY}</p>
            ) : (
              <CallScoreChart calls={report.calls} />
            )}
          </section>

          <section className="rounded-lg bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold">Ölçüt başarısı</h2>
            {report.criteria.length === 0 ? (
              <p className="mt-3 text-slate-600">{EMPTY}</p>
            ) : (
              <CriterionChart criteria={report.criteria} />
            )}
          </section>
        </div>
      ) : null}
    </section>
  );
}

function CallScoreChart({ calls }) {
  const width = Math.max(640, calls.length * 88);
  const height = 240;
  const padLeft = 36;
  const padRight = 16;
  const padTop = 16;
  const padBottom = 64;
  const plotWidth = width - padLeft - padRight;
  const plotHeight = height - padTop - padBottom;
  const step = plotWidth / calls.length;

  function yFor(score) {
    return padTop + ((100 - score) / 100) * plotHeight;
  }

  const points = calls.map((call, index) => {
    const x = padLeft + step * index + step / 2;
    return { ...call, x, y: yFor(call.currentScore) };
  });
  const line = points.map((point) => `${point.x},${point.y}`).join(" ");

  return (
    <div className="mt-3 overflow-x-auto">
      <svg
        role="img"
        aria-label="Uygun çağrıların kesin puanları"
        width={width}
        height={height}
        className="text-slate-700"
      >
        <line x1={padLeft} y1={padTop} x2={padLeft} y2={padTop + plotHeight} stroke="currentColor" />
        <line
          x1={padLeft}
          y1={padTop + plotHeight}
          x2={width - padRight}
          y2={padTop + plotHeight}
          stroke="currentColor"
        />
        <text x={4} y={padTop + 4} fontSize="11">
          100
        </text>
        <text x={12} y={padTop + plotHeight} fontSize="11">
          0
        </text>
        {points.length > 1 ? (
          <polyline fill="none" stroke="#0f172a" strokeWidth="2" points={line} />
        ) : null}
        {points.map((point) => (
          <g key={point.callId}>
            <circle cx={point.x} cy={point.y} r="4" fill="#0f172a" />
            <text x={point.x} y={height - 36} fontSize="11" textAnchor="middle">
              {formatCallDate(point.callDate)}
            </text>
            <text x={point.x} y={height - 20} fontSize="11" textAnchor="middle">
              {point.callId}
            </text>
          </g>
        ))}
      </svg>
      <ul className="mt-2 text-sm text-slate-700">
        {calls.map((call) => (
          <li key={call.callId}>
            {call.callId}, {formatCallDate(call.callDate)}: {formatScore(call.currentScore)}
          </li>
        ))}
      </ul>
    </div>
  );
}

function CriterionChart({ criteria }) {
  return (
    <div className="mt-3 flex flex-col gap-3">
      {criteria.map((criterion) => {
        const width = typeof criterion.success === "number" ? Math.max(0, Math.min(100, criterion.success)) : 0;
        return (
          <div key={criterion.label}>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium">{criterion.label}</span>
              <span>{formatScore(criterion.success)}</span>
            </div>
            <div className="mt-1 h-3 rounded bg-slate-100">
              {typeof criterion.success === "number" ? (
                <div className="h-3 rounded bg-slate-900" style={{ width: `${width}%` }} />
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}
