import { useEffect, useState } from "react";
import { Link, useNavigate, useOutletContext } from "react-router-dom";
import { apiRequest, apiUpload } from "../api";
import { classifyLocalFile } from "../bulkUpload";

export default function UploadCallPage() {
  const { user } = useOutletContext();
  const navigate = useNavigate();
  const [representatives, setRepresentatives] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [representativeId, setRepresentativeId] = useState("");
  const [callDate, setCallDate] = useState("");
  const [files, setFiles] = useState([]);
  const [report, setReport] = useState(null);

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

  return (
    <section className="max-w-2xl">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Çağrı Yükle</h1>
        <Link to="/calls" className="text-sm font-medium text-slate-700">
          Çağrılara dön
        </Link>
      </div>
      <p className="mt-3 rounded-md border border-slate-200 bg-white px-4 py-3 text-sm text-slate-700">
        Bir veya daha fazla dosya seçin. Her dosya ayrı çağrı olarak sıraya girer ve tek tek
        işlenir. Desteklenen biçim MP3 veya WAV’tır. Boyut en fazla 50 MB, süre en fazla 10
        dakikadır. Kayıt iki konuşmacılı olmalıdır.
      </p>

      {pageError ? (
        <p className="mt-4 text-sm text-red-700" role="alert">
          {pageError}
        </p>
      ) : null}

      {loading ? <p className="mt-6 text-slate-600">Yükleniyor</p> : null}

      {!loading && !pageError ? (
        <form onSubmit={handleSubmit} className="mt-6 rounded-lg bg-white p-5 shadow-sm">
          <label className="block text-sm font-medium text-slate-800" htmlFor="representative">
            Temsilci
          </label>
          {representatives.length === 0 ? (
            <p className="mt-2 text-sm text-slate-700">
              Aktif temsilci yok. Yüklemeden önce Temsilciler sayfasından bir temsilci ekleyin.
            </p>
          ) : (
            <select
              id="representative"
              required
              value={representativeId}
              onChange={(event) => setRepresentativeId(event.target.value)}
              className="mt-2 w-full rounded-md border border-slate-300 px-3 py-2"
            >
              {representatives.map((item) => (
                <option key={item.representativeId} value={item.representativeId}>
                  {item.fullName || item.name} ({item.representativeId})
                </option>
              ))}
            </select>
          )}

          <label className="mt-5 block text-sm font-medium text-slate-800" htmlFor="call-date">
            Çağrı tarihi
          </label>
          <input
            id="call-date"
            type="date"
            value={callDate}
            onChange={(event) => setCallDate(event.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
          />

          <label className="mt-5 block text-sm font-medium text-slate-800" htmlFor="call-file">
            Ses dosyası
          </label>
          <input
            id="call-file"
            type="file"
            multiple
            accept=".mp3,.wav,audio/mpeg,audio/wav"
            onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
            className="mt-1 block w-full text-sm text-slate-700"
          />
          {files.length > 0 ? (
            <ul className="mt-2 text-sm text-slate-700">
              {files.map((file) => (
                <li key={`${file.name}-${file.size}`}>{file.name}</li>
              ))}
            </ul>
          ) : null}

          {formError ? (
            <p className="mt-4 text-sm text-red-700" role="alert">
              {formError}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={saving || representatives.length === 0}
            className="mt-6 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          >
            {saving ? "Sıraya alınıyor" : "Yükle"}
          </button>
          {report ? <UploadReport report={report} onOpenCalls={() => navigate("/calls")} /> : null}
        </form>
      ) : null}
    </section>
  );
}

function UploadReport({ report, onOpenCalls }) {
  return (
    <div className="mt-6 border-t border-slate-200 pt-4">
      <h2 className="text-sm font-semibold text-slate-900">Yükleme özeti</h2>
      {report.queued.length > 0 ? (
        <ul className="mt-2 space-y-1 text-sm text-slate-800">
          {report.queued.map((item) => (
            <li key={`ok-${item.callId || item.filename}`}>
              {item.filename}: sıraya alındı{item.callId ? ` (${item.callId})` : ""}
            </li>
          ))}
        </ul>
      ) : null}
      {report.rejected.length > 0 ? (
        <ul className="mt-2 space-y-1 text-sm text-red-800">
          {report.rejected.map((item) => (
            <li key={`no-${item.filename}-${item.detail}`}>
              {item.filename}: {item.detail}
            </li>
          ))}
        </ul>
      ) : null}
      {report.queued.length > 0 ? (
        <button
          type="button"
          onClick={onOpenCalls}
          className="mt-4 rounded-md border border-slate-300 px-4 py-2 text-sm font-medium"
        >
          Çağrı listesine git
        </button>
      ) : null}
    </div>
  );
}
