import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { apiRequest } from "../api";
import { publishCatalog, readCatalog, subscribeCatalog } from "../catalog";
import { downloadCsv, performanceToCsv } from "../csvExport";
import AnimatedNumber from "../components/AnimatedNumber";
import CsatMeter from "../components/CsatMeter";
import DotRow from "../components/DotRow";
import ScoreMeter from "../components/ScoreMeter";
import PageHeader from "../components/PageHeader";
import Skeleton from "../components/Skeleton";
import {
  REPORT_EMPTY,
  criterionHeadline,
  criterionMarked,
  formatDeviation,
  formatPercent,
  formatScore,
  formatSeconds,
  formatSummaryClipboard,
  knockoutCount,
  placeUnscoredLast,
  rollingRange,
  rubricBarPercent,
  sameIdentity,
  shareOfCount,
  sortCriteria,
  targetGapSentence,
} from "../present";

const POLL_MS = 15000;

export default function PerformancePage() {
  const { user } = useOutletContext();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const representativeId = params.get("representativeId") ?? "";
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [coaching, setCoaching] = useState(null);
  const [coachingError, setCoachingError] = useState("");
  const [coachingBusy, setCoachingBusy] = useState(false);
  const [questions, setQuestions] = useState([]);
  const [catalogCalls, setCatalogCalls] = useState(() => readCatalog().calls);
  const [copyNotice, setCopyNotice] = useState("");
  const refreshRef = useRef(() => {});

  function setRepresentativeId(value) {
    const next = new URLSearchParams(params);
    if (value) {
      next.set("representativeId", value);
    } else {
      next.delete("representativeId");
    }
    setParams(next);
    setCoaching(null);
    setCoachingError("");
  }

  useEffect(() => subscribeCatalog((snapshot) => setCatalogCalls(snapshot.calls)), []);

  useEffect(() => {
    let active = true;
    user
      .getIdToken()
      .then((token) => apiRequest("/api/questions", { token }))
      .then((items) => {
        if (active) {
          setQuestions(Array.isArray(items) ? items : []);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => {
    if (!report?.representatives) {
      return;
    }
    publishCatalog({
      representatives: report.representatives.map((item) => ({
        representativeId: item.representativeId,
        fullName: item.name,
      })),
    });
  }, [report]);

  useEffect(() => {
    let active = true;
    let requestId = 0;
    let inFlight = false;
    let timer = 0;

    function performancePath(includeCriteria) {
      const query = new URLSearchParams();
      if (representativeId) {
        query.set("representativeId", representativeId);
      }
      if (dateFrom) {
        query.set("from", dateFrom);
      }
      if (dateTo) {
        query.set("to", dateTo);
      }
      if (!includeCriteria) {
        query.set("includeCriteria", "false");
      }
      const text = query.toString();
      return text ? `/api/performance?${text}` : "/api/performance";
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

  const selected = report?.representatives.find((item) => item.representativeId === representativeId);
  const questionText = useMemo(() => {
    const map = new Map();
    for (const question of questions) {
      if (question?.questionId && question.text) {
        map.set(question.questionId, question);
      }
    }
    return map;
  }, [questions]);
  const criteria = useMemo(
    () =>
      (report?.criteria ?? []).map((item) => ({
        ...item,
        text: questionText.get(item.questionId)?.text || "",
        knockout: questionText.get(item.questionId)?.knockout === true,
      })),
    [report, questionText],
  );
  const representativeRows = useMemo(
    () => placeUnscoredLast(report?.representatives ?? []),
    [report],
  );
  const violations = knockoutCount(catalogCalls, {
    representativeId,
    dateFrom,
    dateTo,
  });

  async function copySummary() {
    const text = formatSummaryClipboard(
      { ...report, criteria },
      { knockoutCount: violations },
    );
    try {
      await navigator.clipboard.writeText(text);
      setCopyNotice("Panoya kopyalandı");
    } catch {
      setCopyNotice("Kopyalanamadı");
    }
    window.setTimeout(() => setCopyNotice(""), 2000);
  }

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

  const chartCalls = (report?.calls ?? []).map((point) => {
    const named = report?.representatives?.find((item) => item.representativeId === point.representativeId);
    const source = catalogCalls.find((call) => call.callId === point.callId);
    return {
      ...point,
      representativeName: source?.representativeName || named?.name || point.representativeId,
      knockoutFailed: source?.knockoutFailed === true,
    };
  });
  const week = rollingRange(7);
  const month = rollingRange(30);

  return (
    <section>
      <PageHeader
        eyebrow="İnceleme"
        title="Performans"
        description="Kesinleşti durumundaki çağrıların ortalaması. CSAT puana girmez."
      />
      <div className="filter-surface mt-2 flex flex-wrap items-center gap-2">
        <label className="flex h-10 items-center gap-2 rounded-xl border border-line bg-canvas px-3 text-xs text-muted" htmlFor="performance-from">
          Başlangıç
          <input
            id="performance-from"
            type="date"
            value={dateFrom}
            onChange={(event) => setDateFrom(event.target.value)}
            className="bg-transparent text-sm text-ink"
          />
        </label>
        <label className="flex h-10 items-center gap-2 rounded-xl border border-line bg-canvas px-3 text-xs text-muted" htmlFor="performance-to">
          Bitiş
          <input
            id="performance-to"
            type="date"
            value={dateTo}
            onChange={(event) => setDateTo(event.target.value)}
            className="bg-transparent text-sm text-ink"
          />
        </label>
        <label className="sr-only" htmlFor="representative">
          Temsilci
        </label>
        <select
          id="representative"
          value={representativeId}
          onChange={(event) => setRepresentativeId(event.target.value)}
          className="h-10 rounded-xl border border-line bg-canvas px-3 text-sm text-ink"
        >
          <option value="">Tüm şirket</option>
          {(report?.representatives ?? []).map((item) => (
            <option key={item.representativeId} value={item.representativeId}>
              {sameIdentity(item.name, item.representativeId) ? item.name : `${item.name} (${item.representativeId})`}
            </option>
          ))}
        </select>
        <button
          type="button"
          className={`chip h-10 px-3 text-sm ${dateFrom === week.from && dateTo === week.to ? "is-on" : ""}`}
          onClick={() => {
            setDateFrom(week.from);
            setDateTo(week.to);
          }}
        >
          Son 7 Gün
        </button>
        <button
          type="button"
          className={`chip h-10 px-3 text-sm ${dateFrom === month.from && dateTo === month.to ? "is-on" : ""}`}
          onClick={() => {
            setDateFrom(month.from);
            setDateTo(month.to);
          }}
        >
          Son 30 Gün
        </button>
        <button
          type="button"
          className={`chip h-10 px-3 text-sm ${!dateFrom && !dateTo ? "is-on" : ""}`}
          onClick={() => {
            setDateFrom("");
            setDateTo("");
          }}
        >
          Tüm Zamanlar
        </button>
        <button
          type="button"
          onClick={() => {
            setDateFrom("");
            setDateTo("");
          }}
          className="btn-ghost h-10"
        >
          Temizle
        </button>
        <button
          type="button"
          onClick={() => refreshRef.current()}
          disabled={refreshing}
          aria-label="Yenile"
          className="grid size-10 place-items-center rounded-full border border-line text-ink disabled:opacity-60"
        >
          <RefreshCw size={16} aria-hidden="true" />
        </button>
      </div>
      {!dateFrom && !dateTo ? (
        <p className="mt-2 text-xs text-muted">Tüm birikmiş kayıtlar gösteriliyor</p>
      ) : null}


      {pageError ? (
        <p className="mt-4 text-sm text-danger" role="alert">
          {pageError}
        </p>
      ) : null}
      {loading ? <Skeleton /> : null}

      {!loading && report ? (
        <div className="mt-6 flex flex-col gap-6">
          <section className="stagger grid gap-3 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,0.8fr)]">
            <article className="panel glass-card p-5">
              <div className="flex items-start justify-between gap-3">
                <p className="text-xs text-muted">Şirket ortalaması</p>
                <button type="button" className="btn-ghost h-10" onClick={copySummary}>
                  Özeti kopyala
                </button>
              </div>
              {copyNotice ? (
                <p className="mt-2 text-sm text-ink" role="status">
                  {copyNotice}
                </p>
              ) : null}
              <div className="mt-2">
                <ScoreMeter score={report.companyAverage} empty={REPORT_EMPTY} hero colored target={85} />
              </div>
              {typeof report.companyAverage === "number" ? (
                <p className="mt-2 text-sm text-ink">{targetGapSentence(report.companyAverage)}</p>
              ) : null}
              <p className="mt-2 text-xs text-muted">{report.companyEligibleCallCount} kesin değerlendirme</p>
            </article>
            <article className="panel glass-card flex flex-col justify-between p-5">
              <p className="text-xs text-muted">Ortalama CSAT</p>
              <div className="mt-3">
                <CsatMeter
                  average={report.companyCsatAverage}
                  voteCount={report.companyCsatVoteCount}
                  empty={REPORT_EMPTY}
                  showSample
                />
              </div>
              <p className="mt-2 text-xs text-muted">{report.companyCsatRatedCallCount ?? 0} oylu çağrı</p>
              <p className={`mt-4 text-sm ${(report.companyCsatMismatchCount ?? 0) > 0 ? "text-warning" : "text-muted"}`}>
                Rubrik–CSAT uyumsuzluğu{" "}
                <AnimatedNumber value={report.companyCsatMismatchCount ?? 0} format={(value) => String(Math.round(value))} className="font-semibold text-ink" />
                {shareOfCount(report.companyCsatMismatchCount ?? 0, report.companyEligibleCallCount) !== null ? (
                  <span className="font-semibold text-ink">
                    {" "}
                    ({formatPercent(shareOfCount(report.companyCsatMismatchCount ?? 0, report.companyEligibleCallCount))})
                  </span>
                ) : null}
              </p>
            </article>
          </section>

          {selected ? (
            <section className="panel p-4">
              <p className="text-xs text-muted">Seçili temsilci</p>
              <div className="mt-2 flex flex-wrap items-end justify-between gap-4">
                <ScoreMeter score={selected.average} empty={REPORT_EMPTY} colored target={85} />
                <CsatMeter average={selected.csatAverage} voteCount={selected.csatVoteCount} showSample />
              </div>
              <p className="mt-2 text-xs text-muted">{selected.eligibleCallCount} kesin değerlendirme</p>
            </section>
          ) : null}

          {representativeId ? (
            <section className="panel p-4">
              <h2 className="text-base font-semibold">AI Koçluk Özeti</h2>
              <p className="mt-1 text-sm text-muted">
                Seçili temsilcinin son kesin çağrılarından kısa bir koçluk notu üretir. Kayıtlar değişmediyse önceki not gösterilir.
              </p>
              <button
                type="button"
                onClick={() => requestCoaching(representativeId)}
                disabled={coachingBusy}
                className="btn-primary mt-3 disabled:opacity-60"
              >
                {coachingBusy ? "Oluşturuluyor" : "AI Koçluk Özeti Oluştur"}
              </button>
              {coachingError ? (
                <p className="mt-3 text-sm text-danger" role="alert">
                  {coachingError}
                </p>
              ) : null}
              {coaching ? (
                <div className="mt-3">
                  <ul className="list-disc space-y-1 pl-5 text-sm">
                    {coaching.actions.map((action) => (
                      <li key={action}>{action}</li>
                    ))}
                  </ul>
                  <p className="mt-2 text-xs text-muted">
                    {coaching.cached ? "Kayıtlı özet" : "Yeni özet"} · {coaching.coachingSourceCallIds.length} çağrı
                  </p>
                </div>
              ) : null}
            </section>
          ) : null}

          <section className="panel rounded-3xl p-4">
            <h2 className="text-base font-semibold">Ölçüt Çubukları</h2>
            <p className="mt-1 text-xs text-muted">En zayıf ölçütler</p>
            {criteria.length === 0 ? (
              <p className="mt-3 text-sm text-muted">{REPORT_EMPTY}</p>
            ) : (
              <CriterionChart criteria={criteria} />
            )}
          </section>

          <section className="panel p-4">
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold">Temsilciler</h2>
                <p className="mt-1 text-xs text-muted">Çubuk kalite ortalamasıdır. İşaret 85,0 hedeftir. Yıldızlar müşteri puanıdır.</p>
              </div>
              <button
                type="button"
                onClick={() => downloadCsv("performans-temsilciler.csv", performanceToCsv(report.representatives))}
                disabled={report.representatives.length === 0}
                className="rounded-xl border border-line px-4 py-2 text-sm disabled:opacity-60"
              >
                CSV indir
              </button>
            </div>
            {report.representatives.length === 0 ? (
              <p className="mt-3 text-sm text-muted">{REPORT_EMPTY}</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="min-w-full text-left text-sm">
                  <thead className="border-b border-line text-xs text-muted">
                    <tr>
                      <th className="py-2 pr-4 font-medium">Temsilci</th>
                      <th className="py-2 pr-4 font-medium">Uygun çağrı</th>
                      <th className="py-2 pr-4 font-medium">Ortalama</th>
                      <th className="py-2 pr-4 font-medium">Ort. CSAT</th>
                      <th className="py-2 font-medium">Uyumsuzluk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {representativeRows.map((item) => {
                      const empty = typeof item.average !== "number";
                      return (
                        <tr
                          key={item.representativeId}
                          role="link"
                          tabIndex={0}
                          className={`cursor-pointer border-b border-line last:border-0 ${
                            empty ? "opacity-50" : ""
                          } ${item.representativeId === representativeId ? "bg-raised" : ""}`}
                          onClick={() => navigate(`/calls?representativeId=${encodeURIComponent(item.representativeId)}`)}
                          onKeyDown={(event) => {
                            if (event.key === "Enter" || event.key === " ") {
                              event.preventDefault();
                              navigate(`/calls?representativeId=${encodeURIComponent(item.representativeId)}`);
                            }
                          }}
                        >
                          <td className="py-2 pr-4">
                            <p>{item.name}</p>
                            {empty || sameIdentity(item.name, item.representativeId) ? null : (
                              <span className="mt-0.5 block text-xs text-muted">{item.representativeId}</span>
                            )}
                          </td>
                          <td className="py-2 pr-4 tabular-nums">{empty ? "—" : item.eligibleCallCount}</td>
                          <td className="py-2 pr-4">
                            {empty ? "—" : <ScoreMeter score={item.average} empty="—" inline colored target={85} />}
                          </td>
                          <td className="py-2 pr-4">
                            {empty ? "—" : <CsatMeter average={item.csatAverage} voteCount={item.csatVoteCount} empty="—" />}
                          </td>
                          <td className="py-2 tabular-nums">
                            {empty
                              ? "—"
                              : `${item.csatMismatchCount ?? 0}${
                                  shareOfCount(item.csatMismatchCount ?? 0, item.eligibleCallCount) !== null
                                    ? ` (${formatPercent(shareOfCount(item.csatMismatchCount ?? 0, item.eligibleCallCount))})`
                                    : ""
                                }`}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="panel p-4">
            <h2 className="text-base font-semibold">Çağrı puanları</h2>
            {report.calls.length === 0 ? (
              <p className="mt-3 text-sm text-muted">{REPORT_EMPTY}</p>
            ) : (
              <DotRow calls={chartCalls} />
            )}
          </section>

          <details className="panel p-4">
            <summary className="cursor-pointer text-base font-semibold">Sistem & Kalibrasyon Ölçümü</summary>
            <p className="mt-2 max-w-3xl text-sm text-muted">
              Kesinleşti durumundaki çağrıların karar uyumu ve işlem süresi. Bu sayılar kalite puanına girmez.
            </p>
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-xs text-muted">Karar uyum oranı</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.calibrationCallCount > 0 ? formatPercent(report.decisionAgreementRate) : "Ölçüm yok"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted">Değiştirilen madde sayısı</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.calibrationCallCount > 0 ? report.changedItemCount : "Ölçüm yok"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted">Ortalama puan sapması</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.calibrationCallCount > 0 ? formatDeviation(report.averageScoreDeviation) : "Ölçüm yok"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted">Ölçülen çağrı</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.measuredCallCount > 0 ? report.measuredCallCount : "Ölçüm yok"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted">Medyan aktif işlem süresi</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.measuredCallCount > 0 ? formatSeconds(report.medianActiveSeconds) : "Ölçüm yok"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted">15 dakikayı aşan işlem</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.measuredCallCount > 0 ? `${report.nfr10ExceededCount} / ${report.measuredCallCount}` : "Ölçüm yok"}
                </p>
              </div>
            </div>
            <p className="mt-3 text-xs text-muted">15 dakikayı aşan işlemler ayrıca sayılır. Süre puana girmez.</p>
          </details>
        </div>
      ) : null}
    </section>
  );
}

function CriterionChart({ criteria }) {
  const rows = sortCriteria(criteria);
  return (
    <div className="mt-3 flex flex-col gap-3">
      {rows.map((criterion, index) => {
        const percent = rubricBarPercent(criterion.success);
        const marked = criterion.knockout === true || criterionMarked(criterion.label);
        const headline = criterionHeadline(criterion);
        return (
          <div key={criterion.label} className={marked ? "border-l-2 border-danger pl-2" : ""}>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span>
                <span className="font-medium">{headline}</span>
                {criterion.text ? <span className="mt-0.5 block text-xs text-muted">{criterion.label}</span> : null}
              </span>
              <span className="tabular-nums text-muted">{formatScore(criterion.success, REPORT_EMPTY)}</span>
            </div>
            {percent === null ? null : (
              <ScoreMeter score={criterion.success} delay={index * 40} barOnly colored target={85} />
            )}
          </div>
        );
      })}
    </div>
  );
}
