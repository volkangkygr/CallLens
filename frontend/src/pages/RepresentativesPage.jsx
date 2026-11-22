import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";
import { publishCatalog } from "../catalog";
import EmptyState from "../components/EmptyState";
import ScoreMeter from "../components/ScoreMeter";
import Skeleton from "../components/Skeleton";
import { arrangeRepresentatives, sameIdentity } from "../present";

const emptyDraft = {
  mode: "create",
  representativeId: "",
  fullName: "",
  employeeCode: "",
};

export default function RepresentativesPage() {
  const { user } = useOutletContext();
  const [representatives, setRepresentatives] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [draft, setDraft] = useState(null);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const [pendingOff, setPendingOff] = useState(null);
  const visible = useMemo(() => arrangeRepresentatives(representatives, query), [representatives, query]);

  const loadRepresentatives = useCallback(async () => {
    const token = await user.getIdToken();
    const items = await apiRequest("/api/representatives?active_only=false", { token });
    setPageError("");
    setRepresentatives(items);
  }, [user]);

  useEffect(() => {
    publishCatalog({ representatives });
  }, [representatives]);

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

  function requestToggle(item) {
    if (item.isActive) {
      setPendingOff(item);
      return;
    }
    toggleActive(item);
  }

  return (
    <section>
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1>Temsilciler</h1>
          <p className="mt-1 text-sm text-muted">Şirketteki temsilciler. Ad, kimliğin yerine geçmez.</p>
        </div>
        <button type="button" onClick={openCreate} className="btn-primary">
          Temsilci ekle
        </button>
      </div>

      {pageError ? (
        <p className="mt-4 text-sm text-danger" role="alert">
          {pageError}
        </p>
      ) : null}
      {loading ? <Skeleton /> : null}
      {!loading && representatives.length === 0 ? <EmptyState title="Henüz temsilci yok." /> : null}

      {!loading && representatives.length > 0 ? (
        <>
          <label className="sr-only" htmlFor="rep-query">
            Ad veya sicil
          </label>
          <input
            id="rep-query"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Ad veya sicil"
            className="field mt-4 max-w-sm text-sm"
          />
          {visible.length === 0 ? <EmptyState title="Bu aramaya uyan temsilci yok." /> : null}
        </>
      ) : null}

      {!loading && visible.length > 0 ? (
        <div className="panel mt-6 overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="border-b border-line text-xs text-muted">
              <tr>
                <th className="px-4 py-2 font-medium">Ad</th>
                <th className="px-4 py-2 font-medium">Sicil</th>
                <th className="px-4 py-2 font-medium">Durum</th>
                <th className="px-4 py-2 font-medium">Çağrı</th>
                <th className="px-4 py-2 font-medium">Ortalama</th>
                <th className="px-4 py-2 font-medium">İşlem</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((item) => {
                const name = item.fullName || item.name;
                return (
                  <tr key={item.representativeId} className={`data-row border-b border-line last:border-0 ${item.isActive ? "" : "opacity-60"}`}>
                    <td className="px-4 py-2">
                      <Link to={`/performance?representativeId=${encodeURIComponent(item.representativeId)}`} className="font-medium text-ink">
                        {name}
                      </Link>
                      {sameIdentity(name, item.representativeId) ? null : (
                        <span className="mt-0.5 block text-xs text-muted">{item.representativeId}</span>
                      )}
                    </td>
                    <td className="px-4 py-2 text-muted">{item.employeeCode || "—"}</td>
                    <td className="px-4 py-2">
                      <span className="inline-flex items-center gap-2 text-sm">
                        <span className={`size-1.5 rounded-full ${item.isActive ? "bg-positive" : "bg-muted"}`} aria-hidden="true" />
                        {item.isActive ? "Aktif" : "Pasif"}
                      </span>
                    </td>
                    <td className="px-4 py-2 tabular-nums">{item.callCount}</td>
                    <td className="px-4 py-2">
                      <ScoreMeter score={item.averageScore} compact />
                    </td>
                    <td className="px-4 py-2">
                      <div className="flex gap-2">
                        <button type="button" className="rounded-xl border border-line px-2.5 py-1 text-xs" onClick={() => openEdit(item)}>
                          Düzenle
                        </button>
                        <button type="button" className="rounded-xl border border-line px-2.5 py-1 text-xs" onClick={() => requestToggle(item)}>
                          {item.isActive ? "Pasifleştir" : "Aktifleştir"}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}

      {pendingOff ? (
        <div className="fixed inset-0 z-30 grid place-items-center bg-canvas/60 px-4" role="dialog" aria-modal="true">
          <div className="panel max-w-md p-5">
            <p className="text-sm text-ink">Pasifleştirilen temsilciye yeni çağrı yüklenemez, onaylıyor musunuz?</p>
            <div className="mt-4 flex gap-2">
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  const item = pendingOff;
                  setPendingOff(null);
                  toggleActive(item);
                }}
              >
                Onayla
              </button>
              <button type="button" className="rounded-xl border border-line px-4 py-2 text-sm" onClick={() => setPendingOff(null)}>
                Vazgeç
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {draft ? (
        <div className="fixed inset-0 z-30 flex justify-end bg-canvas/60" onMouseDown={() => setDraft(null)}>
          <form
            onSubmit={saveDraft}
            onMouseDown={(event) => event.stopPropagation()}
            className="glass h-full w-full max-w-md rounded-none border-l p-6"
          >
            <h2 className="text-base font-semibold">{draft.mode === "create" ? "Yeni temsilci" : "Temsilciyi düzenle"}</h2>
            <p className="mt-2 text-sm text-muted">
              Aynı şirkette aynı ad ikinci kez kaydedilmez. Pasif temsilci yeni yüklemelerde görünmez; eski çağrılardaki adı durur.
            </p>
            <label className="mt-4 block text-sm font-medium" htmlFor="rep-name">
              Ad
            </label>
            <input
              id="rep-name"
              value={draft.fullName}
              onChange={(event) => setDraft({ ...draft, fullName: event.target.value })}
              className="mt-1 w-full rounded-xl border border-line bg-canvas px-3 py-2"
            />
            <label className="mt-4 block text-sm font-medium" htmlFor="rep-code">
              Sicil numarası
            </label>
            <input
              id="rep-code"
              value={draft.employeeCode}
              onChange={(event) => setDraft({ ...draft, employeeCode: event.target.value })}
              className="mt-1 w-full rounded-xl border border-line bg-canvas px-3 py-2"
            />
            {formError ? (
              <p className="mt-4 text-sm text-danger" role="alert">
                {formError}
              </p>
            ) : null}
            <div className="mt-4 flex gap-2">
              <button type="submit" disabled={saving} className="btn-primary disabled:opacity-60">
                {saving ? "Kaydediliyor" : "Kaydet"}
              </button>
              <button type="button" onClick={() => setDraft(null)} className="rounded-xl border border-line px-4 py-2 text-sm">
                İptal
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </section>
  );
}
