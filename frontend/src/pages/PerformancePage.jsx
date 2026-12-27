import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { ChevronDown, RefreshCw, Sparkles } from "lucide-react";
import { apiRequest } from "../api";
import { publishCatalog, subscribeCatalog } from "../catalog";
import { downloadCsv, performanceToCsv } from "../csvExport";
import AnimatedNumber from "../components/AnimatedNumber";
import CsatMeter from "../components/CsatMeter";
import RepresentativePerformanceChart, {
  RepresentativeCallScores,
} from "../components/RepresentativePerformanceChart";
import ScoreMeter from "../components/ScoreMeter";
import InfoTip from "../components/InfoTip";
import PageHeader from "../components/PageHeader";
import PanelHeading from "../components/PanelHeading";
import Skeleton from "../components/Skeleton";
import {
  REPORT_EMPTY,
  clampIsoDayToToday,
  criterionHeadline,
  criterionMarked,
  formatPercent,
  formatScore,
  formatMinutesSeconds,
  placeUnscoredLast,
  rollingRange,
  rubricBarPercent,
  sameIdentity,
  shareOfCount,
  sortCriteria,
  scoreThreshold,
  targetGapSentence,
  todayIsoDay,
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
  const [catalogCalls, setCatalogCalls] = useState([]);
  const refreshRef = useRef(() => {});

  function setRepresentativeId(value) {
    const next = new URLSearchParams(params);
    if (value) {
      next.set("representativeId", value);
    } else {
      next.delete("representativeId");
    }
    setParams(next, { replace: true });
    setCoaching(null);
    setCoachingError("");
  }

  function clearPerformanceFilters() {
    setDateFrom("");
    setDateTo("");
    setRepresentativeId("");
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
    let controller = null;
    const skeleton = report === null;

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
      controller?.abort();
      controller = new AbortController();
      const { signal } = controller;
      const id = ++requestId;
      inFlight = true;
      if (showLoading) {
        setLoading(true);
      }
      return user
        .getIdToken()
        .then((token) => apiRequest(performancePath(includeCriteria), { token, signal }))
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
          if (error?.name === "AbortError") {
            return;
          }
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

    function loadWithCriteria(options) {
      return load(false, options).then(() => {
        if (active) {
          return load(true, options);
        }
        return undefined;
      });
    }

    function onVisibility() {
      if (document.visibilityState === "visible") {
        loadWithCriteria({ notifyError: true });
        startPolling();
        return;
      }
      stopPolling();
    }

    refreshRef.current = () => {
      setRefreshing(true);
      loadWithCriteria({ notifyError: true }).finally(() => {
        if (active) {
          setRefreshing(false);
        }
      });
    };

    if (!skeleton) {
      setRefreshing(true);
    }
    load(false, { showLoading: skeleton })
      .then(() => {
        if (active) {
          return load(true);
        }
        return undefined;
      })
      .finally(() => {
        if (active && !skeleton) {
          setRefreshing(false);
        }
      });
    startPolling();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      controller?.abort();
      stopPolling();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [user, representativeId, dateFrom, dateTo]);

  const selected = report?.representatives.find((item) => item.representativeId === representativeId);
  const repFilterActive = Boolean(representativeId && selected);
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
        description="Tamamlanmış ve kesinleşmiş çağrılardan hesaplanan kalite ortalaması. Müşteri oyu (CSAT) bu puana karışmaz."
      />
      <div className="filter-surface mt-2 flex flex-wrap items-center gap-2">
        <label className="flex h-10 items-center gap-2 rounded-xl border border-line bg-canvas px-3 text-xs text-muted" htmlFor="performance-from">
          Başlangıç
          <input
            id="performance-from"
            type="date"
            value={dateFrom}
            max={todayIsoDay()}
            onChange={(event) => setDateFrom(clampIsoDayToToday(event.target.value))}
            className="bg-transparent text-sm text-ink"
          />
        </label>
        <label className="flex h-10 items-center gap-2 rounded-xl border border-line bg-canvas px-3 text-xs text-muted" htmlFor="performance-to">
          Bitiş
          <input
            id="performance-to"
            type="date"
            value={dateTo}
            max={todayIsoDay()}
            onChange={(event) => setDateTo(clampIsoDayToToday(event.target.value))}
            className="bg-transparent text-sm text-ink"
          />
        </label>
        <label className="sr-only" htmlFor="representative">
          Temsilci
        </label>
        <div className="select-control">
          <select
            id="representative"
            value={representativeId}
            onChange={(event) => setRepresentativeId(event.target.value)}
            className="field control h-10 min-w-[10.5rem] text-sm"
          >
            <option value="">Tüm şirket</option>
            {(report?.representatives ?? []).map((item) => (
              <option key={item.representativeId} value={item.representativeId}>
                {sameIdentity(item.name, item.representativeId) ? item.name : `${item.name} (${item.representativeId})`}
              </option>
            ))}
          </select>
          <ChevronDown className="select-chevron" aria-hidden="true" />
        </div>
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
        <button type="button" onClick={clearPerformanceFilters} className="btn-ghost h-10">
          Temizle
        </button>
        <button
          type="button"
          onClick={() => refreshRef.current()}
          disabled={refreshing}
          aria-label="Yenile"
          className="icon-btn size-10 disabled:opacity-60"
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
        <div
          className={`mt-6 flex flex-col gap-6 transition-opacity duration-150 ${refreshing ? "pointer-events-none opacity-60" : ""}`}
          aria-busy={refreshing}
        >
          {repFilterActive && selected ? (
            <div className="rounded-xl border border-line bg-canvas px-4 py-3 text-sm text-ink">
              <span className="font-medium">Temsilci filtresi aktif:</span> {selected.name}
            </div>
          ) : null}

          <section className="grid gap-3 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,0.8fr)]">
            <article className="panel glass-card p-5">
              <PanelHeading
                as="p"
                title="Şirket ortalaması"
                titleClassName="text-xs font-medium text-muted"
                badge={repFilterActive ? <CompanyScopeBadge /> : null}
                tip="Seçtiğiniz tarihlerdeki kesin kalite puanlarının ortalaması."
              />
              <div className="mt-2">
                <ScoreMeter score={report.companyAverage} empty={REPORT_EMPTY} hero colored target={85} />
              </div>
              {typeof report.companyAverage === "number" ? (
                <p className="mt-2 text-sm text-ink">{targetGapSentence(report.companyAverage)}</p>
              ) : null}
              <p className="mt-2 text-xs text-muted">{report.companyEligibleCallCount} kesin değerlendirme</p>
            </article>
            <article className="panel glass-card flex flex-col justify-between p-5">
              <PanelHeading
                as="p"
                title="Ortalama CSAT"
                titleClassName="text-xs font-medium text-muted"
                badge={repFilterActive ? <CompanyScopeBadge /> : null}
                tip="Müşteri memnuniyet oylarının ortalaması (1–5)."
              />
              <div className="mt-3">
                <CsatMeter
                  average={report.companyCsatAverage}
                  voteCount={report.companyCsatVoteCount}
                  empty={REPORT_EMPTY}
                />
              </div>
              <p className="mt-2 text-xs text-muted">{report.companyCsatRatedCallCount ?? 0} oylu çağrı</p>
              <div className="mt-4">
                <div className="flex flex-wrap items-center gap-1.5">
                  <MetricHint
                    label="Rubrik–CSAT uyumsuzluğu"
                    tip="Kalite puanı ile müşteri oyunun uyuşmadığı çağrılar."
                    labelClassName={(report.companyCsatMismatchCount ?? 0) > 0 ? "text-warning text-sm" : "text-muted text-sm"}
                    tipAlign="end"
                    tipPlacement="below"
                  />
                </div>
                <p className={`mt-1 text-sm ${(report.companyCsatMismatchCount ?? 0) > 0 ? "text-warning" : "text-muted"}`}>
                  <AnimatedNumber
                    value={report.companyCsatMismatchCount ?? 0}
                    format={(value) => String(Math.round(value))}
                    className="font-semibold text-ink"
                  />
                  {shareOfCount(report.companyCsatMismatchCount ?? 0, report.companyEligibleCallCount) !== null ? (
                    <span className="font-semibold text-ink">
                      {" "}
                      ({formatPercent(shareOfCount(report.companyCsatMismatchCount ?? 0, report.companyEligibleCallCount))})
                    </span>
                  ) : null}
                </p>
                {report.companyEligibleCallCount > 0 ? (
                  <p className="mt-0.5 text-[11px] text-muted">
                    {report.companyCsatMismatchCount ?? 0}/{report.companyEligibleCallCount} çağrı
                  </p>
                ) : null}
              </div>
            </article>
          </section>

          {report.calibrationCallCount > 0 ? (
            <section className="panel p-4">
              <PanelHeading
                title="Kalibrasyon"
                titleClassName="text-sm font-semibold"
                badge={repFilterActive ? <CompanyScopeBadge /> : null}
                tip="Yapay zekâ önerileri ile düzeltmelerinizin özeti."
              />
              <div className="mt-4 grid gap-6 sm:grid-cols-2">
                <div className="rounded-xl border border-line bg-canvas/60 px-4 py-3">
                  <MetricHint
                    label="Karar uyum oranı"
                    tip="Düzeltmediğiniz maddelerde yapay zekâ ile örtüşme oranı."
                    tipAlign="start"
                  />
                  <p
                    className={`mt-2 text-2xl font-semibold tabular-nums ${calibrationAgreementTone(report.decisionAgreementRate)}`}
                  >
                    {report.calibrationCallCount > 0 ? formatPercent(report.decisionAgreementRate) : "Ölçüm yok"}
                  </p>
                </div>
                <div className="rounded-xl border border-line bg-canvas/60 px-4 py-3">
                  <MetricHint
                    label="Değiştirilen madde sayısı"
                    tip="Yapay zekâdan farklı işaretlediğiniz madde sayısı."
                    tipAlign="start"
                  />
                  <p className="mt-2 text-2xl font-semibold tabular-nums text-ink">
                    {report.calibrationCallCount > 0 ? report.changedItemCount : "Ölçüm yok"}
                  </p>
                </div>
              </div>
            </section>
          ) : (
            <section className="panel p-4">
              <PanelHeading
                title="Kalibrasyon"
                titleClassName="text-sm font-semibold"
                badge={repFilterActive ? <CompanyScopeBadge /> : null}
                tip="Yapay zekâ önerileri ile düzeltmelerinizin özeti."
              />
              <p className="mt-3 text-sm text-muted">Ölçüm yok</p>
            </section>
          )}

          {repFilterActive && selected ? (
            <section className="panel p-4">
              <PanelHeading
                title="AI Koçluk Özeti"
                titleClassName="text-sm font-semibold"
                tip="Sık görülen zayıf noktalar için kısa gelişim önerileri."
              />
              {coachingError ? (
                <p className="mt-3 text-sm text-danger" role="alert">
                  {coachingError}
                </p>
              ) : null}
              {coaching ? (
                <>
                  <CoachingSummaryCard coaching={coaching} representativeName={selected.name} />
                  <button
                    type="button"
                    onClick={() => requestCoaching(representativeId)}
                    disabled={coachingBusy}
                    className="btn-ghost mt-3 h-9 disabled:opacity-60"
                  >
                    {coachingBusy ? "Yenileniyor…" : "Özeti yenile"}
                  </button>
                </>
              ) : coachingBusy ? (
                <p className="mt-3 text-sm text-muted">Oluşturuluyor…</p>
              ) : coachingError ? null : (
                <>
                  <button
                    type="button"
                    onClick={() => requestCoaching(representativeId)}
                    disabled={coachingBusy}
                    className="btn-primary mt-3 disabled:opacity-60"
                  >
                    Koçluk planı oluştur
                  </button>
                  <p className="mt-3 text-sm text-muted">{selected.name} için koçluk önerisi üretmek üzere tıklayın.</p>
                </>
              )}
            </section>
          ) : null}

          <section className="panel p-4">
            <PanelHeading
              title="Soru başına puan"
              titleClassName="text-base font-semibold"
              tip="Her soru için Evet yanıtının yüzdesi."
            />
            <p className="mt-1 text-sm text-muted">
              {repFilterActive && selected
                ? `${selected.eligibleCallCount} kesin çağrı üzerinden`
                : `Tüm şirket — ${report.companyEligibleCallCount} kesin çağrı`}
            </p>
            {criteria.length === 0 ? (
              <p className="mt-3 text-sm text-muted">{REPORT_EMPTY}</p>
            ) : (
              <CriterionChart criteria={criteria} />
            )}
          </section>

          <section className="panel overflow-visible p-4">
            <PanelHeading
              title="Temsilciler"
              titleClassName="text-base font-semibold"
              tip="Temsilci ortalamaları; satıra tıklayınca filtrelenir."
              actions={
                <button
                  type="button"
                  onClick={() => downloadCsv("performans-temsilciler.csv", performanceToCsv(report.representatives))}
                  disabled={report.representatives.length === 0}
                  className="btn-ghost h-10 disabled:opacity-60"
                >
                  CSV indir
                </button>
              }
            />
            {report.representatives.length === 0 ? (
              <p className="mt-3 text-sm text-muted">{REPORT_EMPTY}</p>
            ) : (
              <RepresentativePerformanceChart
                rows={representativeRows}
                activeId={representativeId}
                onSelect={(id) => setRepresentativeId(representativeId === id ? "" : id)}
                onOpenCalls={(id) => navigate(`/calls?representativeId=${encodeURIComponent(id)}`)}
              />
            )}
            {representativeId && chartCalls.length > 0 ? (
              <RepresentativeCallScores calls={chartCalls} representativeName={selected?.name} />
            ) : null}
          </section>

          <section className="panel overflow-visible p-4">
            <PanelHeading
              title="İşlem süresi"
              titleClassName="text-base font-semibold"
              badge={repFilterActive ? <CompanyScopeBadge /> : null}
              tip="Kayıt süresi ve sistemde işlenme süresi."
            />
            <div className="mt-4 grid gap-4 sm:grid-cols-3 sm:items-start">
              <div>
                <MetricHint
                  label="Ölçülen çağrı"
                  tip="Süre kaydı olan çağrı sayısı."
                  tipAlign="start"
                />
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.measuredCallCount > 0 ? report.measuredCallCount : "Ölçüm yok"}
                </p>
              </div>
              <div className="text-center">
                <MetricHint
                  label="Ortalama çağrı uzunluğu"
                  tip="Seçtiğiniz tarihlerdeki çağrı kayıtlarının ortalama süresi."
                  tipAlign="center"
                  className="justify-center"
                />
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.recordingMeasuredCallCount > 0
                    ? formatMinutesSeconds(report.averageRecordingDurationSeconds)
                    : "Ölçüm yok"}
                </p>
              </div>
              <div className="sm:text-right">
                <MetricHint
                  label="Ortalama işlem süresi"
                  tip="Seçtiğiniz tarihlerde çağrıların sistemde işlenmesinin ortalama süresi."
                  tipAlign="end"
                  className="sm:justify-end"
                />
                <p
                  className={`mt-1 text-xl font-semibold tabular-nums ${processingActiveTone(
                    report.averageActiveSeconds,
                    report.averageRecordingDurationSeconds,
                  )}`}
                >
                  {report.measuredCallCount > 0 ? formatMinutesSeconds(report.averageActiveSeconds) : "Ölçüm yok"}
                </p>
              </div>
            </div>
          </section>
        </div>
      ) : null}
    </section>
  );
}

function CompanyScopeBadge() {
  return (
    <span className="scope-badge" title="Tüm şirket (temsilci filtresinden bağımsız).">
      Şirket geneli
    </span>
  );
}

function processingActiveTone(activeSeconds, recordingSeconds) {
  if (
    typeof activeSeconds !== "number" ||
    typeof recordingSeconds !== "number" ||
    Number.isNaN(activeSeconds) ||
    Number.isNaN(recordingSeconds) ||
    recordingSeconds <= 0
  ) {
    return "";
  }
  return activeSeconds < recordingSeconds ? "text-positive" : "";
}

function MetricHint({
  label,
  tip,
  labelClassName = "text-muted",
  tipAlign = "start",
  tipPlacement = "above",
  className = "",
}) {
  return (
    <div className={`flex items-center gap-1.5 ${className}`.trim()}>
      <p className={`text-xs ${labelClassName}`}>{label}</p>
      <InfoTip label={label} align={tipAlign} placement={tipPlacement}>
        {tip}
      </InfoTip>
    </div>
  );
}

function calibrationAgreementTone(rate) {
  const tone = scoreThreshold(rate);
  if (tone === "success") {
    return "text-positive";
  }
  if (tone === "warning") {
    return "text-warning";
  }
  if (tone === "danger") {
    return "text-danger";
  }
  return "text-ink";
}

function coachingNoticeText(coaching) {
  if (!coaching) {
    return null;
  }
  const kind = coaching.noticeKind;
  if (kind && kind !== "none") {
    return typeof coaching.coachingSummary === "string" ? coaching.coachingSummary.trim() || null : null;
  }
  if (coaching.diagnosis || (Array.isArray(coaching.actions) && coaching.actions.length > 0)) {
    return null;
  }
  const text = coaching.coachingSummary;
  return typeof text === "string" && text.trim() ? text.trim() : null;
}

function coachingStatCaption(item) {
  if (item.yesCount > item.noCount) {
    return `${item.yesCount} Evet`;
  }
  if (item.noCount > item.yesCount) {
    return `${item.noCount} Hayır`;
  }
  if (item.noCount > 0) {
    return `${item.noCount} Hayır`;
  }
  return `${item.yesCount} Evet`;
}

function coachingStatChipTone(item) {
  if (item.yesCount > item.noCount) {
    return "strength";
  }
  if (item.noCount > item.yesCount) {
    return "growth";
  }
  return "neutral";
}

function CoachingStatGroups({ stats }) {
  const growth = stats.filter((item) => item.noCount > item.yesCount);
  const strength = stats.filter((item) => item.yesCount > item.noCount);
  const neutral = stats.filter((item) => item.noCount === item.yesCount && item.noCount > 0);
  return (
    <div className="coaching-card__stat-groups">
      {growth.length > 0 ? (
        <CoachingStatRow label="Gelişim alanı" items={growth} />
      ) : null}
      {neutral.length > 0 ? <CoachingStatRow label="Takip edilen" items={neutral} /> : null}
      {strength.length > 0 ? <CoachingStatRow label="Güçlü yön" items={strength} /> : null}
    </div>
  );
}

function CoachingStatRow({ label, items }) {
  return (
    <div className="coaching-card__stat-row">
      <p className="coaching-card__stat-heading">{label}</p>
      <ul className="coaching-card__chips">
        {items.map((item) => {
          const chipTone = coachingStatChipTone(item);
          const tip = `${item.shortLabel}: ${item.noCount} hayır, ${item.yesCount} evet`;
          return (
            <li
              key={`${label}-${item.shortLabel}-${item.noCount}-${item.yesCount}`}
              className={`coaching-card__chip coaching-card__chip--${chipTone}`}
              title={tip}
            >
              <span className="coaching-card__chip-label">{item.shortLabel}</span>
              <span className="coaching-card__chip-metric tabular-nums">{coachingStatCaption(item)}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function CoachingSummaryCard({ coaching, representativeName }) {
  const stats = Array.isArray(coaching?.stats) ? coaching.stats : [];
  const structured = Array.isArray(coaching?.actions) && coaching.actions.length > 0 && coaching.actions[0]?.examplePhrase;
  const diagnosis =
    typeof coaching?.diagnosis === "string" && coaching.diagnosis.trim() ? coaching.diagnosis.trim() : null;
  const weeklyGoal =
    typeof coaching?.weeklyGoal === "string" && coaching.weeklyGoal.trim() ? coaching.weeklyGoal.trim() : null;
  const notice = coachingNoticeText(coaching);
  const noticePositive = coaching?.noticeKind === "strong_performance";
  if (!diagnosis && !notice && !structured) {
    return null;
  }
  return (
    <div className="coaching-card mt-4">
      <div className="coaching-card__head">
        <Sparkles size={16} className="coaching-card__icon" aria-hidden="true" />
        <p className="text-sm font-semibold text-ink">
          {representativeName ? `${representativeName} · koçluk planı` : "Koçluk planı"}
        </p>
      </div>
      {notice ? (
        <p
          className={`coaching-card__notice${noticePositive ? " coaching-card__notice--positive" : ""}`}
        >
          {notice}
        </p>
      ) : (
        <>
          {diagnosis ? <p className="coaching-card__diagnosis">{diagnosis}</p> : null}
          {stats.length > 0 ? (
            <CoachingStatGroups stats={stats} />
          ) : null}
          {structured ? (
            <ol className="coaching-card__actions">
              {coaching.actions.map((action, index) => (
                <li key={`${index}-${action.title}`} className="coaching-card__action">
                  <p className="coaching-card__action-title">
                    <span className="coaching-card__step">{index + 1}</span>
                    {action.title}
                  </p>
                  <p className="coaching-card__action-detail">{action.detail}</p>
                  <div className="coaching-card__try">
                    <p className="coaching-card__try-label">Bunu dene</p>
                    <p className="coaching-card__try-quote">“{action.examplePhrase}”</p>
                  </div>
                  {Array.isArray(action.relatedCallIds) && action.relatedCallIds.length > 0 ? (
                    <div className="coaching-card__links">
                      <span className="coaching-card__links-label">Örnek çağrılar</span>
                      <span className="coaching-card__links-row">
                        {action.relatedCallIds.map((callId) => (
                          <Link
                            key={callId}
                            to={`/calls/${encodeURIComponent(callId)}`}
                            className="coaching-card__call-link"
                          >
                            {callId}
                          </Link>
                        ))}
                      </span>
                    </div>
                  ) : null}
                </li>
              ))}
            </ol>
          ) : null}
          {weeklyGoal ? (
            <div className="coaching-card__goal">
              <p className="coaching-card__goal-label">Haftalık hedef</p>
              <p className="coaching-card__goal-text">{weeklyGoal}</p>
            </div>
          ) : null}
        </>
      )}
      <p className="coaching-card__meta">
        {coaching.cached ? "Kayıtlı özet" : "Yeni özet"} · Son {coaching.coachingSourceCallIds?.length ?? 0} çağrı
        incelendi
      </p>
    </div>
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
          <div key={`${criterion.questionId}-${criterion.version}`} className={marked ? "border-l-2 border-danger pl-2" : ""}>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span>
                <span className="font-medium">{headline}</span>
                {criterion.text ? <span className="mt-0.5 block text-xs text-muted">{criterion.label}</span> : null}
              </span>
              <span className="tabular-nums text-muted">{formatScore(criterion.success, REPORT_EMPTY)}</span>
            </div>
            {percent === null ? null : (
              <ScoreMeter score={criterion.success} delay={Math.min(index * 40, 480)} barOnly colored target={85} />
            )}
          </div>
        );
      })}
    </div>
  );
}
