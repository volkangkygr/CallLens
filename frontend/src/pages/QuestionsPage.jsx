import { useCallback, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";

export default function QuestionsPage() {
  const { user } = useOutletContext();
  const [questions, setQuestions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");
  const [draft, setDraft] = useState(null);
  const [draftText, setDraftText] = useState("");
  const [draftKnockout, setDraftKnockout] = useState(false);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  const loadQuestions = useCallback(async () => {
    const token = await user.getIdToken();
    const items = await apiRequest("/api/questions", { token });
    setPageError("");
    setQuestions(items);
  }, [user]);

  useEffect(() => {
    let active = true;
    loadQuestions()
      .catch((error) => {
        if (active) {
          setPageError(error.message || "Sorular yüklenemedi.");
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
  }, [loadQuestions]);

  function openCreate() {
    setFormError("");
    setDraft({ mode: "create" });
    setDraftText("");
    setDraftKnockout(false);
  }

  function openEdit(question) {
    setFormError("");
    setDraft({ mode: "edit", questionId: question.questionId });
    setDraftText(question.text);
    setDraftKnockout(question.knockout === true);
  }

  function cancelDraft() {
    setFormError("");
    setDraft(null);
    setDraftText("");
    setDraftKnockout(false);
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
      const body = { text: draftText, knockout: draftKnockout };
      if (draft.mode === "create") {
        await apiRequest("/api/questions", { token, method: "POST", body });
      } else {
        await apiRequest(`/api/questions/${draft.questionId}`, {
          token,
          method: "PUT",
          body,
        });
      }
      await loadQuestions();
      cancelDraft();
    } catch (error) {
      setFormError(error.message || "Soru kaydedilemedi.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section>
      <h1 className="text-2xl font-semibold">Sorular</h1>
      <p className="mt-3 max-w-2xl rounded-md border border-slate-200 bg-white px-4 py-3 text-sm text-slate-700">
        Evet yanıtı başarılı davranışı temsil eder. Tüm sorular eşit ağırlıktadır. Zorunlu
        kriterde Hayır, çağrıyı kritik ihlal olarak işaretler; puan formülü değişmez.
      </p>

      <div className="mt-4">
        {draft?.mode === "create" ? (
          <QuestionForm
            text={draftText}
            knockout={draftKnockout}
            onKnockoutChange={setDraftKnockout}
            onTextChange={setDraftText}
            onSubmit={saveDraft}
            onCancel={cancelDraft}
            saving={saving}
            error={formError}
          />
        ) : null}
        {draft ? null : (
          <button
            type="button"
            onClick={openCreate}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white"
          >
            Yeni soru
          </button>
        )}
      </div>

      {pageError ? (
        <p className="mt-4 text-sm text-red-700" role="alert">
          {pageError}
        </p>
      ) : null}

      {loading ? <p className="mt-6 text-slate-600">Yükleniyor</p> : null}

      {!loading && questions.length === 0 ? (
        <p className="mt-6 text-slate-600">Henüz soru yok.</p>
      ) : null}

      <ul className="mt-4 space-y-3">
        {questions.map((question) => {
          const editing = draft?.mode === "edit" && draft.questionId === question.questionId;
          return (
            <li key={question.questionId} className="rounded-lg bg-white p-4 shadow-sm">
              <p className="text-sm font-medium text-slate-500">
                {question.questionId} / v{question.currentVersion}
              </p>
              {editing ? (
                <QuestionForm
                  text={draftText}
                  knockout={draftKnockout}
                  onKnockoutChange={setDraftKnockout}
                  onTextChange={setDraftText}
                  onSubmit={saveDraft}
                  onCancel={cancelDraft}
                  saving={saving}
                  error={formError}
                />
              ) : (
                <div className="mt-2 flex items-start justify-between gap-4">
                  <div>
                    <p className="text-slate-900">{question.text}</p>
                    {question.knockout ? (
                      <span className="mt-2 inline-flex rounded-full bg-red-100 px-2.5 py-1 text-xs font-medium text-red-900">
                        Zorunlu kriter
                      </span>
                    ) : null}
                  </div>
                  <button
                    type="button"
                    onClick={() => openEdit(question)}
                    className="shrink-0 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  >
                    Düzenle
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function QuestionForm({
  text,
  knockout,
  onKnockoutChange,
  onTextChange,
  onSubmit,
  onCancel,
  saving,
  error,
}) {
  return (
    <form onSubmit={onSubmit} className="mt-3">
      <label className="block text-sm font-medium text-slate-800" htmlFor="question-text">
        Soru metni
      </label>
      <textarea
        id="question-text"
        value={text}
        onChange={(event) => onTextChange(event.target.value)}
        rows={3}
        className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
      />
      <label className="mt-3 flex items-start gap-2 text-sm text-slate-800" htmlFor="question-knockout">
        <input
          id="question-knockout"
          type="checkbox"
          checked={knockout}
          onChange={(event) => onKnockoutChange(event.target.checked)}
          className="mt-1"
        />
        <span>Zorunlu kriter / ihlalde kritik çağrı</span>
      </label>
      {error ? (
        <p className="mt-2 text-sm text-red-700" role="alert">
          {error}
        </p>
      ) : null}
      <div className="mt-3 flex gap-2">
        <button
          type="submit"
          disabled={saving}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          Kaydet
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={saving}
          className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 disabled:opacity-60"
        >
          İptal
        </button>
      </div>
    </form>
  );
}
