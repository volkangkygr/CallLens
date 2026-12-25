import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { ChevronDown, RefreshCw } from "lucide-react";
import { apiRequest } from "../api";
import { publishCatalog, readCatalog, subscribeCatalog } from "../catalog";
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
  formatDeviation,
  formatPercent,
  formatScore,
  formatMinutesSeconds,
  placeUnscoredLast,
  rollingRange,
  rubricBarPercent,
  sameIdentity,
  shareOfCount,
  sortCriteria,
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
  const [catalogCalls, setCatalogCalls] = useState(() => readCatalog().calls);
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

    load(false, { showLoading: true }).then(() => {
      if (active) {
        load(true);
      }
    });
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
        <div className="mt-6 flex flex-col gap-6">
          <section className="grid gap-3 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,0.8fr)]">
            <article className="panel glass-card p-5">
              <PanelHeading
                as="p"
                title="Şirket ortalaması"
                titleClassName="text-xs font-medium text-muted"
                tip="Seçili tarih aralığındaki kesin değerlendirmelerin rubrik puanı ortalaması. CSAT bu değere dahil değil."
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
                tip="Müşteri memnuniyet anketinin ortalaması. Rubrik kalite puanından bağımsızdır."
              />
              <div className="mt-3">
                <CsatMeter
                  average={report.companyCsatAverage}
                  voteCount={report.companyCsatVoteCount}
                  empty={REPORT_EMPTY}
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

          {report.calibrationCallCount > 0 || report.nfr10ExceededCount > 0 ? (
            <section className="panel p-4">
              <PanelHeading
                title="Kalibrasyon"
                titleClassName="text-sm font-semibold"
                tip="AI önerisi ile değerlendirici kararının ne kadar örtüştüğünü ve puanın ne kadar değiştiğini ölçer. Kalite ortalamasına dahil edilmez."
              />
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
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs text-muted">Ortalama puan sapması</p>
                    <InfoTip label="Ortalama puan sapması">
                      Kesin çağrılarda güncel rubrik puanı ile özgün AI puanı arasındaki farkın ortalaması. Negatif değer
                      inceleme düzeltmeleriyle puanın genelde düştüğünü gösterir.
                    </InfoTip>
                  </div>
                  <p className="mt-1 text-xl font-semibold tabular-nums">
                    {report.calibrationCallCount > 0 ? (
                      <>
                        <span>{formatDeviation(report.averageScoreDeviation)} puan</span>
                        <span className="ml-1.5 text-sm font-normal text-muted">(güncel − özgün AI)</span>
                      </>
                    ) : (
                      "Ölçüm yok"
                    )}
                  </p>
                </div>
              </div>
              {report.nfr10ExceededCount > 0 ? (
                <p className="mt-4 text-sm text-warning">
                  15 dakikayı aşan işlem {report.nfr10ExceededCount} / {report.measuredCallCount}
                </p>
              ) : null}
            </section>
          ) : (
            <section className="panel p-4">
              <PanelHeading
                title="Kalibrasyon"
                titleClassName="text-sm font-semibold"
                tip="AI önerisi ile değerlendirici kararının ne kadar örtüştüğünü ve puanın ne kadar değiştiğini ölçer. Kalite ortalamasına dahil edilmez."
              />
              <p className="mt-3 text-sm text-muted">Ölçüm yok</p>
            </section>
          )}

          {selected ? (
            <section className="panel p-4">
              <PanelHeading
                as="p"
                title="Seçili temsilci"
                titleClassName="text-xs font-medium text-muted"
                tip="Üstteki listeden seçilen temsilcinin rubrik ve CSAT özeti."
              />
              <div className="mt-2 flex flex-wrap items-end justify-between gap-4">
                <ScoreMeter score={selected.average} empty={REPORT_EMPTY} colored target={85} />
                <CsatMeter average={selected.csatAverage} voteCount={selected.csatVoteCount} showSample />
              </div>
              <p className="mt-2 text-xs text-muted">{selected.eligibleCallCount} kesin değerlendirme</p>
              {representativeId ? (
                <div className="mt-4 border-t border-line pt-4">
                  <PanelHeading
                    title="AI Koçluk Özeti"
                    titleClassName="text-sm font-semibold"
                    tip="Seçili temsilcinin son kesin çağrılarından kısa bir koçluk notu üretir. Kayıtlar değişmediyse önceki not gösterilir."
                  />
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
                    <div className="mt-3 space-y-1 text-sm">
                      {coaching.actions.map((action) => (
                        <p key={action}>{action}</p>
                      ))}
                      <p className="mt-2 text-xs text-muted">
                        {coaching.cached ? "Kayıtlı özet" : "Yeni özet"} · {coaching.coachingSourceCallIds.length} çağrı
                      </p>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </section>
          ) : null}

          <section className="panel p-4">
            <PanelHeading
              title="Soru başına puan"
              titleClassName="text-base font-semibold"
              tip="Her rubrik sorusunda Evet yanıtlarının oranı (0–100). v1, v2, v3 soru metninin sürüm numarasıdır: metni düzenlediğinizde yeni sürüm açılır; eski çağrılar o anki metinle ayrı hesaplanır."
            />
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
              tip="Satıra tıklayınca performans filtresi değişir (tekrar tıklayınca kalkar). Çubukta 85 hedefi vardır. Ok ikonu çağrı listesini açar."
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
              tip="Yüklemeden kesin değerlendirmeye kadar geçen aktif işlem süresi (kuyruk beklemesi hariç). Kalite puanına dahil değildir; 15 dakika eşiği teknik hedeftir (NFR-10)."
            />
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-xs text-muted">Ölçülen çağrı</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.measuredCallCount > 0 ? report.measuredCallCount : "Ölçüm yok"}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted">Medyan aktif işlem süresi</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">
                  {report.measuredCallCount > 0 ? formatMinutesSeconds(report.medianActiveSeconds) : "Ölçüm yok"}
                </p>
              </div>
              <div>
                <p className={`text-xs ${report.nfr10ExceededCount > 0 ? "text-warning" : "text-muted"}`}>15 dakikayı aşan işlem</p>
                <p className={`mt-1 text-xl font-semibold tabular-nums ${report.nfr10ExceededCount > 0 ? "text-warning" : ""}`}>
                  {report.measuredCallCount > 0 ? `${report.nfr10ExceededCount} / ${report.measuredCallCount}` : "Ölçüm yok"}
                </p>
              </div>
            </div>
          </section>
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
