import { useEffect, useState } from "react";
import { Link, useNavigate, useOutletContext } from "react-router-dom";
import { apiRequest, apiUpload } from "../api";

export default function UploadCallPage() {
  const { user } = useOutletContext();
  const navigate = useNavigate();
  const [representatives, setRepresentatives] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [mode, setMode] = useState("existing");
  const [representativeId, setRepresentativeId] = useState("");
  const [newId, setNewId] = useState("");
  const [newName, setNewName] = useState("");
  const [callDate, setCallDate] = useState("");
  const [file, setFile] = useState(null);

  useEffect(() => {
    let active = true;
    async function load() {
      const token = await user.getIdToken();
      const items = await apiRequest("/api/representatives", { token });
      if (!active) {
        return;
      }
      setRepresentatives(items);
      setPageError("");
      if (items.length === 0) {
        setMode("new");
      } else {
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
    if (!callDate) {
      setFormError("Çağrı tarihi gerekli.");
      return;
    }
    if (!file) {
      setFormError("Bir ses dosyası seçin.");
      return;
    }
    const selectedId = mode === "existing" ? representativeId : newId.trim();
    const selectedName = mode === "new" ? newName.trim() : "";
    if (!selectedId) {
      setFormError("Temsilci seçin veya yeni temsilci kimliği ve adı girin.");
      return;
    }
    if (mode === "new" && !selectedName) {
      setFormError("Yeni temsilci için ad gerekli.");
      return;
    }
    setSaving(true);
    try {
      const token = await user.getIdToken();
      const formData = new FormData();
      formData.append("callDate", callDate);
      formData.append("representativeId", selectedId);
      formData.append("representativeName", selectedName);
      formData.append("file", file);
      await apiUpload("/api/calls", { token, formData });
      navigate("/calls");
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
        Tek bir dosya yükleyin. Desteklenen biçim MP3 veya WAV’tır. Boyut en fazla 50 MB,
        süre en fazla 10 dakikadır. Kayıt iki konuşmacılı olmalıdır.
      </p>

      {pageError ? (
        <p className="mt-4 text-sm text-red-700" role="alert">
          {pageError}
        </p>
      ) : null}

      {loading ? <p className="mt-6 text-slate-600">Yükleniyor</p> : null}

      {!loading && !pageError ? (
        <form onSubmit={handleSubmit} className="mt-6 rounded-lg bg-white p-5 shadow-sm">
          <fieldset>
            <legend className="text-sm font-medium text-slate-800">Temsilci</legend>
            <label className="mt-3 flex items-center gap-2 text-sm text-slate-800">
              <input
                type="radio"
                name="representative-mode"
                checked={mode === "existing"}
                disabled={representatives.length === 0}
                onChange={() => setMode("existing")}
              />
              Mevcut temsilci
            </label>
            {mode === "existing" ? (
              <select
                value={representativeId}
                onChange={(event) => setRepresentativeId(event.target.value)}
                className="mt-2 w-full rounded-md border border-slate-300 px-3 py-2"
                disabled={representatives.length === 0}
              >
                {representatives.length === 0 ? (
                  <option value="">Kayıtlı temsilci yok</option>
                ) : null}
                {representatives.map((item) => (
                  <option key={item.representativeId} value={item.representativeId}>
                    {item.name} ({item.representativeId})
                  </option>
                ))}
              </select>
            ) : null}

            <label className="mt-3 flex items-center gap-2 text-sm text-slate-800">
              <input
                type="radio"
                name="representative-mode"
                checked={mode === "new"}
                onChange={() => setMode("new")}
              />
              Yeni temsilci
            </label>
            {mode === "new" ? (
              <div className="mt-2 grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-sm font-medium text-slate-800" htmlFor="new-rep-id">
                    Kimlik
                  </label>
                  <input
                    id="new-rep-id"
                    value={newId}
                    onChange={(event) => setNewId(event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-800" htmlFor="new-rep-name">
                    Ad
                  </label>
                  <input
                    id="new-rep-name"
                    value={newName}
                    onChange={(event) => setNewName(event.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
                  />
                </div>
              </div>
            ) : null}
          </fieldset>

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
            accept=".mp3,.wav,audio/mpeg,audio/wav"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="mt-1 block w-full text-sm text-slate-700"
          />

          {formError ? (
            <p className="mt-4 text-sm text-red-700" role="alert">
              {formError}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={saving}
            className="mt-6 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          >
            Yükle
          </button>
        </form>
      ) : null}
    </section>
  );
}
