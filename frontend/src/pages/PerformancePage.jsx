import { useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";
import { downloadCsv, performanceToCsv } from "../csvExport";
import { sameIdentity } from "./CallsPage";

const EMPTY = "Gösterilecek veri yok";
const CSAT_EMPTY = "Henüz yok";
const POLL_MS = 15000;

function formatOneDecimal(score) {
  return score.toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

function formatScore(score) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return EMPTY;
  }
  return formatOneDecimal(score);
}

function formatCsat(average, voteCount) {
  if (typeof average !== "number" || Number.isNaN(average) || !voteCount) {
    return CSAT_EMPTY;
  }
  const votes = voteCount === 1 ? "1 oy" : `${voteCount} oy`;
  return `${formatOneDecimal(average)} / 5 (${votes})`;
}

function formatSeconds(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return EMPTY;
  }
  const text = value.toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  return `${text} sn`;
}

function formatPercent(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return EMPTY;
  }
  return `${formatOneDecimal(value)}%`;
}

function formatDeviation(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return EMPTY;
  }
  const text = formatOneDecimal(Math.abs(value));
  if (value > 0) {
    return `+${text}`;
  }
  if (value < 0) {
    return `-${text}`;
  }
  return text;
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
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [coaching, setCoaching] = useState(null);
  const [coachingError, setCoachingError] = useState("");
  const [coachingBusy, setCoachingBusy] = useState(false);
  const refreshRef = useRef(() => {});

  useEffect(() => {
    let active = true;
    let requestId = 0;
    let inFlight = false;
    let timer = 0;

    function performancePath(includeCriteria) {
      const params = new URLSearchParams();
      if (representativeId) {
        params.set("representativeId", representativeId);
      }
      if (dateFrom) {
        params.set("from", dateFrom);
      }
      if (dateTo) {
        params.set("to", dateTo);
      }
      if (!includeCriteria) {
        params.set("includeCriteria", "false");
      }
      const query = params.toString();
      return query ? `/api/performance?${query}` : "/api/performance";
    }

    function load(includeCriteria, { showLoading = false, notifyError = false } = {}) {
      if (inFlight && !showLoading && !notifyError) {
        return Promise.resolve();
      }
      const id = ++requestId;
      inFlight = true;
      if (showLoading) {
        setLoading(true);
      }
      return user
        .getIdToken()
        .then((token) => apiRequest(performancePath(includeCriteria), { token }))
        .then((body) => {
          if (!active || id !== requestId) {
            return;
          }
          setPageError("");
          setReport((current) => {
            if (body.criteriaIncluded === false && current) {
              return { ...body, criteria: current.criteria };
            }
            return body;
          });
        })
        .catch((error) => {
          if (!active || id !== requestId) {
            return;
          }
          if (showLoading || notifyError) {
            if (showLoading) {
              setReport(null);
            }
            setPageError(error.message || "Performans yüklenemedi.");
          }
        })
        .finally(() => {
          if (id === requestId) {
            inFlight = false;
          }
          if (active && showLoading) {
            setLoading(false);
          }
        });
    }

    function stopPolling() {
      window.clearInterval(timer);
      timer = 0;
    }

    function startPolling() {
      stopPolling();
      if (document.visibilityState !== "visible") {
        return;
      }
      timer = window.setInterval(() => {
        if (document.visibilityState === "visible") {
          load(false);
        }
      }, POLL_MS);
    }

    function onVisibility() {
      if (document.visibilityState === "visible") {
        load(true);
        startPolling();
        return;
      }
      stopPolling();
    }

    refreshRef.current = () => {
      setRefreshing(true);
      Promise.resolve(load(true, { notifyError: true })).finally(() => {
        if (active) {
          setRefreshing(false);
        }
      });
    };

    load(true, { showLoading: true });
    startPolling();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      stopPolling();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [user, representativeId, dateFrom, dateTo]);

  const selected = report?.representatives.find(
    (item) => item.representativeId === representativeId,
  );

  async function requestCoaching(repId) {
    setCoachingBusy(true);
    setCoachingError("");
    try {
      const token = await user.getIdToken();
      const body = await apiRequest(`/api/representatives/${repId}/coaching-summary`, {
        token,
        method: "POST",
      });
      setCoaching(body);
    } catch (error) {
      setCoachingError(error.message || "Koçluk özeti oluşturulamadı. Lütfen tekrar deneyin.");
    } finally {
      setCoachingBusy(false);
    }
  }

  return (
    <section>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Performans</h1>
        <button
          type="button"
          onClick={() => refreshRef.current()}
          disabled={refreshing}
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 disabled:opacity-60"
        >
          Yenile
        </button>
      </div>
      <p className="mt-2 max-w-3xl text-sm text-slate-600">
        Ortalama ve ölçütler yalnızca kesin değerlendirmelerden hesaplanır. Aynı tarihteki çağrılar ayrı
        gösterilir. Bir sorunun farklı sürümleri birleştirilmez.
      </p>

      <div className="mt-6 flex flex-wrap items-end gap-3">
        <label className="flex flex-col text-sm font-medium text-slate-800" htmlFor="performance-from">
          Başlangıç
          <input
            id="performance-from"
            type="date"
            value={dateFrom}
            onChange={(event) => setDateFrom(event.target.value)}
            className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal"
          />
        </label>
        <label className="flex flex-col text-sm font-medium text-slate-800" htmlFor="performance-to">
          Bitiş
          <input
            id="performance-to"
            type="date"
            value={dateTo}
            onChange={(event) => setDateTo(event.target.value)}
            className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-normal"
          />
        </label>
        <button
          type="button"
          onClick={() => {
            setDateFrom("");
            setDateTo("");
          }}
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800"
        >
          Temizle
        </button>
      </div>
      <p className="mt-2 max-w-3xl text-sm text-slate-600">
        Tarih aralığı, kesin ortalamayı, ölçütleri, CSAT, kalibrasyon ve işlem süresi kartlarını aynı
        pencerede daraltır. Aralıkta uygun çağrı yoksa ortalama gösterilmez.
      </p>

      <label className="mt-6 block text-sm font-medium text-slate-800" htmlFor="representative">
        Temsilci
      </label>
      <select
        id="representative"
        value={representativeId}
        onChange={(event) => {
          setRepresentativeId(event.target.value);
          setCoaching(null);
          setCoachingError("");
        }}
        className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
      >
        <option value="">Tüm şirket</option>
        {(report?.representatives ?? []).map((item) => (
          <option key={item.representativeId} value={item.representativeId}>
            {sameIdentity(item.name, item.representativeId)
              ? item.name
              : `${item.name} (${item.representativeId})`}
          </option>
        ))}
      </select>
      <p className="mt-2 max-w-3xl text-sm text-slate-600">
        Seçim çağrı puanlarını ve ölçütleri daraltır. Karşılaştırma grafiği ve temsilci tablosu tüm şirketi
        gösterir.
      </p>
      {representativeId ? (
        <section className="mt-4 max-w-3xl rounded-lg bg-white p-4 shadow-sm">
          <h2 className="text-lg font-semibold">AI koçluk özeti</h2>
          <p className="mt-1 text-sm text-slate-600">
            Özet yalnızca bu düğmeyle üretilir. Kaynak çağrılar değişmediyse kayıtlı özet kullanılır.
          </p>
          <button
            type="button"
            onClick={() => requestCoaching(representativeId)}
            disabled={coachingBusy}
            className="mt-3 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          >
            {coachingBusy ? "Oluşturuluyor" : "AI Koçluk Özeti Oluştur"}
          </button>
          {coachingError ? (
            <p className="mt-3 text-sm text-red-700" role="alert">
              {coachingError}
            </p>
          ) : null}
          {coaching ? (
            <div className="mt-3">
              <ul className="list-disc space-y-1 pl-5 text-sm text-slate-800">
                {coaching.actions.map((action) => (
                  <li key={action}>{action}</li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-slate-500">
                {coaching.cached ? "Kayıtlı özet" : "Yeni özet"} · {coaching.coachingSourceCallIds.length} çağrı
              </p>
            </div>
          ) : null}
        </section>
      ) : null}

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
            <dl className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <dt className="text-sm text-slate-500">Şirket ortalaması</dt>
                <dd className="mt-1 text-xl font-semibold">{formatScore(report.companyAverage)}</dd>
                <dd className="text-xs text-slate-500">
                  {report.companyEligibleCallCount} kesin değerlendirme
                </dd>
              </div>
              <div>
                <dt className="text-sm text-slate-500">Ortalama CSAT</dt>
                <dd className="mt-1 text-xl font-semibold">
                  {formatCsat(report.companyCsatAverage, report.companyCsatVoteCount)}
                </dd>
                <dd className="text-xs text-slate-500">
                  {report.companyCsatRatedCallCount ?? 0} oylu çağrı
                </dd>
              </div>
              <div>
                <dt className="text-sm text-slate-500">Rubrik–CSAT uyumsuzluğu</dt>
                <dd className="mt-1 text-xl font-semibold">{report.companyCsatMismatchCount ?? 0}</dd>
                <dd className="text-xs text-slate-500">uyumsuz çağrı</dd>
              </div>
              {selected ? (
                <div>
                  <dt className="text-sm text-slate-500">Seçili temsilci ortalaması</dt>
                  <dd className="mt-1 text-xl font-semibold">{formatScore(selected.average)}</dd>
                  <dd className="text-xs text-slate-500">{selected.eligibleCallCount} kesin değerlendirme</dd>
                  <dd className="mt-2 text-sm text-slate-700">
                    CSAT: {formatCsat(selected.csatAverage, selected.csatVoteCount)}
                  </dd>
                </div>
              ) : null}
            </dl>
          </section>

          <section className="rounded-lg bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold">İşlem Süresi & NFR-10 Gözlemevi</h2>
            <p className="mt-1 max-w-3xl text-sm text-slate-600">
              Şirketteki ölçülen çağrılar. Eşik 900 sn (15 dk). Bu kart puanı değiştirmez.
            </p>
            {report.measuredCallCount > 0 ? (
              <dl className="mt-3 grid gap-3 sm:grid-cols-3">
                <div>
                  <dt className="text-sm text-slate-500">Ölçülen çağrı</dt>
                  <dd className="mt-1 text-xl font-semibold">{report.measuredCallCount}</dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Medyan aktif işlem süresi</dt>
                  <dd className="mt-1 text-xl font-semibold">
                    {formatSeconds(report.medianActiveSeconds)}
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Eşiğin üstündeki çağrı</dt>
                  <dd className="mt-1 text-xl font-semibold">
                    {report.nfr10ExceededCount} / {report.measuredCallCount}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="mt-3 text-slate-600">Ölçüm yok</p>
            )}
          </section>

          <section className="rounded-lg bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold">AI ↔ İnsan Kalibrasyonu</h2>
            <p className="mt-1 max-w-3xl text-sm text-slate-600">
              Kesin değerlendirmelerdeki karar farkı. Uyum oranı ve puan sapması rubrik ortalamasına girmez.
            </p>
            {report.calibrationCallCount > 0 ? (
              <dl className="mt-3 grid gap-3 sm:grid-cols-3">
                <div>
                  <dt className="text-sm text-slate-500">Karar uyum oranı</dt>
                  <dd className="mt-1 text-xl font-semibold">
                    {formatPercent(report.decisionAgreementRate)}
                  </dd>
                  <dd className="text-xs text-slate-500">{report.calibrationCallCount} ölçülen çağrı</dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Değiştirilen madde sayısı</dt>
                  <dd className="mt-1 text-xl font-semibold">{report.changedItemCount}</dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Ortalama puan sapması</dt>
                  <dd className="mt-1 text-xl font-semibold">
                    {formatDeviation(report.averageScoreDeviation)}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="mt-3 text-slate-600">Ölçüm yok</p>
            )}
          </section>

          <section className="rounded-lg bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold">Şirket karşılaştırması</h2>
            <p className="mt-1 text-sm text-slate-600">
              Siyah çubuk rubrik ortalamasıdır, 0–100. Mavi çubuk müşteri yıldızını aynı yüksekliğe gerer. Gerçek
              yıldız tabloda ve çubuk etiketindedir.
            </p>
            {report.representatives.length === 0 ? (
              <p className="mt-3 text-slate-600">{EMPTY}</p>
            ) : (
              <ComparisonChart representatives={report.representatives} selectedId={representativeId} />
            )}
          </section>

          <section className="rounded-lg bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between gap-4">
              <h2 className="text-lg font-semibold">Temsilciler</h2>
              <button
                type="button"
                onClick={() => downloadCsv("performans-temsilciler.csv", performanceToCsv(report.representatives))}
                disabled={report.representatives.length === 0}
                className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 disabled:opacity-60"
              >
                CSV indir
              </button>
            </div>
            {report.representatives.length === 0 ? (
              <p className="mt-3 text-slate-600">{EMPTY}</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="min-w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="py-2 pr-4 font-medium">Temsilci</th>
                      <th className="py-2 pr-4 font-medium">Uygun çağrı</th>
                      <th className="py-2 pr-4 font-medium">Ortalama</th>
                      <th className="py-2 pr-4 font-medium">Ort. CSAT</th>
                      <th className="py-2 font-medium">Uyumsuzluk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.representatives.map((item) => (
                      <tr key={item.representativeId} className="border-b border-slate-100 last:border-0">
                        <td className="py-2 pr-4">
                          {item.name}
                          {sameIdentity(item.name, item.representativeId) ? null : (
                            <span className="mt-0.5 block text-xs text-slate-500">
                              {item.representativeId}
                            </span>
                          )}
                        </td>
                        <td className="py-2 pr-4">{item.eligibleCallCount}</td>
                        <td className="py-2 pr-4">{formatScore(item.average)}</td>
                        <td className="py-2 pr-4">{formatCsat(item.csatAverage, item.csatVoteCount)}</td>
                        <td className="py-2">{item.csatMismatchCount ?? 0}</td>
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

function ComparisonChart({ representatives, selectedId }) {
  const width = Math.max(640, representatives.length * 140);
  const height = 280;
  const padLeft = 36;
  const padRight = 16;
  const padTop = 16;
  const padBottom = 72;
  const plotHeight = height - padTop - padBottom;
  const plotWidth = width - padLeft - padRight;
  const groupWidth = plotWidth / representatives.length;
  const barWidth = Math.min(28, groupWidth * 0.28);
  const baseline = padTop + plotHeight;

  function barHeight(value) {
    const clamped = Math.max(0, Math.min(100, value));
    return (clamped / 100) * plotHeight;
  }

  return (
    <div className="mt-3 overflow-x-auto">
      <div className="mb-2 flex gap-4 text-sm text-slate-700">
        <span className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 bg-slate-900" />
          Rubrik ortalaması
        </span>
        <span className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 bg-sky-700" />
          CSAT ortalaması
        </span>
      </div>
      <svg
        role="img"
        aria-label="Şirketteki temsilcilerin rubrik ve CSAT ortalamaları"
        width={width}
        height={height}
        className="text-slate-700"
      >
        <line x1={padLeft} y1={padTop} x2={padLeft} y2={baseline} stroke="currentColor" />
        <line x1={padLeft} y1={baseline} x2={width - padRight} y2={baseline} stroke="currentColor" />
        <text x={4} y={padTop + 4} fontSize="11">
          100
        </text>
        <text x={12} y={baseline} fontSize="11">
          0
        </text>
        {representatives.map((item, index) => {
          const groupX = padLeft + groupWidth * index;
          const center = groupX + groupWidth / 2;
          const rubricHeight =
            typeof item.average === "number" ? barHeight(item.average) : 0;
          const csatScale =
            typeof item.csatAverage === "number" ? (item.csatAverage / 5) * 100 : null;
          const csatHeight = csatScale === null ? 0 : barHeight(csatScale);
          const rubricLabel = formatScore(item.average);
          const csatLabel = formatCsat(item.csatAverage, item.csatVoteCount);
          const hasScore = typeof item.average === "number" || typeof item.csatAverage === "number";
          const showId = !sameIdentity(item.name, item.representativeId);
          const selected = item.representativeId === selectedId;
          return (
            <g key={item.representativeId}>
              {selected ? (
                <rect
                  x={groupX + 4}
                  y={padTop}
                  width={Math.max(0, groupWidth - 8)}
                  height={plotHeight}
                  fill="none"
                  stroke="#0f172a"
                  strokeWidth="2"
                />
              ) : null}
              <rect x={groupX} y={padTop} width={groupWidth} height={plotHeight} fill="transparent">
                <title>{`${item.name}: rubrik ${rubricLabel}; CSAT ${csatLabel}`}</title>
              </rect>
              {typeof item.average === "number" ? (
                <rect
                  x={center - barWidth - 2}
                  y={baseline - rubricHeight}
                  width={barWidth}
                  height={rubricHeight}
                  fill="#0f172a"
                >
                  <title>{`Rubrik: ${rubricLabel}`}</title>
                </rect>
              ) : null}
              {csatScale !== null ? (
                <rect
                  x={center + 2}
                  y={baseline - csatHeight}
                  width={barWidth}
                  height={csatHeight}
                  fill="#0369a1"
                >
                  <title>{`CSAT: ${csatLabel}`}</title>
                </rect>
              ) : null}
              <text x={center} y={height - 40} fontSize="11" textAnchor="middle">
                {item.name}
              </text>
              {showId ? (
                <text x={center} y={height - 26} fontSize="11" textAnchor="middle">
                  {item.representativeId}
                </text>
              ) : null}
              {hasScore ? null : (
                <text x={center} y={showId ? height - 12 : height - 24} fontSize="11" textAnchor="middle">
                  {CSAT_EMPTY}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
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
