import * as React from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Session = { user: string | null; roles: string[]; categories: string[]; demo: boolean };
type Invoice = { id: number; supplier: string; number: string; decision: string };
type Detail = {
  id: number; format: string; filename: string; simulated: boolean; checksum: string;
  data: { number: string; date: string; supplier: string; service_date: string; amount: string; currency: string; items: string[] };
  findings: { field: string; message: string; basis: string }[];
  analyses: { id: number; category: string; reason: string; evidence: string; model: string }[];
  reviews: { category: string; decision: string; note: string; reviewer__username: string; created_at: string }[];
};

async function api<T>(url: string, value?: object): Promise<T> {
  const csrf = document.cookie.split("; ").find(item => item.startsWith("csrftoken="))?.slice(10) ?? "";
  const form = value instanceof FormData;
  const response = await fetch(url, value ? {
    method: "POST",
    headers: form ? { "X-CSRFToken": csrf } : { "X-CSRFToken": csrf, "Content-Type": "application/json" },
    body: form ? value : JSON.stringify(value),
  } : undefined);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? "Anfrage fehlgeschlagen.");
  return data as T;
}

function App() {
  const [session, setSession] = React.useState<Session | null>(null);
  const [invoices, setInvoices] = React.useState<Invoice[]>([]);
  const [detail, setDetail] = React.useState<Detail | null>(null);
  const [error, setError] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  async function run(task: () => Promise<void>) {
    setError("");
    setBusy(true);
    try { await task(); } catch (issue) { setError(issue instanceof Error ? issue.message : "Anfrage fehlgeschlagen."); }
    finally { setBusy(false); }
  }
  async function load(id?: number) {
    const result = await api<{ invoices: Invoice[] }>("/api/invoices");
    setInvoices(result.invoices);
    const selected = id ?? result.invoices[0]?.id;
    setDetail(selected ? await api<Detail>("/api/invoices/" + selected) : null);
  }
  React.useEffect(() => {
    void run(async () => {
      const current = await api<Session>("/api/session");
      setSession(current);
      if (current.user) await load();
    });
  }, []);

  const analysis = detail?.analyses.at(-1);
  const canUpload = session?.roles.includes("Erfassung");
  const canReview = session?.roles.includes("Prüfung");
  return <>
    <header><span className="brand">YourTaxHelper</span>
      {session?.user && <div className="identity">{session.user} · {session.roles.join(" / ")}
        <button disabled={busy} onClick={() => run(async () => {
          await api("/api/logout", {}); setSession(await api<Session>("/api/session")); setDetail(null); setInvoices([]);
        })}>Abmelden</button></div>}
    </header>
    <main>
      {error && <p role="alert" className="warning">{error}</p>}
      {!session && !error && <p>Wird geladen …</p>}
      {session && !session.user && <form className="login panel" onSubmit={event => {
        event.preventDefault();
        const values = Object.fromEntries(new FormData(event.currentTarget));
        void run(async () => { setSession(await api<Session>("/api/login", values)); await load(); });
      }}>
        <h1>Rechnungsprüfung</h1>
        <p>Mit Ihrem Einladungszugang anmelden.</p>
        <label>Benutzername<input name="username" required autoComplete="username" /></label>
        <label>Passwort<input name="password" type="password" required autoComplete="current-password" /></label>
        <button className="primary" disabled={busy}>Anmelden</button>
      </form>}
      {session?.user && <>
        <div className="title"><h1>Eingangsrechnungen</h1>{canReview && <a href="/api/export">CSV exportieren</a>}</div>
        {canUpload && !session.demo && <form className="upload panel" onSubmit={event => {
          event.preventDefault(); const file = new FormData(event.currentTarget);
          void run(async () => { const result = await api<{id: number}>("/api/upload", file); await load(result.id); });
        }}><label>Elektronische Rechnung <input type="file" name="file" accept=".xml,.pdf" required /></label>
          <button className="primary" disabled={busy}>Hochladen</button></form>}
        <div className="workspace">
          <aside className="panel"><h2>Rechnungen</h2>
            {invoices.map(item => <button key={item.id} className={detail?.id === item.id ? "selected" : ""}
              disabled={busy} onClick={() => run(async () => setDetail(await api<Detail>("/api/invoices/" + item.id)))}>
              <strong>{item.number || "Ohne Rechnungsnummer"}</strong><span>{item.supplier || "Lieferant unbekannt"}</span><small>{item.decision}</small>
            </button>)}
            {!invoices.length && <p>Keine Rechnungen vorhanden.</p>}
          </aside>
          {detail && <div className="details">
            <section className="panel">
              <div className="title"><h2>Rechnungsdaten</h2><a href={`/api/invoices/${detail.id}/original`}>Original herunterladen</a></div>
              <p className="muted">{detail.format}{detail.simulated && " · Fiktive Rechnung"}</p>
              <dl><dt>Lieferant</dt><dd>{detail.data.supplier || "—"}</dd>
                <dt>Rechnungsdatum</dt><dd>{detail.data.date || "—"}</dd>
                <dt>Leistungsdatum</dt><dd>{detail.data.service_date || "—"}</dd>
                <dt>Bruttobetrag</dt><dd>{detail.data.amount || "—"} {detail.data.currency}</dd></dl>
              <h3>Positionen</h3><ul>{detail.data.items.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </section>
            <section className="panel">
              <h2>Kategorie &amp; Prüfung</h2>
              {analysis ? <div className="result"><p className="muted">{analysis.model}</p>
                <strong>{analysis.category}</strong><p>{analysis.reason}</p><blockquote>{analysis.evidence}</blockquote>
              </div> : <p>Keine Klassifizierung vorhanden.</p>}
              {canUpload && <button disabled={busy} onClick={() => run(async () => {
                await api(`/api/invoices/${detail.id}/analyze`, {}); await load(detail.id);
              })}>KI-Analyse starten</button>}
              <h3>Formale Prüfindikatoren</h3>
              {detail.findings.length ? detail.findings.map(item => <div key={item.field} className="warning">
                <strong>{item.message}</strong><div>{item.basis}</div>
              </div>) : <p>Keine Auffälligkeit bei den implementierten Feldprüfungen.</p>}
              {canReview && !session.demo && <form key={`${detail.id}:${analysis?.id ?? 0}`} onSubmit={event => {
                event.preventDefault(); const data = Object.fromEntries(new FormData(event.currentTarget));
                void run(async () => { await api(`/api/invoices/${detail.id}/review`, data); await load(detail.id); });
              }}>
                <label>Kategorie<select name="category" defaultValue={analysis?.category}>{session.categories.map(name => <option key={name}>{name}</option>)}</select></label>
                <label>Entscheidung<select name="decision"><option>zurückgestellt</option><option>freigegeben</option></select></label>
                <label>Begründung<textarea name="note" maxLength={2000} /></label>
                <button className="primary" disabled={busy}>Entscheidung speichern</button>
              </form>}
              {detail.reviews.length > 0 && <><h3>Prüfverlauf</h3><ul>{detail.reviews.map((review, i) =>
                <li key={i}>{review.decision} · {review.category} · {review.reviewer__username}{review.note && ` · ${review.note}`}</li>)}</ul></>}
            </section>
          </div>}
        </div>
      </>}
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
