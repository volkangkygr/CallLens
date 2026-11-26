import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Star } from "lucide-react";
import { formatCallDate } from "../present";
import { CallLensLogo } from "../components/CallLensLogo";

const STARS = [
  [1, "Çok kötü"],
  [2, "Kötü"],
  [3, "Orta"],
  [4, "İyi"],
  [5, "Çok iyi"],
];

export default function PublicCsatPage() {
  const { token } = useParams();
  const [ready, setReady] = useState(false);
  const [loading, setLoading] = useState(true);
  const [score, setScore] = useState(0);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [callDate, setCallDate] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    publicRequest("/api/public/csat", { token })
      .then((body) => {
        if (!active) {
          return;
        }
        setReady(true);
        setCallDate(/^\d{4}-\d{2}-\d{2}$/.test(body?.callDate) ? body.callDate : "");
        setError("");
      })
      .catch((requestError) => {
        if (active) {
          setReady(false);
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
      setDone(true);
    } catch (requestError) {
      setError(requestError.message || "Değerlendirme gönderilemedi.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-canvas px-4 py-8">
      <section className="w-full max-w-md rounded-2xl border border-line bg-[var(--glass-bg-strong)] p-6 shadow-[var(--glass-shadow)]">
        {done ? null : <CallLensLogo variant="full" theme="light" size={30} className="mb-1" />}
        {loading ? <p className="mt-4 text-muted">Yükleniyor</p> : null}
        {!loading && !ready ? (
          <p className="mt-4 text-sm text-danger" role="alert">
            {error}
          </p>
        ) : null}
        {!loading && ready && done ? <p className="text-lg font-medium">Teşekkür ederiz, değerlendirmeniz alındı.</p> : null}
        {!loading && ready && !done ? (
          <form onSubmit={handleSubmit}>
            <h1 className="mt-2">Görüşmenizi değerlendirin</h1>
            {callDate ? <p className="mt-1 text-sm text-muted">{formatCallDate(callDate)}</p> : null}
            <div className="mt-6 grid grid-cols-5 gap-2">
              {STARS.map(([value, label]) => {
                const selected = score >= value;
                return (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={score === value}
                    aria-label={label}
                    className={`flex min-h-14 flex-col items-center justify-center rounded-xl border ${
                      score === value ? "border-transparent bg-accent text-accent-ink" : "border-line"
                    }`}
                    onClick={() => setScore(value)}
                  >
                    <Star size={28} aria-hidden="true" fill={selected ? "currentColor" : "none"} />
                    <span className={`mt-1 text-[10px] ${score === value ? "text-accent-ink" : "text-muted"}`}>{label}</span>
                  </button>
                );
              })}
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
              className="field mt-1 text-base"
            />
            <p className="mt-1 text-xs text-muted">{comment.length}/200</p>
            {error ? (
              <p className="mt-4 text-sm text-danger" role="alert">
                {error}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={submitting}
              className="btn-primary mt-6 h-12 w-full text-base"
            >
              {submitting ? "Gönderiliyor" : "Gönder"}
            </button>
          </form>
        ) : null}
      </section>
    </main>
  );
}
