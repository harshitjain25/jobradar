import type { ReactNode } from "react";

type Props = {
  title: string;
  subtitle?: ReactNode;
  loading?: boolean;
  error?: string | null;
  empty?: string | false; // message to show instead of the content when there is no data
  children: ReactNode;
};

/** A titled panel. Old content stays visible but dimmed while new data loads. */
export function Card({ title, subtitle, loading, error, empty, children }: Props) {
  return (
    <section className="card" aria-busy={loading}>
      <h2>{title}</h2>
      {subtitle && <p className="subtitle">{subtitle}</p>}
      {error ? (
        <p className="notice">Could not load this section: {error}. Is `make api` running?</p>
      ) : empty ? (
        <p className="notice">{empty}</p>
      ) : (
        <div className={loading ? "dim" : undefined}>{children}</div>
      )}
    </section>
  );
}
