import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { ChevronDown, ChevronRight, MoreHorizontal, SlidersHorizontal } from "lucide-react";
import { apiRequest } from "../api";
import { publishCatalog, readCatalog } from "../catalog";
import { EMPTY_FILTERS, filterCalls, prioritizeCalls, representativeOptions, sortCalls, summarizeCalls } from "../callFilter";
import { callsToCsv, downloadCsv } from "../csvExport";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";
import ScoreMeter from "../components/ScoreMeter";
import Skeleton from "../components/Skeleton";
import { callBadge, clampIsoDayToToday, filtersActive, formatCallDate, formatScore, scoreWithAi, todayIsoDay } from "../present";

const STATUS_CHIPS = [
  ["all", "Tümü"],
  ["final", "Kesinleşti"],
  ["queue", "Beklemede / İşleniyor"],
  ["roleReview", "Rol İncelemesi"],
  ["failed", "Başarısız"],
  ["mismatch", "Uyumsuz"],
  ["knockout", "Kritik İhlal"],
  ["escalation", "Eskalasyon"],
];

const STATUS_KEYS = new Set([...STATUS_CHIPS.map(([value]) => value), "review", "completed"]);
const POLL_MS = 15000;
const TABLE_COLUMNS = "grid-cols-[minmax(12rem,1.5fr)_6.5rem_7rem_minmax(7.5rem,0.9fr)_minmax(7rem,0.9fr)_9rem]";
const TABLE_CELL = "flex min-w-0 items-center";
const BADGE_TONE = {
  danger: "is-danger",
  warning: "is-warning",
  positive: "is-positive",
};

function rowStatus(call) {
  if (call?.processingStatus === "Completed" && call?.evaluationStatus === "Final") {
    return { label: "Kesin", tone: "positive" };
  }
  return callBadge(call);
}

function rowRisk(call) {
  const items = [];
  if (call?.knockoutFailed === true) {
    items.push({ id: "knockout", label: "Kritik İhlal", tone: "danger" });
  }
  if (call?.escalationRisk === true) {
    items.push({ id: "escalation", label: "Eskalasyon", tone: "warning" });
  }
  if (call?.isManuallyOverridden && items.length < 2) {
    items.push({ id: "edited", label: "Düzeltildi", tone: "positive" });
  }
  return items;
}

function AuditBadge({ label, tone }) {
  return (
    <span className={`audit-badge ${BADGE_TONE[tone] || ""}`}>
      <span className="truncate">{label}</span>
    </span>
  );
}

function filtersFromParams(params) {
  const status = params.get("status") || "all";
  return {
    query: params.get("q") ?? "",
    status: STATUS_KEYS.has(status) ? status : "all",
    representativeId: params.get("representativeId") ?? "",
    dateFrom: params.get("from") ?? "",
    dateTo: params.get("to") ?? "",
  };
}

function paramsFromFilters(filters) {
  const search = new URLSearchParams();
  if (filters.query) {
    search.set("q", filters.query);
  }
  if (filters.status && filters.status !== "all") {
    search.set("status", filters.status);
  }
  if (filters.representativeId) {
    search.set("representativeId", filters.representativeId);
  }
  if (filters.dateFrom) {
    search.set("from", filters.dateFrom);
  }
  if (filters.dateTo) {
    search.set("to", filters.dateTo);
  }
  return search;
}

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
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => filtersFromParams(params), [params]);
  const [calls, setCalls] = useState(() => readCatalog().calls);
  const [loading, setLoading] = useState(() => readCatalog().calls.length === 0);
  const loadGateRef = useRef({ requestId: 0, inFlight: false });
  const [pageError, setPageError] = useState("");
  const [retryingId, setRetryingId] = useState("");
  const [deletingId, setDeletingId] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [sort, setSort] = useState({ key: "", direction: "asc" });
  const [advanced, setAdvanced] = useState(() => Boolean(params.get("from") || params.get("to")));
  const [menuOpen, setMenuOpen] = useState(false);
  const [expandedId, setExpandedId] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const filteredCalls = useMemo(() => filterCalls(calls, filters), [calls, filters]);
  const visibleCalls = useMemo(() => sortCalls(filteredCalls, sort), [filteredCalls, sort]);
  const summary = useMemo(() => summarizeCalls(calls), [calls]);
  const representatives = useMemo(() => representativeOptions(calls), [calls]);
  const priorityQueue = useMemo(() => prioritizeCalls(calls, Math.max(calls.length, 1)), [calls]);
  const activeFilters = filtersActive(filters);

  const loadCalls = useCallback(
    async ({ summary: summaryOnly = false, keepError = false, showLoading = false, notifyError = false } = {}) => {
      const gate = loadGateRef.current;
      if (gate.inFlight && !showLoading && !notifyError) {
        return;
      }
      const id = ++gate.requestId;
      gate.inFlight = true;
      if (showLoading) {
        setLoading(true);
      }
      try {
        const token = await user.getIdToken();
        const path = summaryOnly ? "/api/calls?summary=true" : "/api/calls";
        const items = await apiRequest(path, { token });
        if (id !== gate.requestId) {
          return;
        }
        if (!keepError) {
          setPageError("");
        }
        setCalls((current) => mergeSummaryCalls(current, items, summaryOnly));
      } catch (error) {
        if (id !== gate.requestId) {
          return;
        }
        if (showLoading || notifyError) {
          setPageError(error.message || "Çağrılar yüklenemedi.");
        }
        throw error;
      } finally {
        if (id === gate.requestId) {
          gate.inFlight = false;
        }
        if (showLoading && id === gate.requestId) {
          setLoading(false);
        }
      }
    },
    [user],
  );

  useEffect(() => {
    publishCatalog({ calls });
  }, [calls]);

  useEffect(() => {
    const notice = location.state?.pageError;
    const keepError = typeof notice === "string" && notice.length > 0;
    if (keepError) {
      setPageError(notice);
    }
    const showLoading = readCatalog().calls.length === 0;
    loadCalls({ summary: true, keepError, showLoading }).catch(() => {});
    return () => {
      loadGateRef.current.requestId += 1;
    };
  }, [loadCalls, location.state]);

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
      loadCalls({ summary: true, notifyError: true }).catch(() => {});
    }

    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadCalls]);

  useEffect(() => {
    if (!menuOpen) {
      return undefined;
    }
    function onPointer(event) {
      if (!event.target.closest("[data-call-menu]")) {
        setMenuOpen(false);
      }
    }
    function onKey(event) {
      if (event.key === "Escape") {
        setMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  useEffect(() => {
    setSelectedIndex(0);
  }, [filters.query, filters.status, filters.representativeId, filters.dateFrom, filters.dateTo, sort.key, sort.direction]);

  function updateFilter(key, value) {
    const next = { ...filters, [key]: value };
    setParams(paramsFromFilters(next), { replace: true });
  }

  function clearFilters() {
    setParams(paramsFromFilters(EMPTY_FILTERS), { replace: true });
  }

  function exportCalls() {
    downloadCsv("cagrilar.csv", callsToCsv(visibleCalls));
  }

  function toggleSort(key) {
    setSort((current) => {
      if (current.key !== key) {
        return { key, direction: key === "gap" ? "desc" : "asc" };
      }
      return { key, direction: current.direction === "asc" ? "desc" : "asc" };
    });
  }

  function sortMark(key) {
    if (sort.key !== key) {
      return "";
    }
    return sort.direction === "asc" ? " ↑" : " ↓";
  }

  async function refreshCalls() {
    setRefreshing(true);
    try {
      await loadCalls({ summary: true, notifyError: true });
    } catch {
      // loadCalls sets pageError when notifyError is true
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

  function openCall(call, queue = visibleCalls) {
    if (!call || call.processingStatus === "Deleting") {
      return;
    }
    navigate(`/calls/${call.callId}`, {
      state: { queueIds: queue.map((item) => item.callId) },
    });
  }

  function reviewInOrder() {
    if (priorityQueue.length === 0) {
      return;
    }
    openCall(priorityQueue[0].call, priorityQueue.map((item) => item.call));
  }

  useEffect(() => {
    function onKey(event) {
      if (document.querySelector("[role='dialog']")) {
        return;
      }
      const tag = event.target?.tagName;
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.target?.isContentEditable;
      if (event.key === "/" && !typing && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        document.getElementById("call-query")?.focus();
        return;
      }
      if (typing || event.metaKey || event.ctrlKey || event.altKey || visibleCalls.length === 0) {
        return;
      }
      if (event.target?.closest("button, a")) {
        return;
      }
      if (event.key === "j" || event.key === "k") {
        event.preventDefault();
        setSelectedIndex((current) => {
          const index = Math.min(current, visibleCalls.length - 1);
          const next = event.key === "j" ? index + 1 : index - 1;
          return Math.max(0, Math.min(visibleCalls.length - 1, next));
        });
        return;
      }
      if (event.key === "Enter") {
        event.preventDefault();
        const index = Math.min(selectedIndex, visibleCalls.length - 1);
        openCall(visibleCalls[index]);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [visibleCalls, selectedIndex]);

  useEffect(() => {
    const row = document.querySelector(`[data-call-index="${selectedIndex}"]`);
    row?.scrollIntoView({ block: "nearest" });
  }, [selectedIndex]);

  const priorityCards = [
    ["review", "İnceleme Bekleyen", summary.reviewCount, "Rol incelemesi, geçici inceleme ve başarısız işlem"],
    ["knockout", "Kritik İhlal", summary.knockoutCount, "Kritik ihlal işaretli çağrılar"],
    ["escalation", "Eskalasyon Riski", summary.escalationCount, "Eskalasyon riski işaretli çağrılar"],
  ];

  const summaryLine = loading
    ? "Kayıtlar yükleniyor"
    : calls.length === 0
      ? "Yüklenen çağrı burada listelenir."
      : "Kayıtlar güncel";

  return (
    <section>
      <PageHeader
        eyebrow="İnceleme"
        title="Çağrılar"
        description={summaryLine}
        actions={
          <Link to="/calls/upload" className="btn-primary control h-10">
            Çağrı Yükle
          </Link>
        }
      />

      {pageError ? (
        <p className="mt-4 text-sm text-danger" role="alert">
          {pageError}
        </p>
      ) : null}

      {loading ? <Skeleton /> : null}

      {!loading && !pageError && calls.length === 0 ? (
        <EmptyState
          variant="calls"
          title="Henüz çağrı yok."
          action={
            <Link to="/calls/upload" className="btn-primary">
              Çağrı Yükle
            </Link>
          }
        />
      ) : null}

      {!loading && calls.length > 0 ? (
        <div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold">Öncelikli Denetim</h2>
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-xs font-medium text-muted">Operasyonel Özet</p>
              <button
                type="button"
                className={`ops-stat ${filters.status === "all" ? "is-active" : ""}`}
                aria-pressed={filters.status === "all"}
                onClick={() => updateFilter("status", "all")}
              >
                <span className="text-muted">Toplam Kayıt</span>
                <span className="font-semibold tabular-nums">{summary.total}</span>
              </button>
              <button
                type="button"
                className={`ops-stat ${filters.status === "final" ? "is-active" : ""}`}
                aria-pressed={filters.status === "final"}
                onClick={() => updateFilter("status", filters.status === "final" ? "all" : "final")}
              >
                <span className="text-muted">Kesinleşti</span>
                <span className="font-semibold tabular-nums">{summary.finalCount}</span>
              </button>
              <div className="relative" data-call-menu>
                <button
                  type="button"
                  aria-expanded={menuOpen}
                  aria-haspopup="menu"
                  aria-label="Diğer işlemler"
                  title="Diğer işlemler"
                  onClick={() => setMenuOpen((open) => !open)}
                  className="icon-btn control size-8"
                >
                  <MoreHorizontal size={16} aria-hidden="true" />
                </button>
                {menuOpen ? (
                  <div
                    role="menu"
                    className="absolute right-0 z-10 mt-2 min-w-40 rounded-xl border border-line bg-[var(--glass-bg-strong)] p-1"
                  >
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setMenuOpen(false);
                        refreshCalls();
                      }}
                      disabled={refreshing}
                      className="block w-full rounded-[10px] px-3 py-2 text-left text-sm hover:bg-canvas disabled:opacity-60"
                    >
                      Yenile
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setMenuOpen(false);
                        exportCalls();
                      }}
                      disabled={filteredCalls.length === 0}
                      className="block w-full rounded-[10px] px-3 py-2 text-left text-sm hover:bg-canvas disabled:opacity-60"
                    >
                      CSV indir
                    </button>
                  </div>
                ) : null}
              </div>
            </div>
          </div>
          <div className="mt-2 grid grid-cols-3 gap-2">
            {priorityCards.map(([status, label, value, hint]) => {
              const active = filters.status === status;
              const hot = value > 0;
              const tone =
                hot && status === "knockout"
                  ? "text-danger"
                  : hot && status === "escalation"
                    ? "text-warning"
                    : "text-ink";
              const border =
                hot && status === "knockout" ? "border-danger" : hot && status === "escalation" ? "border-warning" : "";
              return (
                <button
                  key={status}
                  type="button"
                  title={hint}
                  aria-pressed={active}
                  onClick={() => updateFilter("status", active ? "all" : status)}
                  className={`metric-card is-compact ${active ? "is-active" : ""} ${border}`}
                >
                  <p className={`text-xs font-medium ${hot ? tone : "text-muted"}`}>{label}</p>
                  <p className={`mt-1 text-lg font-semibold tabular-nums leading-none ${tone}`}>{value}</p>
                </button>
              );
            })}
          </div>
          <button
            type="button"
            className="btn-primary control mt-2 h-10"
            onClick={reviewInOrder}
            disabled={priorityQueue.length === 0}
            title={
              priorityQueue.length === 0
                ? "Öncelikli kayıt yok"
                : `${priorityQueue.length} öncelikli kayıt, en yüksek öncelikten başlar`
            }
          >
            Öncelikli İncelemeye Başla
          </button>
        </div>
      ) : null}

      {!loading && calls.length > 0 ? (
        <div className="filter-surface mt-4 flex flex-col gap-3">
          <div className="flex items-center gap-2">
            <label className="sr-only" htmlFor="call-query">
              Ara
            </label>
            <input
              id="call-query"
              type="search"
              value={filters.query}
              onChange={(event) => updateFilter("query", event.target.value)}
              placeholder="Çağrı veya temsilci ara"
              className="field control h-10 min-w-0 flex-1 text-sm"
              style={{ width: "auto" }}
            />
            <label className="sr-only" htmlFor="call-representative">
              Temsilci
            </label>
            <div className="select-control">
              <select
                id="call-representative"
                value={filters.representativeId}
                onChange={(event) => updateFilter("representativeId", event.target.value)}
                className="field control h-10 text-sm"
                style={{ width: "14rem" }}
              >
                <option value="">Temsilci: Tümü</option>
                {representatives.map((item) => (
                  <option key={item.representativeId} value={item.representativeId}>
                    {item.label}
                  </option>
                ))}
              </select>
              <ChevronDown className="select-chevron" aria-hidden="true" />
            </div>
            <label className="sr-only" htmlFor="call-status">
              Durum
            </label>
            <div className="select-control">
              <select
                id="call-status"
                value={filters.status}
                onChange={(event) => updateFilter("status", event.target.value)}
                className="field control h-10 text-sm"
                style={{ width: "14rem" }}
              >
                <option value="all">Durum: Tümü</option>
                <option value="final">Kesinleşti</option>
                <option value="review">İnceleme bekleyen</option>
                <option value="queue">Beklemede / İşleniyor</option>
                <option value="roleReview">Rol incelemesi</option>
                <option value="failed">Başarısız</option>
                <option value="mismatch">Uyumsuz</option>
                <option value="knockout">Kritik ihlal</option>
                <option value="escalation">Eskalasyon</option>
              </select>
              <ChevronDown className="select-chevron" aria-hidden="true" />
            </div>
            <button
              type="button"
              aria-expanded={advanced}
              aria-label="Tarih aralığı"
              title="Tarih aralığı"
              onClick={() => setAdvanced((open) => !open)}
              className="icon-btn control size-10 shrink-0"
            >
              <SlidersHorizontal size={16} aria-hidden="true" />
            </button>
          </div>
          {activeFilters ? (
            <button type="button" onClick={clearFilters} className="btn-ghost control h-8 self-start px-3 text-xs">
              Filtreleri Temizle
            </button>
          ) : null}
          {advanced ? (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col text-xs text-muted" htmlFor="call-date-from">
                Başlangıç
                <input
                  id="call-date-from"
                  type="date"
                  value={filters.dateFrom}
                  max={todayIsoDay()}
                  onChange={(event) => updateFilter("dateFrom", clampIsoDayToToday(event.target.value))}
                  className="field control mt-1 h-10 text-sm"
                />
              </label>
              <label className="flex flex-col text-xs text-muted" htmlFor="call-date-to">
                Bitiş
                <input
                  id="call-date-to"
                  type="date"
                  value={filters.dateTo}
                  max={todayIsoDay()}
                  onChange={(event) => updateFilter("dateTo", clampIsoDayToToday(event.target.value))}
                  className="field control mt-1 h-10 text-sm"
                />
              </label>
            </div>
          ) : null}
        </div>
      ) : null}

      {!loading && calls.length > 0 && visibleCalls.length === 0 ? (
        <div className="mt-6">
          <EmptyState title="Bu süzgece uyan çağrı yok." />
          <button type="button" onClick={clearFilters} className="mx-auto mt-3 block text-sm font-medium text-ink underline">
            Filtreleri Temizle
          </button>
        </div>
      ) : null}

      {!loading && visibleCalls.length > 0 ? (
        <div className="panel mt-4 overflow-x-auto">
          <div className="px-2 sm:px-4">
            <div
              className={`grid ${TABLE_COLUMNS} items-center gap-x-4 gap-y-0 border-b border-line py-3 text-left text-xs text-muted`}
            >
              <span className={TABLE_CELL}>Çağrı / Temsilci</span>
              <button type="button" className={TABLE_CELL} onClick={() => toggleSort("date")}>
                Tarih{sortMark("date")}
              </button>
              <div className={`${TABLE_CELL} justify-end gap-2`}>
                <button type="button" onClick={() => toggleSort("score")}>
                  Puan{sortMark("score")}
                </button>
                <button type="button" className="text-[11px]" onClick={() => toggleSort("csat")}>
                  CSAT{sortMark("csat")}
                </button>
              </div>
              <span className={TABLE_CELL}>Durum</span>
              <span className={TABLE_CELL}>Risk</span>
              <span className={`${TABLE_CELL} justify-end`}>Aksiyon</span>
            </div>
            {visibleCalls.map((call, index) => {
              const transcriptReady = call.processingStatus === "Pending" && call.processingStage === "evaluation";
              const open = expandedId === call.callId;
              const selected = index === Math.min(selectedIndex, visibleCalls.length - 1);
              const scoreTitle = call.isManuallyOverridden ? scoreWithAi(call) : "";
              const status = rowStatus(call);
              const risk = rowRisk(call);
              const csatTitle =
                call.csatCount && typeof call.csatScore === "number"
                  ? `${formatScore(call.csatScore)} / 5 · ${call.csatCount} oy`
                  : "";
              return (
                <div key={call.callId} className="border-b border-line last:border-b-0">
                  <div
                    role={call.processingStatus === "Deleting" ? undefined : "link"}
                    tabIndex={call.processingStatus === "Deleting" ? undefined : 0}
                    data-call-index={index}
                    className={`data-row grid ${TABLE_COLUMNS} min-h-[3.25rem] items-center gap-x-4 gap-y-0 ${
                      selected ? "is-selected" : ""
                    } ${call.processingStatus === "Deleting" ? "opacity-60" : "cursor-pointer"}`}
                    title={call.callId}
                    onClick={() => openCall(call)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        openCall(call);
                      }
                    }}
                  >
                    <div className="min-w-0 self-center py-2">
                      <p className="truncate text-[11px] tabular-nums text-muted">{call.callId}</p>
                      {call.representativeId ? (
                        <button
                          type="button"
                          className="block max-w-full truncate text-left text-sm font-medium text-ink underline-offset-2 hover:underline"
                          title={call.representativeName || "Temsilci yok"}
                          onClick={(event) => {
                            event.stopPropagation();
                            updateFilter("representativeId", call.representativeId);
                          }}
                        >
                          {call.representativeName || "Temsilci yok"}
                        </button>
                      ) : (
                        <p className="truncate text-sm font-medium text-ink">{call.representativeName || "Temsilci yok"}</p>
                      )}
                      {call.processingStatus === "Failed" && call.errorMessage ? (
                        <p className="truncate text-xs text-danger" title={call.errorMessage}>
                          {call.errorMessage}
                        </p>
                      ) : null}
                    </div>
                    <p className={`${TABLE_CELL} whitespace-nowrap text-sm text-muted`}>{formatCallDate(call.callDate)}</p>
                    <div
                      className="flex min-w-0 flex-col items-end justify-center gap-0.5"
                      onClick={(event) => event.stopPropagation()}
                      onKeyDown={(event) => event.stopPropagation()}
                    >
                      <ScoreMeter
                        score={call.currentScore}
                        empty="—"
                        numericOnly
                        colored
                        target={85}
                        title={scoreTitle}
                      />
                      {csatTitle ? (
                        <span className="text-[11px] tabular-nums text-muted" title={csatTitle}>
                          CSAT {formatScore(call.csatScore)}
                        </span>
                      ) : null}
                    </div>
                    <div className={`${TABLE_CELL} min-w-0`}>
                      {status ? <AuditBadge label={status.label} tone={status.tone} /> : <span className="text-sm text-muted">—</span>}
                    </div>
                    <div className={`${TABLE_CELL} min-w-0`}>
                      {risk.length === 0 ? (
                        <span className="text-sm text-muted">—</span>
                      ) : (
                        <div className="flex min-w-0 flex-wrap items-center gap-1">
                          {risk.map((item) => (
                            <AuditBadge key={item.id} label={item.label} tone={item.tone} />
                          ))}
                        </div>
                      )}
                    </div>
                    <div className={`${TABLE_CELL} justify-end gap-1.5`}>
                      {call.processingStatus === "Failed" ? (
                        <button
                          type="button"
                          className="row-action h-7 px-2.5 text-xs font-medium"
                          onClick={(event) => {
                            event.stopPropagation();
                            retryCall(call.callId);
                          }}
                          disabled={retryingId === call.callId}
                        >
                          {retryingId === call.callId ? "…" : "Yeniden dene"}
                        </button>
                      ) : null}
                      {call.processingStatus === "Deleting" ? (
                        <button
                          type="button"
                          className="h-7 rounded-[10px] border border-danger/40 bg-transparent px-2 text-xs text-danger"
                          onClick={(event) => {
                            event.stopPropagation();
                            resumeDelete(call.callId);
                          }}
                          disabled={deletingId === call.callId}
                        >
                          {deletingId === call.callId ? "…" : "Sürdür"}
                        </button>
                      ) : null}
                      {transcriptReady ? (
                        <button
                          type="button"
                          aria-expanded={open}
                          aria-label={open ? "Satır özetini kapat" : "Satır özetini aç"}
                          title={open ? "Satır özetini kapat" : "Transkript hazır"}
                          className="grid size-8 shrink-0 place-items-center rounded-[10px] text-muted hover:bg-canvas"
                          onClick={(event) => {
                            event.stopPropagation();
                            setExpandedId(open ? "" : call.callId);
                          }}
                        >
                          <ChevronRight
                            size={16}
                            className={open ? "rotate-90" : ""}
                            aria-hidden="true"
                          />
                        </button>
                      ) : call.processingStatus === "Deleting" ? null : (
                        <ChevronRight size={16} className="row-arrow shrink-0" aria-hidden="true" />
                      )}
                    </div>
                  </div>
                  {open && transcriptReady ? (
                    <div className="border-t border-line py-2 text-xs text-muted">
                      <p>Transkript hazır</p>
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </section>
  );
}
