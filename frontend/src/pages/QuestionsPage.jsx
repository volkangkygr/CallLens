import { useCallback, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { apiRequest } from "../api";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";
import Skeleton from "../components/Skeleton";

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

  const ordered = questions
    .map((question, index) => ({ question, index }))
    .sort((left, right) => {
      const knockout = Number(right.question.knockout === true) - Number(left.question.knockout === true);
      return knockout || left.index - right.index;
    })
    .map((entry) => entry.question);

  return (
    <section>
      <PageHeader
        eyebrow="Yönetim"
        title="Soru kriterleri"
        description="Evet başarılı davranıştır. Ağırlıklar eşittir. Zorunlu Hayır kritik ihlal işaretler; puan formülü değişmez."
        actions={
          draft ? null : (
            <button type="button" onClick={openCreate} className="btn-primary">
              Yeni soru
            </button>
          )
        }
      />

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

      {pageError ? (
        <p className="mt-4 text-sm text-danger" role="alert">
          {pageError}
        </p>
      ) : null}

      {loading ? <Skeleton lines={3} /> : null}

      {!loading && questions.length === 0 ? <EmptyState variant="questions" title="Henüz soru yok." /> : null}

      <ul className="mt-4 space-y-3">
        {ordered.map((question) => {
          const editing = draft?.mode === "edit" && draft.questionId === question.questionId;
          return (
            <li
              key={question.questionId}
              className={`panel p-4 ${question.knockout ? "border-l-2 border-l-danger" : ""}`}
            >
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
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-ink">{question.text}</p>
                    <p className="mt-2 text-xs text-muted">
                      {question.questionId} / v{question.currentVersion}
                      {question.knockout ? <span className="ml-2 text-danger">Zorunlu</span> : null}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => openEdit(question)}
                    className="shrink-0 rounded-xl border border-line px-3 py-1.5 text-sm"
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

function QuestionForm({ text, knockout, onKnockoutChange, onTextChange, onSubmit, onCancel, saving, error }) {
  return (
    <form onSubmit={onSubmit} className="panel mt-4 max-w-2xl p-4">
      <label className="block text-sm font-medium" htmlFor="question-text">
        Soru metni
      </label>
      <textarea
        id="question-text"
        value={text}
        onChange={(event) => onTextChange(event.target.value)}
        rows={3}
        className="mt-1 w-full rounded-xl border border-line bg-canvas px-3 py-2 text-ink"
      />
      <label className="mt-3 flex items-start gap-2 text-sm" htmlFor="question-knockout">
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
        <p className="mt-2 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
      <div className="mt-3 flex gap-2">
        <button type="submit" disabled={saving} className="btn-primary disabled:opacity-60">
          Kaydet
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={saving}
          className="rounded-xl border border-line px-4 py-2 text-sm disabled:opacity-60"
        >
          İptal
        </button>
      </div>
    </form>
  );
}
