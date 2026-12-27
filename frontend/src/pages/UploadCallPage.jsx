import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { Link, useNavigate, useOutletContext } from "react-router-dom";
import { apiRequest, apiUpload } from "../api";
import { classifyLocalFile, suggestRepresentativeId } from "../bulkUpload";
import PageHeader from "../components/PageHeader";
import Skeleton from "../components/Skeleton";
import { clampIsoDayToToday, sameIdentity, todayIsoDay } from "../present";

export default function UploadCallPage() {
  const { user } = useOutletContext();
  const navigate = useNavigate();
  const [representatives, setRepresentatives] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [representativeId, setRepresentativeId] = useState("");
  const [callDate, setCallDate] = useState(todayIsoDay);
  const [files, setFiles] = useState([]);
  const [report, setReport] = useState(null);
  const [dragOver, setDragOver] = useState(false);

  useEffect(() => {
    let active = true;
    async function load() {
      const token = await user.getIdToken();
      const items = await apiRequest("/api/representatives?active_only=true", { token });
      if (!active) {
        return;
      }
      setRepresentatives(items);
      setPageError("");
      if (items.length > 0) {
        setRepresentativeId(items[0].representativeId);
      }
    }
    load()
      .catch((error) => {
        if (active) {
          setPageError(error.message || "Temsilciler yüklenemedi.");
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
  }, [user]);

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError("");
    setReport(null);
    if (!representativeId) {
      setFormError("Aktif bir temsilci seçin.");
      return;
    }
    if (!callDate) {
      setFormError("Çağrı tarihi gerekli.");
      return;
    }
    if (files.length === 0) {
      setFormError("Bir ses dosyası seçin.");
      return;
    }
    const localRejected = [];
    const accepted = [];
    for (const file of files) {
      const row = classifyLocalFile(file);
      if (row.accepted) {
        accepted.push(file);
      } else {
        localRejected.push(row);
      }
    }
    if (accepted.length === 0) {
      setReport({ queued: [], rejected: localRejected });
      return;
    }
    setSaving(true);
    try {
      const token = await user.getIdToken();
      const formData = new FormData();
      formData.append("callDate", callDate);
      formData.append("representativeId", representativeId);
      for (const file of accepted) {
        formData.append("files", file);
      }
      const result = await apiUpload("/api/calls/batch", { token, formData });
      setReport({
        queued: result.queued ?? [],
        rejected: [...localRejected, ...(result.rejected ?? [])],
      });
      setFiles([]);
    } catch (error) {
      setFormError(error.message || "Çağrı yüklenemedi.");
    } finally {
      setSaving(false);
    }
  }

  const preview = files.map((file) => ({ file, row: classifyLocalFile(file) }));
  const queuedCount = preview.filter((item) => item.row.accepted).length;
  const selectedRepresentative = representatives.find((item) => item.representativeId === representativeId);
  const selectedName = selectedRepresentative?.fullName || selectedRepresentative?.name || "";

  function chooseFiles(list) {
    const next = Array.from(list ?? []);
    setFiles(next);
    const suggested = suggestRepresentativeId(next, representatives);
    if (suggested) {
      setRepresentativeId(suggested);
    }
  }

  return (
    <section>
      <PageHeader
        eyebrow="İnceleme"
        title="Çağrı Yükle"
        description="Kayıtları kuyruğa ekleyin; dosyalar mevcut kurala göre sırayla işlenir."
      />
      <ul className="mt-3 flex flex-wrap gap-2 text-xs text-muted">
        <li className="rounded-full border border-line px-3 py-1">MP3 / WAV</li>
        <li className="rounded-full border border-line px-3 py-1">En fazla 50 MB</li>
        <li className="rounded-full border border-line px-3 py-1">En fazla 10 dk</li>
        <li className="rounded-full border border-line px-3 py-1">2–4 konuşmacı</li>
      </ul>

      {pageError ? (
        <p className="mt-4 text-sm text-danger" role="alert">
          {pageError}
        </p>
      ) : null}
      {loading ? <Skeleton lines={3} /> : null}

      {!loading && !pageError ? (
        <form onSubmit={handleSubmit} className="panel mt-6 grid gap-6 p-5 lg:grid-cols-2">
          <div
            className={`flex min-h-56 flex-col items-center justify-center rounded-xl border border-dashed px-4 py-8 text-center ${dragOver ? "border-ink bg-raised" : "border-line"}`}
            onDragOver={(event) => {
              event.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragOver(false);
              chooseFiles(event.dataTransfer.files);
            }}
          >
            <p className="text-sm text-ink">Dosyaları bırakın</p>
            <label className="mt-3 inline-block text-sm font-medium text-ink underline" htmlFor="call-file">
              veya seçin
              <input
                id="call-file"
                type="file"
                multiple
                accept=".mp3,.wav,audio/mpeg,audio/wav"
                onChange={(event) => chooseFiles(event.target.files)}
                className="sr-only"
              />
            </label>
            {preview.length > 0 ? (
              <ul className="mt-4 w-full space-y-1 text-left text-sm">
                {preview.map(({ file, row }) => (
                  <li key={`${file.name}-${file.size}`} className={row.accepted ? "text-ink" : "text-danger"}>
                    {file.name}
                    <span className="ml-2 text-xs text-muted">{formatBytes(file.size)}</span>
                    {row.accepted ? null : <span className="ml-2">{row.detail}</span>}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
          <div>
            <label className="block text-sm font-medium" htmlFor="representative">
              Temsilci
            </label>
            {representatives.length === 0 ? (
              <p className="mt-2 text-sm text-muted">
                Aktif temsilci yok.{" "}
                <Link to="/representatives" className="font-medium text-ink underline">
                  Temsilciler sayfasından bir temsilci ekleyin.
                </Link>
              </p>
            ) : (
              <div className="select-control mt-2">
                <select
                  id="representative"
                  required
                  value={representativeId}
                  onChange={(event) => setRepresentativeId(event.target.value)}
                  className="field"
                >
                  {representatives.map((item) => {
                    const name = item.fullName || item.name;
                    return (
                      <option key={item.representativeId} value={item.representativeId}>
                        {sameIdentity(name, item.representativeId) ? name : `${name} · ${item.representativeId}`}
                      </option>
                    );
                  })}
                </select>
                <ChevronDown className="select-chevron" aria-hidden="true" />
              </div>
            )}
            <label className="mt-5 block text-sm font-medium" htmlFor="call-date">
              Çağrı tarihi
            </label>
            <input
              id="call-date"
              type="date"
              value={callDate}
              max={todayIsoDay()}
              onChange={(event) => setCallDate(clampIsoDayToToday(event.target.value))}
              className="field mt-1"
            />
            {formError ? (
              <p className="mt-4 text-sm text-danger" role="alert">
                {formError}
              </p>
            ) : null}
            {selectedName ? (
              <p className="mt-4 text-sm text-ink">
                Seçili temsilci: {selectedName} · {queuedCount} dosya sıraya alınacak
              </p>
            ) : null}
            <button
              type="submit"
              disabled={saving || representatives.length === 0}
              className="btn-primary mt-6 disabled:opacity-60"
            >
              {saving ? "Sıraya alınıyor" : "Yükle"}
            </button>
            {report ? <UploadReport report={report} onOpenCalls={() => navigate("/calls")} /> : null}
          </div>
        </form>
      ) : null}
    </section>
  );
}

function formatBytes(size) {
  if (typeof size !== "number") {
    return "";
  }
  if (size < 1024 * 1024) {
    return `${Math.max(1, Math.round(size / 1024))} KB`;
  }
  return `${(size / (1024 * 1024)).toLocaleString("tr-TR", { maximumFractionDigits: 1 })} MB`;
}

function UploadReport({ report, onOpenCalls }) {
  return (
    <div className="mt-6 border-t border-line pt-4">
      <h2 className="text-sm font-semibold">Yükleme özeti</h2>
      {report.queued.length > 0 ? (
        <ul className="mt-2 space-y-1 text-sm">
          {report.queued.map((item) => (
            <li key={`ok-${item.callId || item.filename}`}>
              {item.filename}: sıraya alındı
              {item.callId ? (
                <>
                  {" "}
                  <Link className="font-medium text-ink underline" to={`/calls/${item.callId}`}>
                    {item.callId}
                  </Link>
                </>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {report.rejected.length > 0 ? (
        <ul className="mt-2 space-y-1 text-sm text-danger">
          {report.rejected.map((item) => (
            <li key={`no-${item.filename}-${item.detail}`}>
              {item.filename}: {item.detail}
            </li>
          ))}
        </ul>
      ) : null}
      {report.queued.length > 0 ? (
        <button type="button" onClick={onOpenCalls} className="btn-ghost mt-4">
          Çağrı listesine git
        </button>
      ) : null}
    </div>
  );
}
