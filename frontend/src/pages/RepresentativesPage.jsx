import { useCallback, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";
import { scoreLabel } from "./CallsPage";

const emptyDraft = {
  mode: "create",
  representativeId: "",
  fullName: "",
  employeeCode: "",
  isActive: true,
};

export default function RepresentativesPage() {
  const { user } = useOutletContext();
  const [representatives, setRepresentatives] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [draft, setDraft] = useState(null);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  const loadRepresentatives = useCallback(async () => {
    const token = await user.getIdToken();
    const items = await apiRequest("/api/representatives?active_only=false", { token });
    setPageError("");
    setRepresentatives(items);
  }, [user]);

  useEffect(() => {
    let active = true;
    loadRepresentatives()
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
  }, [loadRepresentatives]);

  function openCreate() {
    setFormError("");
    setDraft(emptyDraft);
  }

  function openEdit(item) {
    setFormError("");
    setDraft({
      mode: "edit",
      representativeId: item.representativeId,
      fullName: item.fullName || item.name,
      employeeCode: item.employeeCode || "",
      isActive: item.isActive !== false,
    });
  }

  async function saveDraft(event) {
    event.preventDefault();
    if (!draft) {
      return;
    }
    setFormError("");
    setSaving(true);
    try {
      const token = await user.getIdToken();
      if (draft.mode === "create") {
        await apiRequest("/api/representatives", {
          token,
          method: "POST",
          body: {
            fullName: draft.fullName,
            employeeCode: draft.employeeCode,
          },
        });
      } else {
        await apiRequest(`/api/representatives/${draft.representativeId}`, {
          token,
          method: "PATCH",
          body: {
            fullName: draft.fullName,
            employeeCode: draft.employeeCode,
            isActive: draft.isActive,
          },
        });
      }
      await loadRepresentatives();
      setDraft(null);
    } catch (error) {
      setFormError(error.message || "Temsilci kaydedilemedi.");
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(item) {
    setPageError("");
    try {
      const token = await user.getIdToken();
      await apiRequest(`/api/representatives/${item.representativeId}`, {
        token,
        method: "PATCH",
        body: { isActive: !item.isActive },
      });
      await loadRepresentatives();
    } catch (error) {
      setPageError(error.message || "Temsilci güncellenemedi.");
    }
  }

  return (
    <section>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Temsilciler</h1>
        <button
          type="button"
          onClick={openCreate}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white"
        >
          Temsilci ekle
        </button>
      </div>
      <p className="mt-3 text-sm text-slate-600">
        Aynı şirkette aynı ad ikinci kez kaydedilmez. Pasif temsilci yeni yüklemelerde görünmez;
        eski çağrılardaki adı durur.
      </p>

      {pageError ? (
        <p className="mt-4 text-sm text-red-700" role="alert">
          {pageError}
        </p>
      ) : null}

      {draft ? (
        <form onSubmit={saveDraft} className="mt-6 max-w-xl rounded-lg bg-white p-5 shadow-sm">
          <h2 className="font-medium">{draft.mode === "create" ? "Yeni temsilci" : "Temsilciyi düzenle"}</h2>
          <label className="mt-4 block text-sm font-medium text-slate-800" htmlFor="rep-name">
            Ad
          </label>
          <input
            id="rep-name"
            value={draft.fullName}
            onChange={(event) => setDraft({ ...draft, fullName: event.target.value })}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
          />
          <label className="mt-4 block text-sm font-medium text-slate-800" htmlFor="rep-code">
            Sicil numarası
          </label>
          <input
            id="rep-code"
            value={draft.employeeCode}
            onChange={(event) => setDraft({ ...draft, employeeCode: event.target.value })}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
          />
          {draft.mode === "edit" ? (
            <label className="mt-4 flex items-center gap-2 text-sm text-slate-800">
              <input
                type="checkbox"
                checked={draft.isActive}
                onChange={(event) => setDraft({ ...draft, isActive: event.target.checked })}
              />
              Aktif
            </label>
          ) : null}
          {formError ? (
            <p className="mt-4 text-sm text-red-700" role="alert">
              {formError}
            </p>
          ) : null}
          <div className="mt-4 flex gap-2">
            <button
              type="submit"
              disabled={saving}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {saving ? "Kaydediliyor" : "Kaydet"}
            </button>
            <button
              type="button"
              onClick={() => setDraft(null)}
              className="rounded-md border border-slate-300 px-4 py-2 text-sm"
            >
              İptal
            </button>
          </div>
        </form>
      ) : null}

      {loading ? <p className="mt-6 text-slate-600">Yükleniyor</p> : null}

      {!loading && representatives.length === 0 ? (
        <p className="mt-6 text-slate-600">Henüz temsilci yok.</p>
      ) : null}

      {!loading && representatives.length > 0 ? (
        <div className="mt-6 overflow-x-auto rounded-lg bg-white shadow-sm">
          <table className="min-w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Ad</th>
                <th className="px-4 py-3 font-medium">Sicil</th>
                <th className="px-4 py-3 font-medium">Durum</th>
                <th className="px-4 py-3 font-medium">Çağrı</th>
                <th className="px-4 py-3 font-medium">Ortalama</th>
                <th className="px-4 py-3 font-medium">İşlem</th>
              </tr>
            </thead>
            <tbody>
              {representatives.map((item) => (
                <tr key={item.representativeId} className="border-b border-slate-100 last:border-0">
                  <td className="px-4 py-3 text-slate-900">
                    {item.fullName || item.name}
                    <span className="mt-0.5 block text-xs text-slate-500">{item.representativeId}</span>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{item.employeeCode || "—"}</td>
                  <td className="px-4 py-3 text-slate-700">{item.isActive ? "Aktif" : "Pasif"}</td>
                  <td className="px-4 py-3 text-slate-700">{item.callCount}</td>
                  <td className="px-4 py-3 text-slate-700">{scoreLabel(item.averageScore)}</td>
                  <td className="px-4 py-3">
                    <div className="flex gap-2">
                      <button
                        type="button"
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium"
                        onClick={() => openEdit(item)}
                      >
                        Düzenle
                      </button>
                      <button
                        type="button"
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium"
                        onClick={() => toggleActive(item)}
                      >
                        {item.isActive ? "Pasifleştir" : "Aktifleştir"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
