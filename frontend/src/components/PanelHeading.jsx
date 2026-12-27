import InfoTip from "./InfoTip";

export default function PanelHeading({
  title,
  tip,
  tipLabel,
  titleClassName = "text-sm font-semibold text-ink",
  actions = null,
  badge = null,
  as: Tag = "h2",
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <Tag className={titleClassName}>{title}</Tag>
        {badge}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {actions}
        {tip ? <InfoTip label={tipLabel || title}>{tip}</InfoTip> : null}
      </div>
    </div>
  );
}