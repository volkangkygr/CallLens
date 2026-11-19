import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { publicRequest } from "../api";

const STARS = [1, 2, 3, 4, 5];

export default function PublicCsatPage() {
  const { token } = useParams();
  const [callId, setCallId] = useState("");
  const [loading, setLoading] = useState(true);
  const [score, setScore] = useState(0);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    publicRequest("/api/public/csat", { token })
      .then((body) => {
        if (!active) {
          return;
        }
        setCallId(body.callId || "");
        setError("");
      })
      .catch((requestError) => {
        if (active) {
          setCallId("");
          setError(requestError.message || "Değerlendirme bağlantısı bulunamadı.");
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
  }, [token]);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (score < 1) {
      setError("1 ile 5 arasında bir puan seçin.");
      return;
    }
    setSubmitting(true);
    try {
      await publicRequest("/api/public/csat", {
        method: "POST",
        token,
        body: { score, comment: comment.trim() || null },
      });
      setNotice("Değerlendirmeniz alındı.");
      setScore(0);
      setComment("");
    } catch (requestError) {
      setError(requestError.message || "Değerlendirme gönderilemedi.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="min-h-screen bg-slate-100 px-4 py-8 text-slate-900">
      <form
        onSubmit={handleSubmit}
        className="mx-auto w-full max-w-md rounded-xl bg-white p-6 shadow-sm"
      >
        <p className="text-sm font-medium text-slate-500">CallLens</p>
        <h1 className="mt-2 text-2xl font-semibold">Çağrıyı değerlendirin</h1>
        {loading ? <p className="mt-4 text-slate-600">Yükleniyor</p> : null}
        {!loading && callId ? (
          <p className="mt-2 text-sm text-slate-600">Çağrı {callId}</p>
        ) : null}
        {!loading && error && !callId ? (
          <p className="mt-4 text-sm text-red-700" role="alert">
            {error}
          </p>
        ) : null}
        {!loading && callId ? (
          <>
            <p className="mt-6 text-sm font-medium">Puan</p>
            <div className="mt-2 grid grid-cols-5 gap-2">
              {STARS.map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={score === value}
                  className={`h-14 rounded-lg text-lg font-semibold ${
                    score === value
                      ? "bg-slate-900 text-white"
                      : "bg-slate-100 text-slate-800"
                  }`}
                  onClick={() => setScore(value)}
                >
                  {value}
                </button>
              ))}
            </div>
            <label className="mt-6 block text-sm font-medium" htmlFor="csat-comment">
              Yorum (isteğe bağlı)
            </label>
            <textarea
              id="csat-comment"
              value={comment}
              maxLength={200}
              rows={3}
              onChange={(event) => setComment(event.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-base"
            />
            {error ? (
              <p className="mt-4 text-sm text-red-700" role="alert">
                {error}
              </p>
            ) : null}
            {notice ? (
              <p className="mt-4 text-sm text-emerald-800" role="status">
                {notice}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={submitting}
              className="mt-6 h-12 w-full rounded-md bg-slate-900 text-base font-medium text-white disabled:opacity-60"
            >
              {submitting ? "Gönderiliyor" : "Gönder"}
            </button>
          </>
        ) : null}
      </form>
    </main>
  );
}
