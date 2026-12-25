import { useMemo } from "react";
import { ArrowUpRight } from "lucide-react";
import CsatMeter from "./CsatMeter";
import InfoTip from "./InfoTip";
import ScoreMeter from "./ScoreMeter";
import {
  REPORT_EMPTY,
  formatCallDate,
  formatPercent,
  formatScore,
  sameIdentity,
  shareOfCount,
  scoreThreshold,
} from "../present";

function sortForChart(rows) {
  const list = Array.isArray(rows) ? rows : [];
  const scored = list
    .filter((row) => typeof row.average === "number" && !Number.isNaN(row.average))
    .sort((left, right) => right.average - left.average || String(left.name).localeCompare(String(right.name), "tr"));
  const empty = list.filter((row) => typeof row.average !== "number" || Number.isNaN(row.average));
  return [...scored, ...empty];
}

export default function RepresentativePerformanceChart({ rows, activeId, onSelect, onOpenCalls }) {
  const chartRows = useMemo(() => sortForChart(rows), [rows]);

  if (chartRows.length === 0) {
    return null;
  }

  return (
    <div className="rep-perf-board">
      <RepPerfBoardHead />
      <ul className="rep-perf-chart">
        {chartRows.map((row, index) => {
          const empty = typeof row.average !== "number" || Number.isNaN(row.average);
          const active = row.representativeId === activeId;
          const sub =
            empty || sameIdentity(row.name, row.representativeId) ? null : row.representativeId;
          const mismatchShare = shareOfCount(row.csatMismatchCount ?? 0, row.eligibleCallCount);
          const mismatchLabel = empty
            ? "—"
            : `${row.csatMismatchCount ?? 0}${
                mismatchShare !== null ? ` (${formatPercent(mismatchShare)})` : ""
              }`;

          return (
            <li key={row.representativeId}>
              <div
                className={`rep-perf-chart__row ${active ? "is-active" : ""} ${empty ? "is-empty" : ""}`}
              >
                <button
                  type="button"
                  className="rep-perf-chart__main"
                  onClick={() => onSelect(row.representativeId)}
                  aria-pressed={active}
                >
                  <span className="rep-perf-chart__name">
                    <span className="rep-perf-chart__title">{row.name}</span>
                    {sub ? <span className="rep-perf-chart__id">{sub}</span> : null}
                  </span>

                  {empty ? (
                    <span className="rep-perf-chart__empty">{REPORT_EMPTY}</span>
                  ) : (
                    <span className="rep-perf-chart__track">
                      <ScoreMeter score={row.average} barOnly colored target={85} delay={Math.min(index * 35, 420)} />
                    </span>
                  )}

                  <span className="rep-perf-chart__aside">
                    {empty ? (
                      <span className="text-sm text-muted">—</span>
                    ) : (
                      <ScoreMeter score={row.average} numericOnly colored target={85} />
                    )}
                    <span className="rep-perf-chart__count tabular-nums">{row.eligibleCallCount} çağrı</span>
                  </span>
                </button>

                <span className="rep-perf-chart__csat">
                  {empty ? (
                    <span className="text-xs text-muted">—</span>
                  ) : (
                    <CsatMeter average={row.csatAverage} voteCount={row.csatVoteCount} empty="—" inline />
                  )}
                </span>

                <span className="rep-perf-chart__mismatch tabular-nums text-xs text-muted">{mismatchLabel}</span>

                <button
                  type="button"
                  className="rep-perf-chart__calls icon-btn size-9 shrink-0"
                  aria-label={`${row.name} çağrıları`}
                  title="Çağrı listesi"
                  onClick={() => onOpenCalls?.(row.representativeId)}
                >
                  <ArrowUpRight size={16} aria-hidden="true" />
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function RepPerfBoardHead() {
  return (
    <div className="rep-perf-board__head text-xs text-muted">
      <span>Temsilci · ortalama (85 hedef)</span>
      <span>CSAT</span>
      <span className="rep-perf-board__head-mismatch">
        <span>Uyumsuzluk</span>
        <InfoTip label="Uyumsuzluk">
          Rubrik puanı ile müşteri CSAT oyunun belirgin şekilde çeliştiği kesin çağrı sayısı ve oranı.
        </InfoTip>
      </span>
      <span />
    </div>
  );
}

export function RepresentativeCallScores({ calls, representativeName }) {
  const points = useMemo(() => {
    return (Array.isArray(calls) ? calls : [])
      .filter((call) => typeof call?.currentScore === "number" && !Number.isNaN(call.currentScore))
      .sort((left, right) => {
        const leftDate = left.callDate ?? "";
        const rightDate = right.callDate ?? "";
        if (leftDate !== rightDate) {
          return leftDate.localeCompare(rightDate);
        }
        return String(left.callId).localeCompare(String(right.callId));
      });
  }, [calls]);

  if (points.length === 0) {
    return null;
  }

  return (
    <div className="rep-call-scores">
      <p className="rep-call-scores__title">
        {representativeName ? `${representativeName} · ` : ""}
        tek tek çağrı puanları
        <span className="text-muted"> ({points.length})</span>
      </p>
      <div className="rep-call-scores__strip" role="img" aria-label="Seçili temsilcinin çağrı puanları">
        {points.map((call) => {
          const label = `${call.callId}, ${formatCallDate(call.callDate)}: ${formatScore(call.currentScore)}`;
          const tone = scoreThreshold(call.currentScore) ?? "neutral";
          return (
            <span key={call.callId} className="rep-call-scores__cell" title={label}>
              <span
                className={`rep-call-scores__fill is-${tone}`}
                style={{ height: `${Math.max(6, Math.min(100, call.currentScore))}%` }}
              />
            </span>
          );
        })}
      </div>
    </div>
  );
}