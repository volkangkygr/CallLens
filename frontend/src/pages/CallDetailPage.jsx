import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { ChevronDown, ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import QRCode from "qrcode";
import { apiBlob, apiRequest } from "../api";
import { activeSegment } from "../audioSync";
import { readCatalog, subscribeCatalog } from "../catalog";
import ScoreGauge from "../components/ScoreGauge";
import { ManualDot, SignalList, StatusBadge } from "../components/Signals";
import TalkStack from "../components/TalkStack";
import TurnRail from "../components/TurnRail";
import AudioMiniPlayer from "../components/AudioMiniPlayer";
import Skeleton from "../components/Skeleton";
import TranscriptSegmentText from "../components/TranscriptSegmentText";
import InfoTip from "../components/InfoTip";
import Waveform from "../components/Waveform";
import { useReducedMotion } from "../motion";
import {
  auditStatus,
  csatPublicOrigin,
  formatCallDate,
  formatScore,
  formatSeconds,
  formatShare,
  sameIdentity,
  speakerRoleName,
  uncertaintyBadgeLabel,
  correctionsForSegment,
} from "../present";

const TRANSCRIPT_VIEW_KEY = "calllens-transcript-view";
const ACTIVE_TICK_MS = 250;
const SUMMARY_POLL_MS = 3000;
const SUMMARY_POLL_ACTIVE = new Set(["Processing", "Role Review", "Completed"]);

function summaryPollActive(call) {
  const status = call?.processingStatus;
  if (typeof status !== "string") {
    return false;
  }
  if (SUMMARY_POLL_ACTIVE.has(status)) {
    return true;
  }
  return status === "Pending" && call?.processingStage === "evaluation";
}

const ANSWER_LABELS = {
  Yes: "Evet",
  No: "Hayır",
  Unresolved: "Yanıtlanmamış",
};

function formatStamp(value) {
  if (!value) {
    return "";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return date.toLocaleString("tr-TR");
}

function clock(value) {
  const total = Math.max(0, Math.floor(Number(value) || 0));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function speakerTitle(label, roles, labels) {
  return speakerRoleName(label, roles, labels);
}

function feedbackComments(call) {
  const rows = [];
  if (typeof call?.csatLastComment === "string" && call.csatLastComment.trim()) {
    rows.push(call.csatLastComment.trim());
  }
  if (Array.isArray(call?.csatComments)) {
    for (const comment of call.csatComments) {
      if (typeof comment !== "string") {
        continue;
      }
      const text = comment.trim();
      if (text && !rows.includes(text)) {
        rows.push(text);
      }
    }
  }
  return rows;
}

const AUDIT_TONE = {
  danger: "border-danger/40 bg-danger/10 text-danger",
  warning: "border-warning/40 bg-warning/10 text-warning",
  positive: "border-positive/40 bg-positive/10 text-positive",
  muted: "border-line text-muted",
};

function speakerLabels(segments) {
  return [...new Set(segments.map((segment) => segment.speakerLabel))].sort();
}

function rolesAreValid(labels, choices) {
  if (labels.length < 2 || labels.length > 4) {
    return false;
  }
  const values = labels.map((label) => choices[label]);
  const customers = values.filter((role) => role === "Customer").length;
  const representatives = values.filter((role) => role === "Representative").length;
  return representatives === 1 && customers === labels.length - 1;
}

function canCorrectRoles(call) {
  if (!call) {
    return false;
  }
  const count = speakerLabels(call.segments).length;
  if (count < 2 || count > 4) {
    return false;
  }
  if (call.processingStatus === "Role Review" || call.processingStatus === "Completed") {
    return true;
  }
  return call.processingStatus === "Failed" && call.processingStage === "evaluation";
}

function applySummaryBadges(current, summary) {
  if (!current) {
    return current;
  }
  const count = summary.manualOverrideCount;
  const known = typeof count === "number";
  return {
    ...current,
    manualOverrideCount: known ? count : current.manualOverrideCount ?? null,
    isManuallyOverridden: known ? count > 0 : current.isManuallyOverridden,
    knockoutFailed: summary.knockoutFailed === true,
    sentiment: summary.sentiment ?? null,
    escalationRisk: summary.escalationRisk === true,
  };
}

function answerClass(value) {
  if (value === "Yes") {
    return "border-positive/40 text-positive";
  }
  if (value === "Unresolved") {
    return "border-warning/40 text-warning";
  }
  return "border-line text-muted";
}

function agreementCount(items) {
  const answered = items.filter((item) => item.aiAnswer === "Yes" || item.aiAnswer === "No");
  const aligned = answered.filter((item) => !item.reviewerDecision || item.reviewerDecision === item.aiAnswer);
  return { aligned: aligned.length, total: answered.length };
}

export default function CallDetailPage() {
  const { callId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { user } = useOutletContext();
  const reduced = useReducedMotion();
  const audioRef = useRef(null);
  const heroAudioRef = useRef(null);
  const [miniPlayerVisible, setMiniPlayerVisible] = useState(false);
  const segmentRefs = useRef(new Map());
  const activeTick = useRef(0);
  const roleSync = useRef("");
  const [call, setCall] = useState(null);
  const [includeTranscript, setIncludeTranscript] = useState(false);
  const [transcriptView, setTranscriptView] = useState(() => {
    try {
      return localStorage.getItem(TRANSCRIPT_VIEW_KEY) === "corrected" ? "corrected" : "original";
    } catch {
      return "original";
    }
  });
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [audioUrl, setAudioUrl] = useState("");
  const [audioBuffer, setAudioBuffer] = useState(null);
  const [audioError, setAudioError] = useState("");
  const [activeSegmentId, setActiveSegmentId] = useState("");
  const [playhead, setPlayhead] = useState({ time: 0, duration: 0 });
  const [drafts, setDrafts] = useState({});
  const [reasons, setReasons] = useState({});
  const [savingId, setSavingId] = useState("");
  const [revertingId, setRevertingId] = useState("");
  const [roleChoices, setRoleChoices] = useState({});
  const [roleError, setRoleError] = useState("");
  const [roleDialog, setRoleDialog] = useState(false);
  const [savingRoles, setSavingRoles] = useState(false);
  const [noteText, setNoteText] = useState("");
  const [noteError, setNoteError] = useState("");
  const [savingNote, setSavingNote] = useState(false);
  const [notesOpen, setNotesOpen] = useState(false);
  const [qrOpen, setQrOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [deleteDialog, setDeleteDialog] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [linkToken, setLinkToken] = useState("");
  const [linkError, setLinkError] = useState("");
  const [openingLink, setOpeningLink] = useState(false);
  const [resettingCsat, setResettingCsat] = useState(false);
  const [qrSvg, setQrSvg] = useState("");
  const [playing, setPlaying] = useState(false);
  const [catalogCalls, setCatalogCalls] = useState(() => readCatalog().calls);

  useEffect(() => subscribeCatalog((snapshot) => setCatalogCalls(snapshot.calls)), []);

  const loadCall = useCallback(async () => {
    const token = await user.getIdToken();
    const detail = await apiRequest(`/api/calls/${callId}`, { token });
    setPageError("");
    setCall(detail);
    return detail;
  }, [user, callId]);

  useEffect(() => {
    let active = true;
    loadCall()
      .catch((error) => {
        if (active) {
          setCall(null);
          setPageError(error.message || "Çağrı bulunamadı.");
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
  }, [loadCall]);

  const callRef = useRef(null);
  useEffect(() => {
    callRef.current = call;
  }, [call]);

  useEffect(() => {
    if (!summaryPollActive(call)) {
      return undefined;
    }

    let active = true;

    async function pulse() {
      const token = await user.getIdToken();
      const summary = await apiRequest(`/api/calls/${callId}/summary`, { token });
      if (!active) {
        return;
      }
      const current = callRef.current;
      const scoreChanged = current?.currentScore !== summary.currentScore;
      const statusChanged = current?.processingStatus !== summary.processingStatus;
      const csatChanged =
        current?.csatCount !== summary.csatCount ||
        current?.csatScore !== summary.csatScore ||
        current?.csatMismatchFlag !== summary.csatMismatchFlag;
      const stageChanged = current?.processingStage !== summary.processingStage;
      if (!current || scoreChanged || statusChanged || csatChanged || stageChanged) {
        await loadCall();
        return;
      }
      setCall((existing) => applySummaryBadges(existing, summary));
    }

    const timer = setInterval(() => {
      if (document.visibilityState !== "visible") {
        return;
      }
      pulse().catch(() => {});
    }, SUMMARY_POLL_MS);

    function onVisibility() {
      if (document.visibilityState === "visible") {
        pulse().catch(() => {});
      }
    }

    document.addEventListener("visibilitychange", onVisibility);
    pulse().catch(() => {});
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [user, callId, loadCall, call?.processingStatus, call?.processingStage]);

  const csatToken = linkToken || call?.csatToken || "";
  const publicOrigin = csatPublicOrigin(import.meta.env.VITE_PUBLIC_ORIGIN, window.location.origin);
  const csatLink = csatToken && publicOrigin ? `${publicOrigin}/csat/${csatToken}` : "";
  const missingPublicOrigin = Boolean(csatToken) && !publicOrigin;

  useEffect(() => {
    if (!qrOpen || !csatLink) {
      setQrSvg("");
      return undefined;
    }
    let active = true;
    QRCode.toDataURL(csatLink, { margin: 1, width: 220 })
      .then((url) => {
        if (active) {
          setQrSvg(url);
        }
      })
      .catch(() => {
        if (active) {
          setLinkError("QR kodu oluşturulamadı.");
        }
      });
    return () => {
      active = false;
    };
  }, [qrOpen, csatLink]);

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    setAudioUrl("");
    setAudioBuffer(null);
    setAudioError("");
    setActiveSegmentId("");
    user
      .getIdToken()
      .then((token) => apiBlob(`/api/calls/${callId}/audio`, { token }))
      .then(async (blob) => {
        const buffer = await blob.arrayBuffer();
        const url = URL.createObjectURL(blob);
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        objectUrl = url;
        setAudioBuffer(buffer);
        setAudioUrl(url);
      })
      .catch((error) => {
        if (active) {
          setAudioError(error.message || "Ses dosyası bulunamadı.");
        }
      });
    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [user, callId]);

  useEffect(() => {
    if (!call) {
      return;
    }
    const key = `${call.callId}:${call.roleRevision}`;
    if (roleSync.current === key) {
      return;
    }
    roleSync.current = key;
    const next = {};
    for (const label of speakerLabels(call.segments)) {
      const role = call.speakerRoles[label];
      next[label] = role === "Customer" || role === "Representative" ? role : "";
    }
    setRoleChoices(next);
  }, [call]);

  const syncActiveSegment = useCallback((timeSeconds, force) => {
    const now = performance.now();
    if (!force && now - activeTick.current < ACTIVE_TICK_MS) {
      return;
    }
    activeTick.current = now;
    const segments = call?.segments;
    if (!audioUrl || !segments?.length) {
      setActiveSegmentId((current) => (current === "" ? current : ""));
      return;
    }
    const match = activeSegment(segments, timeSeconds);
    const nextId = match?.segmentId ?? "";
    setActiveSegmentId((current) => (current === nextId ? current : nextId));
  }, [audioUrl, call]);

  useEffect(() => {
    const node = heroAudioRef.current;
    if (!node) {
      return undefined;
    }
    const observer = new IntersectionObserver(
      ([entry]) => setMiniPlayerVisible(!entry.isIntersecting),
      { threshold: 0.15, rootMargin: "-72px 0px 0px 0px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [call]);

  useEffect(() => {
    if (!activeSegmentId) {
      return;
    }
    segmentRefs.current.get(activeSegmentId)?.scrollIntoView({
      block: "nearest",
      behavior: reduced ? "auto" : "smooth",
    });
  }, [activeSegmentId, reduced]);

  function togglePlay() {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    if (audio.paused) {
      audio.play().catch(() => {});
    } else {
      audio.pause();
    }
  }

  function seekRatio(ratio) {
    const audio = audioRef.current;
    if (!audio || !Number.isFinite(audio.duration)) {
      return;
    }
    playFrom(ratio * audio.duration);
  }

  function playFrom(startTime) {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    const next = Number(startTime) || 0;
    audio.currentTime = next;
    setPlayhead((current) => ({ ...current, time: next }));
    audio.play().catch(() => {});
  }

  function onAudioTime(event) {
    const audio = event.currentTarget;
    setPlayhead({ time: audio.currentTime, duration: audio.duration || 0 });
    syncActiveSegment(audio.currentTime, false);
  }

  function onAudioSeeked(event) {
    const audio = event.currentTarget;
    setPlayhead({ time: audio.currentTime, duration: audio.duration || 0 });
    syncActiveSegment(audio.currentTime, true);
  }

  async function saveDecision(questionId) {
    const decision = drafts[questionId];
    if (decision !== "Yes" && decision !== "No") {
      return;
    }
    setSavingId(questionId);
    setPageError("");
    try {
      const token = await user.getIdToken();
      const detail = await apiRequest(`/api/calls/${callId}/items/${questionId}`, {
        token,
        method: "PUT",
        body: {
          reviewerDecision: decision,
          overrideReason: reasons[questionId] || "",
        },
      });
      setCall(detail);
      setDrafts((current) => {
        const next = { ...current };
        delete next[questionId];
        return next;
      });
      setReasons((current) => {
        const next = { ...current };
        delete next[questionId];
        return next;
      });
    } catch (error) {
      setPageError(error.message || "İşlem tamamlanamadı. Lütfen tekrar deneyin.");
    } finally {
      setSavingId("");
    }
  }

  async function revertToAi(questionId) {
    setRevertingId(questionId || "all");
    setPageError("");
    try {
      const token = await user.getIdToken();
      const detail = await apiRequest(`/api/calls/${callId}/evaluation/revert`, {
        token,
        method: "POST",
        body: questionId ? { questionId } : {},
      });
      setCall(detail);
    } catch (error) {
      setPageError(error.message || "İşlem tamamlanamadı. Lütfen tekrar deneyin.");
    } finally {
      setRevertingId("");
    }
  }

  function requestRoleSave() {
    const labels = call ? speakerLabels(call.segments) : [];
    if (!rolesAreValid(labels, roleChoices)) {
      setRoleError("Tam olarak bir temsilci ve en az bir müşteri seçin.");
      setRoleDialog(false);
      return;
    }
    setRoleError("");
    setRoleDialog(true);
  }

  async function confirmRoles() {
    const labels = speakerLabels(call.segments);
    setSavingRoles(true);
    setPageError("");
    try {
      const token = await user.getIdToken();
      const detail = await apiRequest(`/api/calls/${callId}/roles`, {
        token,
        method: "POST",
        body: {
          assignments: labels.map((label) => ({
            speakerLabel: label,
            role: roleChoices[label],
          })),
        },
      });
      setRoleDialog(false);
      setCall(detail);
    } catch (error) {
      setRoleDialog(false);
      setPageError(error.message || "İşlem tamamlanamadı. Lütfen tekrar deneyin.");
    } finally {
      setSavingRoles(false);
    }
  }

  async function saveNote(event) {
    event.preventDefault();
    if (!noteText.trim()) {
      setNoteError("Not metni boş olamaz.");
      return;
    }
    setSavingNote(true);
    setNoteError("");
    setPageError("");
    try {
      const token = await user.getIdToken();
      const detail = await apiRequest(`/api/calls/${callId}/notes`, {
        token,
        method: "POST",
        body: { content: noteText },
      });
      setNoteText("");
      setCall(detail);
    } catch (error) {
      setNoteError(error.message || "İşlem tamamlanamadı. Lütfen tekrar deneyin.");
    } finally {
      setSavingNote(false);
    }
  }

  async function confirmDelete() {
    setDeleting(true);
    setPageError("");
    try {
      const token = await user.getIdToken();
      await apiRequest(`/api/calls/${callId}`, { token, method: "DELETE" });
      navigate("/calls", { replace: true });
    } catch (error) {
      setDeleteDialog(false);
      setDeleting(false);
      const message = error.message || "Silme tamamlanamadı. Çağrı erişilemez durumda kaldı. Silmeyi sürdürebilirsiniz.";
      try {
        await loadCall();
        setPageError(message);
      } catch {
        navigate("/calls", { replace: true, state: { pageError: message } });
      }
    }
  }

  async function resetCsat() {
    setResettingCsat(true);
    setPageError("");
    try {
      const token = await user.getIdToken();
      const detail = await apiRequest(`/api/calls/${callId}/csat`, { token, method: "DELETE" });
      setCall(detail);
    } catch (error) {
      setPageError(error.message || "CSAT oyları sıfırlanamadı.");
    } finally {
      setResettingCsat(false);
    }
  }

  async function openCsatLink() {
    setOpeningLink(true);
    setLinkError("");
    try {
      const token = await user.getIdToken();
      const body = await apiRequest(`/api/calls/${callId}/csat-link`, { token, method: "POST" });
      setLinkToken(body.csatToken || "");
    } catch (error) {
      setLinkError(error.message || "QR kodu oluşturulamadı.");
    } finally {
      setOpeningLink(false);
    }
  }

  async function retryCall() {
    setRetrying(true);
    setPageError("");
    try {
      const token = await user.getIdToken();
      await apiRequest(`/api/calls/${callId}/retry`, { token, method: "POST" });
      await loadCall();
    } catch (error) {
      setPageError(error.message || "İşlem tamamlanamadı. Lütfen tekrar deneyin.");
    } finally {
      setRetrying(false);
    }
  }

  const queueIds = Array.isArray(location.state?.queueIds)
    ? location.state.queueIds.filter((item) => typeof item === "string" && item)
    : null;
  const catalogNeighbors = catalogCalls.filter((item) => item.processingStatus !== "Deleting");
  const neighbors = queueIds && queueIds.includes(callId)
    ? queueIds.map(
        (id) => catalogNeighbors.find((item) => item.callId === id) ?? { callId: id, processingStatus: "Completed" },
      )
    : catalogNeighbors;
  const neighborIndex = neighbors.findIndex((item) => item.callId === callId);

  function openNeighbor(nextId) {
    navigate(`/calls/${nextId}`, { state: location.state });
  }

  useEffect(() => {
    function onKey(event) {
      if (neighborIndex < 0 || neighbors.length < 2) {
        return;
      }
      const tag = event.target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.target?.isContentEditable) {
        return;
      }
      const forward = event.key === "ArrowRight" || event.key === "]";
      const backward = event.key === "ArrowLeft" || event.key === "[";
      if (!forward && !backward) {
        return;
      }
      const next = forward ? neighbors[neighborIndex + 1] : neighbors[neighborIndex - 1];
      if (!next) {
        return;
      }
      event.preventDefault();
      navigate(`/calls/${next.callId}`, { state: location.state });
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [neighborIndex, neighbors, navigate, location.state]);

  useEffect(() => {
    if (!menuOpen) {
      return undefined;
    }
    function onPointer(event) {
      if (!event.target.closest("[data-detail-menu]")) {
        setMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, [menuOpen]);

  if (loading) {
    return <Skeleton lines={6} />;
  }

  if (!call) {
    return (
      <section>
        <Link className="text-sm text-muted" to="/calls">
          Çağrılara dön
        </Link>
        <p className="mt-4 text-sm text-danger" role="alert">
          {pageError || "Çağrı bulunamadı."}
        </p>
      </section>
    );
  }

  const labels = speakerLabels(call.segments);
  const transcriptCorrections = Array.isArray(call.transcriptCorrections) ? call.transcriptCorrections : [];
  const transcriptCorrectionCount = transcriptCorrections.length;
  const audit = auditStatus(call);
  const comments = feedbackComments(call);
  const showRoles = canCorrectRoles(call);
  const starts = Object.fromEntries(call.segments.map((segment) => [segment.segmentId, segment.startTime]));
  const hasMetrics = typeof call.turnCount === "number" || Array.isArray(call.speakerShares);

  return (
    <section className="dossier-sheet">
      <p className="dossier-banner">Kalite Denetim Dosyası</p>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs text-muted">
            {formatCallDate(call.callDate)}
            {" · "}
            {call.callId}
          </p>
          <h1 className="mt-1">{call.representativeName || call.callId}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
            <StatusBadge call={call} />
            <SignalList call={call} />
            <span>
              {sameIdentity(call.representativeName, call.representativeId) ? "Konuşma" : call.representativeId}
              {call.segments.length ? ` · ${call.segments.length} konuşma parçası` : ""}
              {typeof call.turnCount === "number" ? ` · ${call.turnCount} tur` : ""}
            </span>
            <ManualDot call={call} />
          </p>
        </div>
        <div className="no-print flex items-center gap-2">
          <div className="relative" data-detail-menu>
          <button
            type="button"
            aria-expanded={menuOpen}
            aria-haspopup="menu"
            className="btn-ghost"
            onClick={() => setMenuOpen((open) => !open)}
          >
            Diğer
          </button>
          {menuOpen ? (
            <div role="menu" className="panel absolute right-0 z-20 mt-2 w-72 p-3">
              <button type="button" className="block w-full rounded-xl px-2 py-2 text-left text-sm" onClick={() => window.print()}>
                Denetim Dosyasını Yazdır
              </button>
              <label className="mt-2 flex items-start gap-2 text-sm text-muted">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={includeTranscript}
                  onChange={(event) => setIncludeTranscript(event.target.checked)}
                />
                Yazdırmaya tam transkripti dahil et
              </label>
              {call.processingStatus === "Failed" ? (
                <button type="button" className="mt-2 block w-full rounded-xl px-2 py-2 text-left text-sm" onClick={retryCall} disabled={retrying}>
                  {retrying ? "Deneniyor" : "Yeniden dene"}
                </button>
              ) : null}
              {call.hasEvaluation && call.isManuallyOverridden ? (
                <button
                  type="button"
                  className="mt-2 block w-full rounded-xl px-2 py-2 text-left text-sm"
                  onClick={() => revertToAi()}
                  disabled={revertingId === "all"}
                >
                  {revertingId === "all" ? "Dönülüyor" : "AI Kararına Geri Dön"}
                </button>
              ) : null}
              <button type="button" className="mt-2 block w-full rounded-xl px-2 py-2 text-left text-sm text-danger" onClick={() => setDeleteDialog(true)}>
                Sil
              </button>
            </div>
          ) : null}
          </div>
        </div>
      </div>

      {pageError ? (
        <p className="no-print mt-4 text-sm text-danger" role="alert">
          {pageError}
        </p>
      ) : null}
      {call.errorMessage ? <p className="mt-3 max-w-xl text-sm text-muted">{call.errorMessage}</p> : null}
      <div className="panel mt-4 flex flex-wrap items-center justify-between gap-4 p-3">
        <div className="no-print flex items-center gap-3">
          <button type="button" className="btn-primary size-11 shrink-0 rounded-full p-0" onClick={togglePlay} disabled={!audioUrl} aria-label={playing ? "Duraklat" : "Oynat"}>
            {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
          </button>
          <p className="text-sm tabular-nums text-muted">
            {clock(playhead.time)} / {clock(playhead.duration)}
          </p>
        </div>
        <ScoreGauge score={call.currentScore} originalScore={call.hasEvaluation ? call.originalScore : null} />
      </div>
      <div className="dossier-hero mt-4">
        <div id="section-audio" ref={heroAudioRef} className="panel scroll-mt-28 p-4">
          <Waveform
            audioData={audioBuffer}
            progress={playhead.duration ? playhead.time / playhead.duration : 0}
            onSeek={seekRatio}
          />
          {audioUrl ? (
            <audio
              ref={audioRef}
              className="sr-only"
              src={audioUrl}
              onTimeUpdate={onAudioTime}
              onSeeked={onAudioSeeked}
              onLoadedMetadata={onAudioTime}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
            />
          ) : null}
          <TurnRail
            segments={call.segments}
            roles={call.speakerRoles}
            duration={playhead.duration}
            time={playhead.time}
            activeSegmentId={activeSegmentId}
            onSeek={playFrom}
          />
          <div className="mt-3">
            <TalkStack call={call} />
            <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
              <div>
                <dt className="inline">İlk temsilci yanıtı </dt>
                <dd className="inline text-ink">{formatSeconds(call.firstResponseSeconds)}</dd>
              </div>
              <div>
                <dt className="inline">En uzun sessizlik </dt>
                <dd className="inline text-ink">{formatSeconds(call.longestSilenceSeconds)}</dd>
              </div>
            </dl>
            {hasMetrics && Array.isArray(call.speakerShares) && call.speakerShares.length > 0 ? (
              <p className="mt-2 text-xs text-muted">
                {call.speakerShares
                  .map((share) => `${speakerRoleName(share.speakerLabel, call.speakerRoles, labels)} ${formatShare(share.share)}`)
                  .join(" · ")}
              </p>
            ) : null}
          </div>
          <p className={`mt-3 rounded-xl border px-3 py-2 text-sm ${AUDIT_TONE[audit.tone]}`}>{audit.label}</p>
          {audioError ? (
            <p className="mt-3 text-sm text-danger" role="alert">
              {audioError}
            </p>
          ) : null}
        </div>
      </div>

      {neighborIndex >= 0 && neighbors.length > 1 ? (
        <div className="no-print glass mt-4 flex items-center justify-between rounded-full px-3 py-2">
          <button
            type="button"
            className="btn-ghost"
            disabled={neighborIndex <= 0}
            onClick={() => openNeighbor(neighbors[neighborIndex - 1].callId)}
          >
            <ChevronLeft size={16} aria-hidden="true" />
            Önceki
          </button>
          <p className="text-sm tabular-nums text-muted">
            {neighborIndex + 1} / {neighbors.length} çağrı
          </p>
          <button
            type="button"
            className="btn-ghost"
            disabled={neighborIndex >= neighbors.length - 1}
            onClick={() => openNeighbor(neighbors[neighborIndex + 1].callId)}
          >
            Sonraki
            <ChevronRight size={16} aria-hidden="true" />
          </button>
        </div>
      ) : null}

      <div className="split-review mt-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)_20rem]">
        <div className="call-detail-sticky-column space-y-4 xl:pr-1">
          <div
            id="section-transcript"
            className={`scroll-mt-28 ${includeTranscript ? "print-transcript panel p-4" : "print-transcript is-off panel p-4"}`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold">Tam transkript</h2>
                {transcriptCorrectionCount > 0 ? (
                  <>
                    <span className="rounded-full border border-warning/40 bg-warning/10 px-2 py-0.5 text-xs font-medium text-warning">
                      {transcriptCorrectionCount} AI düzeltmesi
                    </span>
                    <InfoTip label="Transkript düzeltmeleri">
                      Ses tanıma hataları değerlendirme sırasında bağlama göre düzeltildi; kayıtlı segment metni
                      değiştirilmez.
                    </InfoTip>
                  </>
                ) : null}
              </div>
              {transcriptCorrectionCount > 0 ? (
                <div
                  className="inline-flex rounded-lg border border-line bg-field p-0.5 text-xs"
                  role="group"
                  aria-label="Transkript görünümü"
                >
                  <button
                    type="button"
                    className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                      transcriptView === "original" ? "bg-canvas text-ink shadow-sm" : "text-muted hover:text-ink"
                    }`}
                    aria-pressed={transcriptView === "original"}
                    onClick={() => {
                      setTranscriptView("original");
                      try {
                        localStorage.setItem(TRANSCRIPT_VIEW_KEY, "original");
                      } catch {
                        /* ignore */
                      }
                    }}
                  >
                    Orijinal
                  </button>
                  <button
                    type="button"
                    className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                      transcriptView === "corrected" ? "bg-canvas text-ink shadow-sm" : "text-muted hover:text-ink"
                    }`}
                    aria-pressed={transcriptView === "corrected"}
                    onClick={() => {
                      setTranscriptView("corrected");
                      try {
                        localStorage.setItem(TRANSCRIPT_VIEW_KEY, "corrected");
                      } catch {
                        /* ignore */
                      }
                    }}
                  >
                    AI okuması
                  </button>
                </div>
              ) : null}
            </div>
            {call.segments.length === 0 ? (
              <p className="mt-3 text-sm text-muted">Transkript henüz yok.</p>
            ) : (
              <ul className="mt-3 flex flex-col gap-2">
                {call.segments.map((segment) => {
                  const active = audioUrl && segment.segmentId === activeSegmentId;
                  const role = call.speakerRoles?.[segment.speakerLabel];
                  const rail = role === "Representative" ? "border-l-ink" : "border-l-muted";
                  const segmentCorrections = correctionsForSegment(transcriptCorrections, segment.segmentId);
                  return (
                    <li key={segment.segmentId}>
                      <button
                        type="button"
                        ref={(node) => {
                          if (node) {
                            segmentRefs.current.set(segment.segmentId, node);
                          } else {
                            segmentRefs.current.delete(segment.segmentId);
                          }
                        }}
                        aria-current={active ? "true" : undefined}
                        title={segment.segmentId}
                        className={`bubble w-full border-l-2 px-3 py-2 text-left ${active ? "is-active border-l-accent" : `${rail} border-line`}`}
                        onClick={() => playFrom(segment.startTime)}
                      >
                        <span className="text-xs text-muted">
                          {speakerTitle(segment.speakerLabel, call.speakerRoles, labels)}
                          {" · "}
                          {clock(segment.startTime)}
                        </span>
                        <span className="mt-1 block text-sm">
                          <span className={transcriptCorrectionCount > 0 ? "print:hidden" : undefined}>
                            <TranscriptSegmentText
                              text={segment.text}
                              corrections={segmentCorrections}
                              mode={transcriptView}
                            />
                          </span>
                          {transcriptCorrectionCount > 0 ? (
                            <span className="hidden print:inline">
                              <TranscriptSegmentText
                                text={segment.text}
                                corrections={segmentCorrections}
                                mode="original"
                              />
                            </span>
                          ) : null}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <div id="section-evaluation" className="panel scroll-mt-28 p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-base font-semibold">Değerlendirme</h2>
              {call.items.length > 0 ? (
                <p className="text-xs text-muted">
                  Bu çağrı · AI ile aynı {agreementCount(call.items).aligned}/{agreementCount(call.items).total}
                </p>
              ) : null}
            </div>
            {call.items.length === 0 ? <p className="mt-3 text-sm text-muted">Değerlendirme henüz yok.</p> : null}
            <ul className="mt-3 flex flex-col gap-3">
              {call.items.map((item) => {
                const draft = drafts[item.questionId];
                const dirty = draft === "Yes" || draft === "No";
                const selected = dirty ? draft : item.reviewerDecision;
                const changed = (item.reviewerDecision && item.reviewerDecision !== item.aiAnswer) || Boolean(item.overrideReason);
                const reasonValue = reasons[item.questionId] !== undefined ? reasons[item.questionId] : item.overrideReason || "";
                const rubric = call.questions.find((question) => question.questionId === item.questionId);
                const uncertaintyBadge = uncertaintyBadgeLabel(item.uncertaintyCode);
                return (
                  <li
                    key={item.questionId}
                    className={`rounded-xl border p-3 ${rubric?.knockout ? "border-l-2 border-l-danger" : "border-line"}`}
                  >
                    <div>
                      <span className="flex flex-wrap items-center gap-2">
                        <span className={`inline-flex rounded-full border px-2 py-0.5 text-xs ${answerClass(item.aiAnswer)}`}>
                          AI {ANSWER_LABELS[item.aiAnswer] || "Yok"}
                        </span>
                        <span className={`inline-flex rounded-full border px-2 py-0.5 text-xs ${answerClass(item.reviewerDecision || "none")}`}>
                          {item.reviewerDecision ? `Karar ${ANSWER_LABELS[item.reviewerDecision]}` : "Karar yok"}
                        </span>
                        {changed ? <span className="text-xs text-muted">Düzeltildi</span> : null}
                        {rubric?.knockout ? <span className="text-xs text-danger">Zorunlu</span> : null}
                        {uncertaintyBadge ? <span className="text-xs text-warning">{uncertaintyBadge}</span> : null}
                      </span>
                      <p className="mt-2 text-sm text-ink">{item.questionText}</p>
                      <p className="mt-1 text-xs text-muted">
                        {item.questionId} / v{item.questionVersion}
                      </p>
                    </div>
                    <div className="mt-3">
                      {item.overrideReason ? (
                        <p className="mt-2 text-sm text-ink">
                          <span className="font-medium text-muted">Düzeltme gerekçesi: </span>
                          {item.overrideReason}
                        </p>
                      ) : null}
                      {item.reviewReason ? (
                        <p
                          className={`mt-2 text-sm ${item.uncertaintyFlag && !item.reviewerDecision ? "text-warning" : "text-muted"}`}
                        >
                          {item.uncertaintyFlag && !item.reviewerDecision ? `İnceleme: ${item.reviewReason}` : item.reviewReason}
                        </p>
                      ) : null}
                      {item.explanation ? (
                        <div className="mt-2">
                          <p className="text-xs font-medium text-muted">Gerekçe:</p>
                          <p className="mt-1 text-sm text-ink">{item.explanation}</p>
                        </div>
                      ) : null}
                      {item.evidence.length > 0 ? (
                        <div className="mt-3">
                          <p className="text-xs font-medium text-muted">Örnek:</p>
                          <ul className="mt-1 flex flex-col gap-1">
                            {item.evidence.map((entry) => (
                              <li key={`${entry.segmentId}-${entry.quote}`}>
                                <button
                                  type="button"
                                  className="print-evidence text-left text-sm text-ink underline"
                                  onClick={() => playFrom(starts[entry.segmentId] ?? 0)}
                                >
                                  {entry.quote}
                                </button>
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                      {item.reviewerDecision || item.overrideReason ? (
                        <button
                          type="button"
                          className="btn-ghost no-print mt-3 h-8 px-3 text-xs disabled:opacity-60"
                          onClick={() => revertToAi(item.questionId)}
                          disabled={revertingId === item.questionId}
                        >
                          {revertingId === item.questionId ? "Dönülüyor" : "AI kararına dön"}
                        </button>
                      ) : null}
                    </div>
                    <div className="no-print mt-3 inline-flex rounded-lg border border-line p-0.5" role="group" aria-label="Karar">
                      {["Yes", "No"].map((value) => (
                        <button
                          key={value}
                          type="button"
                          aria-pressed={selected === value}
                          className={`rounded-md px-3 py-1 text-sm ${selected === value ? "bg-ink text-primary-ink" : "text-muted"}`}
                          onClick={() => setDrafts((current) => ({ ...current, [item.questionId]: value }))}
                        >
                          {ANSWER_LABELS[value]}
                        </button>
                      ))}
                    </div>
                    {dirty && draft !== item.reviewerDecision ? (
                      <div className="no-print mt-3">
                        <label className="block text-sm font-medium" htmlFor={`reason-${item.questionId}`}>
                          Düzeltme gerekçesi
                        </label>
                        <textarea
                          id={`reason-${item.questionId}`}
                          value={reasonValue}
                          maxLength={300}
                          onChange={(event) => setReasons((current) => ({ ...current, [item.questionId]: event.target.value }))}
                          className="field mt-1 text-sm"
                          rows={2}
                        />
                        <p className="text-xs text-muted">Seçim kaydedilmedi. Puan kayıtlı değerde kalır. Gerekçe en fazla 300 karakterdir.</p>
                        <div className="mt-2 flex gap-2">
                          <button
                            type="button"
                            className="btn-primary disabled:opacity-60"
                            onClick={() => saveDecision(item.questionId)}
                            disabled={savingId === item.questionId}
                          >
                            {savingId === item.questionId ? "Kaydediliyor" : "Kaydet"}
                          </button>
                          <button
                            type="button"
                            className="btn-ghost h-8 px-3 text-xs"
                            onClick={() =>
                              setDrafts((current) => {
                                const next = { ...current };
                                delete next[item.questionId];
                                return next;
                              })
                            }
                          >
                            İptal
                          </button>
                        </div>
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
            {call.items.length === 0 && call.questions.length > 0 ? (
              <ul className="mt-3 text-sm text-muted">
                {call.questions.map((question) => (
                  <li key={question.questionId}>
                    {question.questionId} / v{question.version}: {question.text}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </div>

        <div className="space-y-4">
          <div id="section-csat" className="panel scroll-mt-28 p-4 no-print">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold">Müşteri bağlantısı</h2>
                <p className="mt-1 text-xs tabular-nums text-muted">
                  {call.csatCount > 0 ? `${call.csatCount} oy` : "Henüz oy yok"}
                  {typeof call.csatScore === "number" ? ` · ${formatScore(call.csatScore)}` : ""}
                </p>
              </div>
              <button type="button" className="btn-ghost h-8 shrink-0 px-3 text-xs" aria-expanded={qrOpen} onClick={() => setQrOpen((open) => !open)}>
                {qrOpen ? "Gizle" : "Bağlantıyı aç"}
              </button>
            </div>
            {comments.length > 0 ? (
              <div className="mt-3">
                {comments.map((comment) => (
                  <blockquote key={comment} className="mt-2 text-sm text-ink">
                    “{comment}”
                  </blockquote>
                ))}
              </div>
            ) : null}
            {qrOpen ? (
              <div className="mt-3">
                {call.csatCount > 0 ? (
                  <button
                    type="button"
                    className="btn-ghost h-8 px-3 text-xs disabled:opacity-60"
                    onClick={resetCsat}
                    disabled={resettingCsat}
                  >
                    {resettingCsat ? "Sıfırlanıyor" : "CSAT oylarını sıfırla"}
                  </button>
                ) : null}
                {missingPublicOrigin ? (
                  <p className="mt-3 text-sm text-warning" role="status">
                    Telefon için herkese açık adres yok. frontend/.env.local içinde VITE_PUBLIC_ORIGIN tanımlayın (Cloudflare
                    tüneli veya aynı Wi‑Fi’de bilgisayar IP’si, örn. http://192.168.x.x:5173), Vite’ı yeniden başlatın ve
                    sayfayı yenileyin.
                  </p>
                ) : null}
                {csatLink ? (
                  <div className="mt-3">
                    {qrSvg ? <img src={qrSvg} alt="Müşteri değerlendirme QR kodu" width={160} height={160} /> : null}
                    <p className="mt-2 break-all text-xs text-muted">{csatLink}</p>
                    <p className="mt-2 text-xs text-muted">
                      QR’daki adres `https://…trycloudflare.com` ile başlamalıdır. Önce Mac’te bu adresi tarayıcıda açıp
                      uygulamanın geldiğini doğrulayın.
                    </p>
                  </div>
                ) : !csatToken ? (
                  <button
                    type="button"
                    className="btn-primary mt-3 disabled:opacity-60"
                    onClick={openCsatLink}
                    disabled={openingLink}
                  >
                    {openingLink ? "Hazırlanıyor" : "QR kodunu göster"}
                  </button>
                ) : null}
                {linkError ? (
                  <p className="mt-3 text-sm text-danger" role="alert">
                    {linkError}
                  </p>
                ) : null}
              </div>
            ) : null}
          </div>

          {showRoles ? (
            <details
              id="section-roles"
              className="panel scroll-mt-28 p-4 no-print"
              {...(call.processingStatus === "Role Review" ? { open: true } : {})}
            >
              <summary className="cursor-pointer text-base font-semibold">
                {call.processingStatus === "Role Review" ? "Konuşmacı rolleri" : "Konuşmacı rollerini düzenle"}
              </summary>
              <p className="mt-2 text-sm text-muted">Her konuşmacı için bir rol seçin. Bir temsilci ve diğer konuşmacılar için müşteri gerekir.</p>
              <div className="mt-3 flex flex-col gap-3">
                {labels.map((label) => (
                  <label key={label} className="text-sm">
                    {speakerRoleName(label, call.speakerRoles, labels)}
                    <div className="select-control mt-1 w-full">
                      <select
                        className="field w-full"
                        value={roleChoices[label] ?? ""}
                        onChange={(event) => setRoleChoices((current) => ({ ...current, [label]: event.target.value }))}
                      >
                        <option value="">Seçin</option>
                        <option value="Customer">Müşteri</option>
                        <option value="Representative">Temsilci</option>
                      </select>
                      <ChevronDown className="select-chevron" aria-hidden="true" />
                    </div>
                  </label>
                ))}
              </div>
              {roleError ? (
                <p className="mt-3 text-sm text-danger" role="alert">
                  {roleError}
                </p>
              ) : null}
              <button type="button" className="btn-primary mt-4" onClick={requestRoleSave}>
                Rolleri kaydet
              </button>
            </details>
          ) : null}

          <div id="section-notes" className="panel scroll-mt-28 p-4">
            <button type="button" className="text-base font-semibold" aria-expanded={notesOpen} onClick={() => setNotesOpen((open) => !open)}>
              Not ({call.notes.length})
            </button>
            <p className="mt-1 text-xs text-muted">Notlar puanı değiştirmez.</p>
            <div className={notesOpen ? "print-collapse" : "print-collapse is-shut hidden"}>
              {call.notes.length === 0 ? <p className="mt-3 text-sm text-muted">Henüz not yok.</p> : null}
              <ul className="mt-3 flex flex-col gap-3">
                {call.notes.map((note) => (
                  <li key={note.noteId} className="rounded-xl border border-line px-3 py-2">
                    <p className="text-sm">{note.content}</p>
                    <p className="mt-1 text-xs text-muted">
                      {note.authorEmail || note.authorId}
                      {note.createdAt ? ` · ${formatStamp(note.createdAt)}` : ""}
                    </p>
                  </li>
                ))}
              </ul>
              <form onSubmit={saveNote} className="no-print mt-4">
                <label className="block text-sm font-medium" htmlFor="note">
                  Yeni not
                </label>
                <textarea
                  id="note"
                  value={noteText}
                  onChange={(event) => setNoteText(event.target.value)}
                  className="field mt-1"
                  rows={3}
                />
                {noteError ? (
                  <p className="mt-2 text-sm text-danger" role="alert">
                    {noteError}
                  </p>
                ) : null}
                <button type="submit" className="btn-primary mt-3 disabled:opacity-60" disabled={savingNote}>
                  {savingNote ? "Kaydediliyor" : "Notu kaydet"}
                </button>
              </form>
            </div>
          </div>
        </div>
      </div>

      {roleDialog ? (
        <ConfirmDialog
          title="Rol düzeltmesini onayla"
          body={
            call.hasEvaluation
              ? "Onay, mevcut değerlendirmeyi ve tüm değerlendirici kararlarını siler. Ses, transkript, korunan sorular ve genel notlar kalır. Ardından aynı transkript ile yeniden değerlendirme kuyruğa alınır."
              : "Kayıtlı bir değerlendirme yok. Onay, seçilen rolleri kaydeder ve ilk değerlendirmeyi aynı transkript ile kuyruğa alır. Varsayılan rol veya puan üretilmez."
          }
          onClose={() => {
            if (!savingRoles) {
              setRoleDialog(false);
            }
          }}
        >
          <button type="button" className="btn-ghost" onClick={() => setRoleDialog(false)} disabled={savingRoles}>
            Vazgeç
          </button>
          <button type="button" className="btn-primary disabled:opacity-60" onClick={confirmRoles} disabled={savingRoles}>
            {savingRoles ? "Kaydediliyor" : "Onayla"}
          </button>
        </ConfirmDialog>
      ) : null}

      <AudioMiniPlayer
        visible={miniPlayerVisible && Boolean(audioUrl)}
        playing={playing}
        disabled={!audioUrl}
        time={playhead.time}
        duration={playhead.duration}
        onToggle={togglePlay}
      />

      {deleteDialog ? (
        <ConfirmDialog
          title={`${call.callId} silinsin mi?`}
          body="Ses kaydı, transkript, korunan soru kopyası, değerlendirme, yanıt kararları ve notlar kaldırılacak. Çağrıya erişim kapanacak ve çağrı performans hesabından çıkacak."
          onClose={() => {
            if (!deleting) {
              setDeleteDialog(false);
            }
          }}
        >
          <button type="button" className="btn-ghost" onClick={() => setDeleteDialog(false)} disabled={deleting}>
            Vazgeç
          </button>
          <button type="button" className="btn-danger disabled:opacity-60" onClick={confirmDelete} disabled={deleting}>
            {deleting ? "Siliniyor" : "Sil"}
          </button>
        </ConfirmDialog>
      ) : null}
    </section>
  );
}

function ConfirmDialog({ title, body, onClose, children }) {
  const ref = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const node = ref.current;
    node?.querySelector("button")?.focus();
    function onKey(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab" || !node) {
        return;
      }
      const focusable = [...node.querySelectorAll("button")].filter((element) => !element.disabled);
      if (focusable.length === 0) {
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="no-print fixed inset-0 z-30 grid place-items-center bg-canvas/70 px-4" onMouseDown={onClose}>
      <div
        ref={ref}
        className="panel w-full max-w-lg p-5"
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <h2 id="confirm-title" className="text-lg font-semibold">{title}</h2>
        <p className="mt-3 text-sm text-muted">{body}</p>
        <div className="mt-4 flex justify-end gap-2">{children}</div>
      </div>
    </div>
  );
}
