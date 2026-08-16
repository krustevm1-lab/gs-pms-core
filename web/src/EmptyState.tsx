import mascot from "./assets/mascot.png";

export function EmptyState({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <div className="empty-state">
      <img src={mascot} alt="" className="empty-state-mascot" aria-hidden="true" />
      <p className="empty-state-title">{title}</p>
      {subtitle && <p className="empty-state-subtitle">{subtitle}</p>}
    </div>
  );
}
