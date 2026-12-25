import InfoTip from "./InfoTip";

export default function PanelHeading({
  title,
  tip,
  tipLabel,
  titleClassName = "text-sm font-semibold text-ink",
  actions = null,
  as: Tag = "h2",
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <Tag className={titleClassName}>{title}</Tag>
      <div className="flex shrink-0 items-center gap-2">
        {actions}
        {tip ? <InfoTip label={tipLabel || title}>{tip}</InfoTip> : null}
      </div>
    </div>
  );
}