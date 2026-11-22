import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { ChevronRight, MoreHorizontal, SlidersHorizontal } from "lucide-react";
import { apiRequest } from "../api";
import { publishCatalog } from "../catalog";
import { EMPTY_FILTERS, filterCalls, prioritizeCalls, representativeOptions, sortCalls, summarizeCalls } from "../callFilter";
import { callsToCsv, downloadCsv } from "../csvExport";
import CsatMeter from "../components/CsatMeter";
import EmptyState from "../components/EmptyState";
import ScoreMeter from "../components/ScoreMeter";
import { AttentionCell, ManualDot } from "../components/Signals";
import Skeleton from "../components/Skeleton";
import { filtersActive, formatCallDate, scoreWithAi } from "../present";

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
const TABLE_COLUMNS = "grid-cols-[minmax(9.5rem,1.55fr)_5.25rem_4.25rem_4.5rem_minmax(8.5rem,1.35fr)_5.5rem]";
const TABLE_CELL = "flex min-w-0 items-center";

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
  const [calls, setCalls] = useState([]);
  const [loading, setLoading] = useState(true);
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
  const listed = useMemo(
    () => calls.filter((call) => call.processingStatus !== "Deleting"),
    [calls],
  );
  const counts = useMemo(() => {
    const count = (status) => filterCalls(listed, { status }).length;
    return {
      all: listed.length,
      final: count("final"),
      queue: count("queue"),
      roleReview: count("roleReview"),
      failed: count("failed"),
      mismatch: count("mismatch"),
      knockout: count("knockout"),
      escalation: count("escalation"),
    };
  }, [listed]);

  const loadCalls = useCallback(async ({ summary: summaryOnly = false, keepError = false } = {}) => {
    const token = await user.getIdToken();
    const path = summaryOnly ? "/api/calls?summary=true" : "/api/calls";
    const items = await apiRequest(path, { token });
    if (!keepError) {
      setPageError("");
    }
    setCalls((current) => mergeSummaryCalls(current, items, summaryOnly));
  }, [user]);

  useEffect(() => {
    publishCatalog({ calls });
  }, [calls]);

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

  const summaryCards = [
    ["all", "Toplam Kayıt", summary.total, ""],
    ["final", "Kesinleşti", summary.finalCount, ""],
    ["knockout", "Kritik İhlal", summary.knockoutCount, ""],
    ["review", "İnceleme Bekleyen", summary.reviewCount, "Rol incelemesi, geçici inceleme ve başarısız işlem"],
  ];

  const summaryLine = loading
    ? "Kayıtlar yükleniyor"
    : calls.length === 0
      ? "Yüklenen çağrı burada listelenir."
      : `${summary.total} kayıt · ${summary.finalCount} kesinleşti · ${summary.knockoutCount} kritik ihlal`;

  return (
    <section>
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1>Çağrılar</h1>
          <p className="mt-1 text-sm text-muted">{summaryLine}</p>
        </div>
      </div>

      {pageError ? (
        <p className="mt-4 text-sm text-danger" role="alert">
          {pageError}
        </p>
      ) : null}

      {loading ? <Skeleton /> : null}

      {!loading && !pageError && calls.length === 0 ? <EmptyState variant="calls" title="Henüz çağrı yok." /> : null}

      {!loading && calls.length > 0 ? (
        <div className="mt-4 flex items-stretch gap-2">
          <div className="grid flex-1 grid-cols-2 gap-2 lg:grid-cols-4">
            {summaryCards.map(([status, label, value, hint]) => {
              const active = filters.status === status;
              const alert = status === "knockout" && value > 0;
              return (
                <button
                  key={status}
                  type="button"
                  title={hint || undefined}
                  aria-pressed={active}
                  onClick={() => updateFilter("status", status)}
                  className={`glass rounded-xl border px-3 py-2 text-left ${
                    alert ? "border-danger" : "border-transparent"
                  } ${active ? "bg-raised" : ""}`}
                >
                  <p className={`text-xs ${alert ? "text-danger" : "text-muted"}`}>{label}</p>
                  <p className={`text-xl font-semibold tabular-nums ${alert ? "text-danger" : "text-ink"}`}>{value}</p>
                </button>
              );
            })}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="btn-primary h-10 shrink-0"
              onClick={reviewInOrder}
              disabled={priorityQueue.length === 0}
            >
              Sırayla incele ({priorityQueue.length})
            </button>
            <div className="relative">
              <button
                type="button"
                aria-expanded={menuOpen}
                aria-haspopup="menu"
                aria-label="Diğer işlemler"
                onClick={() => setMenuOpen((open) => !open)}
                className="grid size-10 place-items-center rounded-full border border-line text-ink"
              >
                <MoreHorizontal size={16} aria-hidden="true" />
              </button>
              {menuOpen ? (
                <div role="menu" className="panel absolute right-0 z-10 mt-2 min-w-40 rounded-xl p-1">
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setMenuOpen(false);
                      refreshCalls();
                    }}
                    disabled={refreshing}
                    className="block w-full rounded-xl px-3 py-2 text-left text-sm disabled:opacity-60"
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
                    className="block w-full rounded-xl px-3 py-2 text-left text-sm disabled:opacity-60"
                  >
                    CSV indir
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}

      {!loading && calls.length > 0 ? (
        <div className="glass mt-4 flex flex-col gap-3 rounded-3xl px-3 py-3">
          <div className="flex items-center gap-2">
            <label className="sr-only" htmlFor="call-query">
              Ara
            </label>
            <input
              id="call-query"
              type="search"
              value={filters.query}
              onChange={(event) => updateFilter("query", event.target.value)}
              placeholder="Çağrı veya temsilci"
              className="field h-10 min-w-0 flex-1 text-sm"
              style={{ width: "auto" }}
            />
            <label className="sr-only" htmlFor="call-representative">
              Temsilci
            </label>
            <select
              id="call-representative"
              value={filters.representativeId}
              onChange={(event) => updateFilter("representativeId", event.target.value)}
              className="field h-10 shrink-0 text-sm"
              style={{ width: "14rem" }}
            >
              <option value="">Tüm temsilciler</option>
              {representatives.map((item) => (
                <option key={item.representativeId} value={item.representativeId}>
                  {item.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              aria-expanded={advanced}
              aria-label="Süz"
              onClick={() => setAdvanced((open) => !open)}
              className="grid size-10 shrink-0 place-items-center rounded-full border border-line text-ink"
            >
              <SlidersHorizontal size={16} aria-hidden="true" />
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {STATUS_CHIPS.map(([value, label]) => (
              <button
                key={value}
                type="button"
                aria-pressed={filters.status === value}
                onClick={() => updateFilter("status", value)}
                className={`chip ${filters.status === value ? "is-on" : ""}`}
              >
                {label} ({counts[value] ?? 0})
              </button>
            ))}
            {activeFilters ? (
              <button type="button" onClick={clearFilters} className="text-xs font-medium text-ink underline">
                Filtreleri Temizle
              </button>
            ) : null}
          </div>
          {advanced ? (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col text-xs text-muted" htmlFor="call-date-from">
                Başlangıç
                <input
                  id="call-date-from"
                  type="date"
                  value={filters.dateFrom}
                  onChange={(event) => updateFilter("dateFrom", event.target.value)}
                  className="mt-1 h-10 rounded-xl border border-line bg-canvas px-3 text-sm text-ink"
                />
              </label>
              <label className="flex flex-col text-xs text-muted" htmlFor="call-date-to">
                Bitiş
                <input
                  id="call-date-to"
                  type="date"
                  value={filters.dateTo}
                  onChange={(event) => updateFilter("dateTo", event.target.value)}
                  className="mt-1 h-10 rounded-xl border border-line bg-canvas px-3 text-sm text-ink"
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
        <div className="panel mt-4 overflow-x-auto rounded-3xl">
          <div className="min-w-[880px] px-2 sm:px-4">
            <div
              className={`grid ${TABLE_COLUMNS} items-center gap-x-4 gap-y-0 border-b border-line py-3 text-left text-xs text-muted`}
            >
              <span className={TABLE_CELL}>Temsilci</span>
              <button type="button" className={TABLE_CELL} onClick={() => toggleSort("date")}>
                Tarih{sortMark("date")}
              </button>
              <button type="button" className={`${TABLE_CELL} justify-end`} onClick={() => toggleSort("score")}>
                Puan{sortMark("score")}
              </button>
              <button type="button" className={`${TABLE_CELL} justify-end`} onClick={() => toggleSort("csat")}>
                CSAT{sortMark("csat")}
              </button>
              <span className={TABLE_CELL}>Dikkat</span>
              <span className={`${TABLE_CELL} justify-end`}>
                <span className="sr-only">İşlem</span>
              </span>
            </div>
            {visibleCalls.map((call, index) => {
              const expandable = Boolean(call.errorMessage) || (call.processingStatus === "Pending" && call.processingStage === "evaluation");
              const open = expandedId === call.callId;
              const selected = index === Math.min(selectedIndex, visibleCalls.length - 1);
              const scoreTitle = call.isManuallyOverridden ? scoreWithAi(call) : "";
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
                    <div className="min-w-0 self-center">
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
                    </div>
                    <p className={`${TABLE_CELL} whitespace-nowrap text-sm text-muted`}>{formatCallDate(call.callDate)}</p>
                    <div
                      className={`${TABLE_CELL} justify-end gap-1.5`}
                      onClick={(event) => event.stopPropagation()}
                      onKeyDown={(event) => event.stopPropagation()}
                    >
                      <ScoreMeter
                        score={call.currentScore}
                        empty=""
                        numericOnly
                        colored
                        target={85}
                        title={scoreTitle}
                      />
                      {call.isManuallyOverridden ? <ManualDot call={call} /> : null}
                    </div>
                    <div
                      className={`${TABLE_CELL} justify-end`}
                      onClick={(event) => event.stopPropagation()}
                      onKeyDown={(event) => event.stopPropagation()}
                    >
                      <CsatMeter average={call.csatScore} voteCount={call.csatCount} empty="" compact />
                    </div>
                    <div className={`${TABLE_CELL} min-w-0`}>
                      <AttentionCell call={call} />
                    </div>
                    <div className={`${TABLE_CELL} justify-end gap-1.5`}>
                      {call.processingStatus === "Failed" ? (
                        <button
                          type="button"
                          className="rounded-full border border-line px-2.5 py-1 text-xs font-medium"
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
                          className="rounded-full border border-danger/40 px-2 py-1 text-xs text-danger"
                          onClick={(event) => {
                            event.stopPropagation();
                            resumeDelete(call.callId);
                          }}
                          disabled={deletingId === call.callId}
                        >
                          {deletingId === call.callId ? "…" : "Sürdür"}
                        </button>
                      ) : null}
                      {expandable ? (
                        <button
                          type="button"
                          aria-expanded={open}
                          aria-label={open ? "Satır özetini kapat" : "Satır özetini aç"}
                          className="grid size-8 shrink-0 place-items-center rounded-full text-muted hover:bg-canvas"
                          onClick={(event) => {
                            event.stopPropagation();
                            setExpandedId(open ? "" : call.callId);
                          }}
                        >
                          <ChevronRight
                            size={16}
                            className={`transition-transform ${open ? "rotate-90" : ""}`}
                            aria-hidden="true"
                          />
                        </button>
                      ) : call.processingStatus === "Deleting" ? null : (
                        <ChevronRight size={16} className="row-arrow shrink-0 text-muted" aria-hidden="true" />
                      )}
                    </div>
                  </div>
                  {open ? (
                    <div className="border-t border-line py-2 text-xs text-muted">
                      {call.processingStatus === "Pending" && call.processingStage === "evaluation" ? (
                        <p>Transkript hazır</p>
                      ) : null}
                      {call.errorMessage ? <p className="max-w-xl text-ink">{call.errorMessage}</p> : null}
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
