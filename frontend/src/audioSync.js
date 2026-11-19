function segmentOrder(segment) {
  const order = Number(segment.order);
  return Number.isFinite(order) ? order : Number.POSITIVE_INFINITY;
}

export function activeSegment(segments, timeSeconds) {
  if (!Array.isArray(segments) || segments.length === 0) {
    return null;
  }
  const time = Number(timeSeconds);
  if (!Number.isFinite(time) || time < 0) {
    return null;
  }
  let chosen = null;
  for (const segment of segments) {
    if (!segment) {
      continue;
    }
    const start = Number(segment.startTime);
    const end = Number(segment.endTime);
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) {
      continue;
    }
    if (time < start || time >= end) {
      continue;
    }
    if (!chosen || segmentOrder(segment) < segmentOrder(chosen)) {
      chosen = segment;
    }
  }
  return chosen;
}
