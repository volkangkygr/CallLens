import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import QRCode from "qrcode";
import { apiBlob, apiRequest } from "../api";
import { activeSegment } from "../audioSync";
import { MismatchBadge, SignalBadges, callBadge, csatSummary, sameIdentity, scoreLabel } from "./CallsPage";

const ACTIVE_TICK_MS = 250;

const ANSWER_LABELS = {
  Yes: "Evet",
  No: "Hayır",
  Unresolved: "Yanıtlanmamış",
};

function formatCallDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) {
    return value;
  }
  return `${match[3]}.${match[2]}.${match[1]}`;
}

function formatSeconds(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "—";
  }
  const text = value.toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  return `${text} sn`;
}

function formatShare(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "—";
  }
  return `${(value * 100).toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })}%`;
}

function hasTalkMetrics(call) {
  return typeof call?.turnCount === "number" || Array.isArray(call?.speakerShares);
}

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

function speakerTitle(label, roles) {
  if (roles[label] === "Customer") {
    return "Müşteri";
  }
  if (roles[label] === "Representative") {
    return "Temsilci";
  }
  return `Konuşmacı atanmadı (${label})`;
}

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

export default function CallDetailPage() {
  const { callId } = useParams();
  const navigate = useNavigate();
  const { user } = useOutletContext();
  const audioRef = useRef(null);
  const segmentRefs = useRef(new Map());
  const activeTick = useRef(0);
  const roleSync = useRef("");
  const [call, setCall] = useState(null);
  const [includeTranscript, setIncludeTranscript] = useState(false);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [audioUrl, setAudioUrl] = useState("");
  const [audioError, setAudioError] = useState("");
  const [activeSegmentId, setActiveSegmentId] = useState("");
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
  const [deleteDialog, setDeleteDialog] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [linkToken, setLinkToken] = useState("");
  const [linkError, setLinkError] = useState("");
  const [openingLink, setOpeningLink] = useState(false);
  const [resettingCsat, setResettingCsat] = useState(false);
  const [qrSvg, setQrSvg] = useState("");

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
      const votesChanged = current?.csatCount !== summary.csatCount;
      const stageChanged = current?.processingStage !== summary.processingStage;
      if (!current || scoreChanged || statusChanged || votesChanged || stageChanged) {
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
    }, 3000);

    function onVisibility() {
      if (document.visibilityState === "visible") {
        pulse().catch(() => {});
      }
    }

    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [user, callId, loadCall]);

  const csatToken = linkToken || call?.csatToken || "";
  const publicOrigin = import.meta.env.VITE_PUBLIC_ORIGIN || window.location.origin;
  const csatLink = csatToken ? `${String(publicOrigin).replace(/\/$/, "")}/csat/${csatToken}` : "";
  let localQr = false;
  try {
    const host = new URL(publicOrigin).hostname;
    localQr = host === "localhost" || host === "127.0.0.1";
  } catch {
    localQr = false;
  }

  useEffect(() => {
    if (!csatLink) {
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
  }, [csatLink]);

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    setAudioUrl("");
    setAudioError("");
    setActiveSegmentId("");
    user
      .getIdToken()
      .then((token) => apiBlob(`/api/calls/${callId}/audio`, { token }))
      .then((blob) => {
        const url = URL.createObjectURL(blob);
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        objectUrl = url;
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
    if (!activeSegmentId) {
      return;
    }
    segmentRefs.current.get(activeSegmentId)?.scrollIntoView({
      block: "nearest",
      behavior: "smooth",
    });
  }, [activeSegmentId]);

  function playFrom(startTime) {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    audio.currentTime = Number(startTime) || 0;
    audio.play().catch(() => {});
  }

  function onAudioTime(event) {
    syncActiveSegment(event.currentTarget.currentTime, false);
  }

  function onAudioSeeked(event) {
    syncActiveSegment(event.currentTarget.currentTime, true);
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

  if (loading) {
    return <p className="text-slate-600">Yükleniyor</p>;
  }

  if (!call) {
    return (
      <section>
        <Link className="text-sm text-slate-600 underline" to="/calls">
          Çağrılara dön
        </Link>
        <p className="mt-4 text-sm text-red-700" role="alert">
          {pageError || "Çağrı bulunamadı."}
        </p>
      </section>
    );
  }

  const badge = callBadge(call);
  const labels = speakerLabels(call.segments);
  const showRoles = canCorrectRoles(call);
  const starts = Object.fromEntries(call.segments.map((segment) => [segment.segmentId, segment.startTime]));

  return (
    <section className="dossier-sheet max-w-4xl">
      <p className="dossier-banner">Kalite Denetim Dosyası</p>
      <Link className="no-print text-sm text-slate-600 underline" to="/calls">
        Çağrılara dön
      </Link>
      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{call.callId}</h1>
          <p className="mt-1 text-sm text-slate-600">
            {call.representativeName}
            {sameIdentity(call.representativeName, call.representativeId)
              ? ""
              : ` · ${call.representativeId}`}
            {" · "}
            {formatCallDate(call.callDate)}
          </p>
            <div className="mt-3 flex flex-wrap items-center gap-3">
            {badge ? (
              <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${badge.className}`}>
                {badge.label}
              </span>
            ) : null}
            {call.isManuallyOverridden ? (
              <span className="inline-flex rounded-full bg-violet-100 px-2.5 py-1 text-xs font-medium text-violet-950">
                Manuel Düzenlendi
              </span>
            ) : null}
            <MismatchBadge call={call} />
            <SignalBadges call={call} />
          </div>
          <div className="mt-3 flex flex-wrap gap-4 rounded-md border border-slate-200 bg-white px-3 py-2">
            <p className="text-sm text-slate-800">
              Güncel Puan: {scoreLabel(call.currentScore)}
            </p>
            <p className="text-sm text-slate-800">
              Müşteri CSAT: {csatSummary(call)}
            </p>
            {call.hasEvaluation ? (
              <p className="text-sm text-slate-600">
                Özgün AI Puanı: {scoreLabel(call.originalScore)}
              </p>
            ) : (
              <p className="dossier-original text-sm text-slate-600">
                Özgün AI Puanı: {scoreLabel(call.originalScore)}
              </p>
            )}
          </div>
          {call.errorMessage ? (
            <p className="mt-2 max-w-xl text-sm text-slate-700">{call.errorMessage}</p>
          ) : null}
        </div>
        <div className="no-print flex flex-col items-end gap-2">
          <button
            type="button"
            className="rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white"
            onClick={() => window.print()}
          >
            Denetim Dosyasını Yazdır
          </button>
          <label className="flex max-w-xs items-start gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="mt-1"
              checked={includeTranscript}
              onChange={(event) => setIncludeTranscript(event.target.checked)}
            />
            Yazdırmaya tam transkripti dahil et
          </label>
        <div className="flex gap-2">
          {call.processingStatus === "Failed" ? (
            <button
              type="button"
              className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium disabled:opacity-60"
              onClick={retryCall}
              disabled={retrying}
            >
              {retrying ? "Deneniyor" : "Yeniden dene"}
            </button>
          ) : null}
          <button
            type="button"
            className="rounded-md border border-red-300 px-3 py-2 text-sm font-medium text-red-800"
            onClick={() => setDeleteDialog(true)}
          >
            Çağrıyı sil
          </button>
          {call.hasEvaluation && call.isManuallyOverridden ? (
            <button
              type="button"
              className="rounded-md border border-violet-300 px-3 py-2 text-sm font-medium text-violet-950 disabled:opacity-60"
              onClick={() => revertToAi()}
              disabled={revertingId === "all"}
            >
              {revertingId === "all" ? "Dönülüyor" : "AI Kararına Geri Dön"}
            </button>
          ) : null}
        </div>
        </div>
      </div>

      {pageError ? (
        <p className="no-print mt-4 text-sm text-red-700" role="alert">
          {pageError}
        </p>
      ) : null}

      <div className="no-print mt-6 rounded-lg bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h2 className="font-medium">Müşteri Değerlendirme QR Kodu</h2>
          {call.csatCount > 0 ? (
            <button
              type="button"
              className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-800 disabled:opacity-60"
              onClick={resetCsat}
              disabled={resettingCsat}
            >
              {resettingCsat ? "Sıfırlanıyor" : "CSAT Oylarını Sıfırla"}
            </button>
          ) : null}
        </div>
        {call.csatLastComment ? (
          <blockquote className="mt-3 border-l-4 border-slate-400 bg-slate-50 px-3 py-2 text-sm text-slate-800">
            Son Müşteri Yorumu: “{call.csatLastComment}”
          </blockquote>
        ) : null}
        {Array.isArray(call.csatComments)
          ? call.csatComments
              .filter((comment) => comment && comment !== call.csatLastComment)
              .map((comment, index) => (
                <blockquote
                  key={`${index}-${comment}`}
                  className="mt-2 border-l-4 border-slate-200 px-3 py-2 text-sm text-slate-600"
                >
                  Müşteri yorumu: “{comment}”
                </blockquote>
              ))
          : null}
        {csatLink ? (
          <div className="mt-3 flex flex-wrap items-start gap-4">
            {qrSvg ? (
              <img src={qrSvg} alt="Müşteri değerlendirme QR kodu" width={220} height={220} />
            ) : null}
            <div className="min-w-0 flex-1">
              <p className="break-all text-sm text-slate-700">{csatLink}</p>
              {localQr ? (
                <p className="mt-2 text-sm text-amber-900">
                  Bu bağlantı yalnızca bu bilgisayarda açılır. Sunumu tünel adresinden açın.
                </p>
              ) : null}
            </div>
          </div>
        ) : (
          <button
            type="button"
            className="mt-3 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            onClick={openCsatLink}
            disabled={openingLink}
          >
            {openingLink ? "Hazırlanıyor" : "QR kodunu göster"}
          </button>
        )}
        {linkError ? (
          <p className="mt-3 text-sm text-red-700" role="alert">
            {linkError}
          </p>
        ) : null}
      </div>

      <div className="no-print mt-6 rounded-lg bg-white p-4 shadow-sm">
        <h2 className="font-medium">Ses kaydı</h2>
        {audioUrl ? (
          <audio
            ref={audioRef}
            className="mt-3 w-full"
            controls
            src={audioUrl}
            onTimeUpdate={onAudioTime}
            onSeeked={onAudioSeeked}
          />
        ) : null}
        {audioError ? (
          <p className="mt-3 text-sm text-red-700" role="alert">
            {audioError}
          </p>
        ) : null}
      </div>

      <div className="mt-6 rounded-lg bg-white p-4 shadow-sm">
        <h2 className="font-medium">Transkript</h2>
        {hasTalkMetrics(call) ? (
          <div className="mt-3 rounded-md bg-slate-50 px-3 py-2">
            <p className="text-sm font-medium text-slate-900">Konuşma Dağılımı & Sessizlik</p>
            <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-700">
              <div>
                <dt className="inline text-slate-500">Temsilci </dt>
                <dd className="inline">{formatSeconds(call.representativeTalkSeconds)}</dd>
              </div>
              <div>
                <dt className="inline text-slate-500">Müşteri </dt>
                <dd className="inline">{formatSeconds(call.customerTalkSeconds)}</dd>
              </div>
              <div>
                <dt className="inline text-slate-500">Örtüşme </dt>
                <dd className="inline">{formatSeconds(call.overlapSeconds)}</dd>
              </div>
              <div>
                <dt className="inline text-slate-500">Sessizlik </dt>
                <dd className="inline">{formatSeconds(call.silenceSeconds)}</dd>
              </div>
              <div>
                <dt className="inline text-slate-500">En uzun sessizlik </dt>
                <dd className="inline">{formatSeconds(call.longestSilenceSeconds)}</dd>
              </div>
              <div>
                <dt className="inline text-slate-500">İlk temsilci yanıtı </dt>
                <dd className="inline">{formatSeconds(call.firstResponseSeconds)}</dd>
              </div>
              <div>
                <dt className="inline text-slate-500">Tur </dt>
                <dd className="inline">{call.turnCount}</dd>
              </div>
            </dl>
            {Array.isArray(call.speakerShares) && call.speakerShares.length > 0 ? (
              <p className="mt-2 text-xs text-slate-600">
                {call.speakerShares
                  .map((share) => `${share.speakerLabel} ${formatShare(share.share)}`)
                  .join(" · ")}
              </p>
            ) : null}
          </div>
        ) : (
          <p className="mt-3 text-sm text-slate-600">Ölçüm yok</p>
        )}
        <div className={includeTranscript ? "print-transcript" : "print-transcript is-off"}>
        <h3 className="mt-4 text-sm font-medium text-slate-900">Tam transkript</h3>
        {call.segments.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">Transkript henüz yok.</p>
        ) : (
          <ul className="mt-3 flex flex-col gap-2">
            {call.segments.map((segment) => {
              const active = audioUrl && segment.segmentId === activeSegmentId;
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
                    className={`w-full rounded-md border px-3 py-2 text-left ${
                      active
                        ? "border-sky-500 bg-sky-50"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                    onClick={() => playFrom(segment.startTime)}
                  >
                    <span className="text-xs font-medium text-slate-500">
                      {segment.segmentId}
                      {" · "}
                      {speakerTitle(segment.speakerLabel, call.speakerRoles)}
                      {" · "}
                      {segment.speakerLabel}
                    </span>
                    <span className="mt-1 block text-sm text-slate-900">{segment.text}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        </div>
      </div>

      <div className="mt-6 rounded-lg bg-white p-4 shadow-sm">
        <h2 className="font-medium">Değerlendirme</h2>
        {call.items.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">Değerlendirme henüz yok.</p>
        ) : (
          <ul className="mt-3 flex flex-col gap-4">
            {call.items.map((item) => {
              const draft = drafts[item.questionId];
              const dirty = draft === "Yes" || draft === "No";
              const selected = dirty ? draft : item.reviewerDecision;
              const changed =
                (item.reviewerDecision && item.reviewerDecision !== item.aiAnswer) ||
                Boolean(item.overrideReason);
              const reasonValue =
                reasons[item.questionId] !== undefined
                  ? reasons[item.questionId]
                  : item.overrideReason || "";
              const rubric = call.questions.find((question) => question.questionId === item.questionId);
              return (
                <li
                  key={item.questionId}
                  className={`rounded-md border p-3 ${
                    changed ? "border-violet-400 bg-violet-50" : "border-slate-200"
                  }`}
                >
                  <p className="text-sm font-medium text-slate-900">
                    {item.questionId} / v{item.questionVersion}
                    {rubric?.knockout ? " · Zorunlu kriter" : ""}
                  </p>
                  <p className="mt-1 text-sm text-slate-800">{item.questionText}</p>
                  <p className="mt-3 text-sm text-slate-700">
                    Özgün AI yanıtı: {ANSWER_LABELS[item.aiAnswer] || item.aiAnswer}
                  </p>
                  <p className="mt-1 text-sm text-slate-700">
                    Değerlendirici kararı: {item.reviewerDecision ? ANSWER_LABELS[item.reviewerDecision] : "Yok"}
                  </p>
                  {item.overrideReason ? (
                    <p className="mt-1 text-sm text-violet-950">Düzeltme gerekçesi: {item.overrideReason}</p>
                  ) : null}
                  {item.reviewReason ? (
                    <p
                      className={`mt-2 text-sm ${
                        item.uncertaintyFlag && !item.reviewerDecision
                          ? "text-amber-950"
                          : "text-slate-700"
                      }`}
                    >
                      {item.uncertaintyFlag && !item.reviewerDecision
                        ? `İnceleme: ${item.reviewReason}`
                        : item.reviewReason}
                    </p>
                  ) : null}
                  {item.explanation ? (
                    <p className="mt-2 text-sm text-slate-700">{item.explanation}</p>
                  ) : null}
                  {item.evidence.length > 0 ? (
                    <ul className="mt-2 flex flex-col gap-1">
                      {item.evidence.map((entry) => (
                        <li key={`${entry.segmentId}-${entry.quote}`}>
                          <button
                            type="button"
                            className="print-evidence text-left text-sm text-slate-600 underline"
                            onClick={() => playFrom(starts[entry.segmentId] ?? 0)}
                          >
                            {entry.segmentId}: {entry.quote}
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <fieldset className="no-print mt-3 flex gap-4 text-sm">
                    <legend className="sr-only">Karar</legend>
                    {["Yes", "No"].map((value) => (
                      <label key={value} className="inline-flex items-center gap-2">
                        <input
                          type="radio"
                          name={`decision-${item.questionId}`}
                          checked={selected === value}
                          onChange={() =>
                            setDrafts((current) => ({ ...current, [item.questionId]: value }))
                          }
                        />
                        {ANSWER_LABELS[value]}
                      </label>
                    ))}
                  </fieldset>
                  {dirty && draft !== item.reviewerDecision ? (
                    <div className="no-print mt-3">
                      <label className="block text-sm font-medium text-slate-800" htmlFor={`reason-${item.questionId}`}>
                        Düzeltme gerekçesi
                      </label>
                      <textarea
                        id={`reason-${item.questionId}`}
                        value={reasonValue}
                        maxLength={300}
                        onChange={(event) =>
                          setReasons((current) => ({
                            ...current,
                            [item.questionId]: event.target.value,
                          }))
                        }
                        className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                        rows={2}
                      />
                      <p className="text-xs text-slate-500">
                        Seçim kaydedilmedi. Puan kayıtlı değerde kalır. Gerekçe en fazla 300 karakterdir.
                      </p>
                      <div className="mt-2 flex gap-2">
                        <button
                          type="button"
                          className="rounded-md bg-slate-900 px-3 py-1.5 text-sm text-white disabled:opacity-60"
                          onClick={() => saveDecision(item.questionId)}
                          disabled={savingId === item.questionId}
                        >
                          {savingId === item.questionId ? "Kaydediliyor" : "Kaydet"}
                        </button>
                        <button
                          type="button"
                          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm"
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
                  {item.reviewerDecision || item.overrideReason ? (
                    <button
                      type="button"
                      className="no-print mt-3 rounded-md border border-violet-300 px-3 py-1.5 text-sm font-medium text-violet-950 disabled:opacity-60"
                      onClick={() => revertToAi(item.questionId)}
                      disabled={revertingId === item.questionId}
                    >
                      {revertingId === item.questionId ? "Dönülüyor" : "AI Kararına Geri Dön"}
                    </button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
        {call.items.length === 0 && call.questions.length > 0 ? (
          <ul className="mt-3 text-sm text-slate-700">
            {call.questions.map((question) => (
              <li key={question.questionId}>
                {question.questionId} / v{question.version}: {question.text}
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      {showRoles ? (
        <details
          key={call.callId}
          className="no-print mt-6 rounded-lg bg-white p-4 shadow-sm"
          {...(call.processingStatus === "Role Review" ? { open: true } : {})}
        >
          <summary className="cursor-pointer font-medium">
            {call.processingStatus === "Role Review"
              ? "Konuşmacı rolleri"
              : "Konuşmacı rollerini düzenle"}
          </summary>
          <p className="mt-2 text-sm text-slate-600">
            Her konuşmacı için bir rol seçin. Bir temsilci ve diğer konuşmacılar için müşteri gerekir.
          </p>
          <div className="mt-3 flex flex-col gap-3">
            {labels.map((label) => (
              <label key={label} className="text-sm text-slate-800">
                {label}
                <select
                  className="mt-1 block w-full max-w-xs rounded-md border border-slate-300 px-3 py-2"
                  value={roleChoices[label] ?? ""}
                  onChange={(event) =>
                    setRoleChoices((current) => ({ ...current, [label]: event.target.value }))
                  }
                >
                  <option value="">Seçin</option>
                  <option value="Customer">Müşteri</option>
                  <option value="Representative">Temsilci</option>
                </select>
              </label>
            ))}
          </div>
          {roleError ? (
            <p className="mt-3 text-sm text-red-700" role="alert">
              {roleError}
            </p>
          ) : null}
          <button
            type="button"
            className="mt-4 rounded-md bg-slate-900 px-3 py-2 text-sm text-white"
            onClick={requestRoleSave}
          >
            Rolleri kaydet
          </button>
        </details>
      ) : null}

      <div className="mt-6 rounded-lg bg-white p-4 shadow-sm">
        <h2 className="font-medium">Genel notlar</h2>
        <p className="mt-2 text-sm text-slate-600">Notlar puanı değiştirmez.</p>
        {call.notes.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">Henüz not yok.</p>
        ) : (
          <ul className="mt-3 flex flex-col gap-3">
            {call.notes.map((note) => (
              <li key={note.noteId} className="rounded-md border border-slate-200 px-3 py-2">
                <p className="text-sm text-slate-900">{note.content}</p>
                <p className="mt-1 text-xs text-slate-500">
                  {note.authorEmail || note.authorId}
                  {note.createdAt ? ` · ${formatStamp(note.createdAt)}` : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
        <form onSubmit={saveNote} className="no-print mt-4">
          <label className="block text-sm font-medium text-slate-800" htmlFor="note">
            Yeni not
          </label>
          <textarea
            id="note"
            value={noteText}
            onChange={(event) => setNoteText(event.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
            rows={3}
          />
          {noteError ? (
            <p className="mt-2 text-sm text-red-700" role="alert">
              {noteError}
            </p>
          ) : null}
          <button
            type="submit"
            className="mt-3 rounded-md bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-60"
            disabled={savingNote}
          >
            {savingNote ? "Kaydediliyor" : "Notu kaydet"}
          </button>
        </form>
      </div>

      {roleDialog ? (
        <div className="no-print fixed inset-0 z-10 grid place-items-center bg-slate-900/40 px-4">
          <div className="w-full max-w-lg rounded-lg bg-white p-5 shadow-lg" role="dialog">
            <h2 className="text-lg font-semibold">Rol düzeltmesini onayla</h2>
            <p className="mt-3 text-sm text-slate-700">
              {call.hasEvaluation
                ? "Onay, mevcut değerlendirmeyi ve tüm değerlendirici kararlarını siler. Ses, transkript, korunan sorular ve genel notlar kalır. Ardından aynı transkript ile yeniden değerlendirme kuyruğa alınır."
                : "Kayıtlı bir değerlendirme yok. Onay, seçilen rolleri kaydeder ve ilk değerlendirmeyi aynı transkript ile kuyruğa alır. Varsayılan rol veya puan üretilmez."}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="rounded-md border border-slate-300 px-3 py-2 text-sm"
                onClick={() => setRoleDialog(false)}
                disabled={savingRoles}
              >
                Vazgeç
              </button>
              <button
                type="button"
                className="rounded-md bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-60"
                onClick={confirmRoles}
                disabled={savingRoles}
              >
                {savingRoles ? "Kaydediliyor" : "Onayla"}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {deleteDialog ? (
        <div className="no-print fixed inset-0 z-10 grid place-items-center bg-slate-900/40 px-4">
          <div className="w-full max-w-lg rounded-lg bg-white p-5 shadow-lg" role="dialog">
            <h2 className="text-lg font-semibold">{call.callId} silinsin mi?</h2>
            <p className="mt-3 text-sm text-slate-700">
              Ses kaydı, transkript, korunan soru kopyası, değerlendirme, yanıt kararları ve notlar
              kaldırılacak. Çağrıya erişim kapanacak ve çağrı performans hesabından çıkacak.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="rounded-md border border-slate-300 px-3 py-2 text-sm"
                onClick={() => setDeleteDialog(false)}
                disabled={deleting}
              >
                Vazgeç
              </button>
              <button
                type="button"
                className="rounded-md bg-red-700 px-3 py-2 text-sm text-white disabled:opacity-60"
                onClick={confirmDelete}
                disabled={deleting}
              >
                {deleting ? "Siliniyor" : "Sil"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
