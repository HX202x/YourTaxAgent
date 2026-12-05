import * as React from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import "./style.css";

type Session = { user: string | null; roles: string[]; categories: string[]; demo: boolean; batch_export: boolean; live_analysis: boolean };
type AnalysisAction = { mode: "live" | "example"; analysis_id: number };
type PolicyReference = { id?: string; title?: string; text?: string; version?: string };
type AnalysisResult = { category: string; reason: string; evidence: string; model: string; policy_reference?: PolicyReference };
type BatchResult = AnalysisResult & { number: string; item: string; expected: string };
type ExportJob = { id: number; status: "queued" | "running" | "ready" | "failed" };
type Queue = "Erfassung" | "Prüfung" | "Fertig";
type Invoice = { id: number; demo_pack?: boolean; supplier: string; number: string; decision: string; task: Queue; assigned_reviewer: string | null };
type Detail = {
  id: number; format: string; filename: string; simulated: boolean; checksum: string;
  task: Queue; uploaded_by: string; assigned_reviewer: string | null;
  data: { number: string; date: string; supplier: string; service_date: string; amount: string; currency: string; items: string[] };
  findings: { field: string; message: string; basis: string }[];
  validation: { status?: "pending" | "accepted" | "rejected" | "unavailable"; findings?: { code: string; message: string; location: string }[] };
  analyses: (AnalysisResult & { id: number })[];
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
  const [exportJob, setExportJob] = React.useState<ExportJob | null>(null);
  const [analysisPending, setAnalysisPending] = React.useState(false);
  const [analysisNotice, setAnalysisNotice] = React.useState<(AnalysisAction | { error: string }) | null>(null);
  const [uploadPending, setUploadPending] = React.useState(false);
  const [hasUploadFile, setHasUploadFile] = React.useState(false);
  const [batchPending, setBatchPending] = React.useState(false);
  const [batchResults, setBatchResults] = React.useState<BatchResult[]>([]);
  const [queue, setQueue] = React.useState<Queue | "Alle">("Alle");
  const [reviewers, setReviewers] = React.useState<{ id: number; username: string }[]>([]);
  const preview = React.useRef<HTMLDialogElement>(null);
  const analysisOutput = React.useRef<HTMLTextAreaElement>(null);

  async function run(task: () => Promise<void>) {
    setError("");
    setBusy(true);
    try { await task(); } catch (issue) { setError(issue instanceof Error ? issue.message : "Anfrage fehlgeschlagen."); }
    finally { setBusy(false); }
  }
  async function load(id?: number) {
    const result = await api<{ invoices: Invoice[] }>("/api/invoices");
    const listed = result.invoices.filter(invoice => !invoice.demo_pack);
    setInvoices(listed);
    const selected = id ?? listed[0]?.id;
    setDetail(selected ? await api<Detail>("/api/invoices/" + selected) : null);
  }
  async function analyzeInvoice(id: number) {
    setAnalysisNotice(null);
    setAnalysisPending(true);
    try {
      const result = await api<AnalysisAction>(`/api/invoices/${id}/analyze`, {});
      if (result.mode === "live") await load(id);
      setAnalysisNotice(result);
    } catch (issue) {
      setAnalysisNotice({ error: issue instanceof Error ? issue.message : "Analyse fehlgeschlagen." });
    } finally {
      setAnalysisPending(false);
    }
  }
  React.useEffect(() => {
    void run(async () => {
      const current = await api<Session>("/api/session");
      setSession(current);
      if (current.user) await load();
    });
  }, []);
  React.useEffect(() => {
    if (!exportJob || (exportJob.status !== "queued" && exportJob.status !== "running")) return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const job = await api<ExportJob>(`/api/exports/${exportJob.id}`);
        if (active) setExportJob(job);
      } catch {
        if (active) setError("Exportstatus konnte nicht geladen werden.");
      }
    }, 2000);
    return () => { active = false; window.clearTimeout(timer); };
  }, [exportJob]);
  React.useEffect(() => {
    if (detail?.validation.status !== "pending") return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const invoice = await api<Detail>(`/api/invoices/${detail.id}`);
        if (active) setDetail(invoice);
      } catch {
        if (active) setError("Validierungsstatus konnte nicht geladen werden.");
      }
    }, 3500);
    return () => { active = false; window.clearTimeout(timer); };
  }, [detail]);

  React.useEffect(() => {
    if (analysisNotice && "analysis_id" in analysisNotice) analysisOutput.current?.focus();
  }, [analysisNotice]);

  const analysis = detail?.analyses.find(item => analysisNotice && "analysis_id" in analysisNotice && analysisNotice.analysis_id === item.id)
    ?? detail?.analyses.at(-1);
  const canUpload = session?.roles.includes("Erfassung");
  const canAnalyze = session?.live_analysis || session?.demo;
  const canReview = session?.roles.includes("Prüfung");
  const canAssign = session?.roles.includes("Administration");
  const visibleInvoices = queue === "Alle" ? invoices : invoices.filter(invoice => invoice.task === queue);
  const taskLabels = { Erfassung: "Bei der Erfassung", Prüfung: "In der Steuerprüfung", Fertig: "Freigegeben" };
  React.useEffect(() => {
    if (!canAssign) return;
    let active = true;
    void api<{ reviewers: { id: number; username: string }[] }>("/api/reviewers").then(result => {
      if (active) setReviewers(result.reviewers);
    }).catch(() => { if (active) setError("Prüfende konnten nicht geladen werden."); });
    return () => { active = false; };
  }, [canAssign]);
  return <>
    <header><span className="brand">YourTaxHelper</span>
      {session?.user && <div className="identity">{session.user} · {session.roles.join(" / ")}
        <button disabled={busy} onClick={() => run(async () => {
          await api("/api/logout", {}); setSession(await api<Session>("/api/session")); setDetail(null); setInvoices([]); setExportJob(null); setAnalysisNotice(null); setHasUploadFile(false); setBatchResults([]); setReviewers([]); setQueue("Alle");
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
        <div className="title"><h1>Eingangsrechnungen</h1>{canReview && <a href="/api/export">Freigegebene Rechnungen exportieren</a>}</div>
        <section className="panel invoice-upload roles-panel">
          <h2>Meine Aufgaben</h2>
          {canUpload && <p><strong>Erfassung</strong> · E-Rechnungen hochladen und klassifizieren. Zurückgestellte Rechnungen erneut bearbeiten.</p>}
          {canReview && <p><strong>Steuerprüfung</strong> · Rechnungsdaten, KoSIT-Ergebnis und Kostenkategorie prüfen. Rechnungen freigeben, zurückstellen oder freigegebene Rechnungen exportieren.</p>}
          {canAssign && <p><strong>Administration</strong> · Offene Rechnungen im Blick behalten und prüfenden Mitarbeitenden zuweisen.</p>}
          <div className="task-filters" aria-label="Rechnungen nach Zuständigkeit filtern">
            {(["Alle", "Erfassung", "Prüfung", "Fertig"] as const).map(item =>
              <button key={item} aria-pressed={queue === item} onClick={() => setQueue(item)}>
                {item === "Alle" ? "Alle Rechnungen" : taskLabels[item]} ({item === "Alle" ? invoices.length : invoices.filter(invoice => invoice.task === item).length})
              </button>)}
          </div>
        </section>
        {canUpload && <section className="panel invoice-upload">
          <h2>Elektronische Rechnung hochladen</h2>
          <form onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            const file = new FormData(form);
            if (!hasUploadFile) {
              if (detail && canAnalyze) void run(() => analyzeInvoice(detail.id));
              return;
            }
            void run(async () => {
              setAnalysisNotice(null);
              setUploadPending(true);
              try {
                const result = await api<{ id: number }>("/api/upload", file);
                form.reset();
                setHasUploadFile(false);
                await load(result.id);
                if (canAnalyze) await analyzeInvoice(result.id);
              } finally {
                setUploadPending(false);
              }
            });
          }}>
            <label>Datei auswählen <input type="file" name="file" accept={session.demo ? ".xml" : ".xml,.pdf"}
              disabled={busy} onChange={event => setHasUploadFile(Boolean(event.currentTarget.files?.length))} /></label>
            <button className="primary" disabled={busy || (!hasUploadFile && !(detail && canAnalyze))}>
              {analysisPending ? "Analyse wird geladen …" : uploadPending ? "Rechnung wird hochgeladen …" :
                !hasUploadFile && detail && canAnalyze ? (session.live_analysis ? "Ausgewählte Rechnung mit Gemini analysieren" : "Beispielanalyse anzeigen") :
                session.live_analysis ? "Hochladen und mit Gemini analysieren" : canAnalyze ? "Hochladen und Beispielanalyse anzeigen" : "Rechnung hochladen"}
            </button>
          </form>
        </section>}
        {session.demo && canUpload && <section className="panel invoice-upload" aria-labelledby="batch-title">
          <h2 id="batch-title">Gemini-Analyse der Demo-Rechnungen</h2>
          <button disabled={busy || !session.live_analysis} onClick={() => run(async () => {
            setBatchPending(true);
            setBatchResults([]);
            try {
              const { results } = await api<{ results: BatchResult[] }>("/api/demo/analyze-pack", {});
              setBatchResults(results);
            } finally {
              setBatchPending(false);
            }
          })}>{batchPending ? "20 Rechnungen werden analysiert …" : "20 Demo-Rechnungen mit Gemini analysieren"}</button>
          {!session.live_analysis && <p>Gemini-Live-Analyse ist derzeit nicht verfügbar.</p>}
          {batchPending && <p role="status">Die Ergebnisse erscheinen hier.</p>}
          {batchResults.length > 0 && <>
            <p role="status">{batchResults.filter(row => row.category === row.expected).length} von {batchResults.length} Vorschlägen stimmen mit den erwarteten Kategorien überein. Modell: {batchResults[0].model}.</p>
            <div className="batch-table"><table aria-labelledby="batch-title">
              <thead><tr><th>Rechnung</th><th>Position</th><th>Gemini-Kategorie</th><th>Erwartet</th><th>Begründung und Beleg</th><th>Richtlinie</th></tr></thead>
              <tbody>{batchResults.map(row => <tr key={row.number}>
                <th scope="row">{row.number}</th><td>{row.item}</td><td><strong>{row.category}</strong></td><td>{row.expected}</td>
                <td>{row.reason}<blockquote>{row.evidence}</blockquote></td><td>{row.policy_reference?.id || "–"}</td>
              </tr>)}</tbody>
            </table></div>
          </>}
        </section>}
        {canReview && session.batch_export && !session.demo && <form className="upload panel" onSubmit={event => {
          event.preventDefault();
          const month = new FormData(event.currentTarget).get("month");
          void run(async () => setExportJob(await api<ExportJob>("/api/exports", { month })));
        }}>
          <label>Freigabemonat<input type="month" name="month" required /></label>
          <button disabled={busy || exportJob?.status === "queued" || exportJob?.status === "running"}>Monatsexport erstellen</button>
          {exportJob && <span role="status">{{
            queued: "Export wartet", running: "Export läuft", ready: "Export fertig", failed: "Export fehlgeschlagen",
          }[exportJob.status]}</span>}
          {exportJob?.status === "ready" && <a href={`/api/exports/${exportJob.id}/download`}>Stapel-CSV herunterladen</a>}
        </form>}
        <div className="workspace">
          <aside className="panel"><h2>Rechnungen</h2>
            {visibleInvoices.map(item => <button key={item.id} className={detail?.id === item.id ? "selected" : ""}
              disabled={busy} aria-haspopup="dialog" onClick={() => run(async () => {
                const invoice = await api<Detail>("/api/invoices/" + item.id);
                flushSync(() => {
                  setAnalysisNotice(null);
                  setDetail(invoice);
                });
                preview.current?.showModal();
              })}>
              <strong>{item.number || "Ohne Rechnungsnummer"}</strong><span>{item.supplier || "Lieferant unbekannt"}</span>
              <small>{taskLabels[item.task]}{item.task === "Prüfung" && item.assigned_reviewer && ` · ${item.assigned_reviewer}`}</small>
            </button>)}
            {!visibleInvoices.length && <p>Keine Rechnungen in dieser Ansicht.</p>}
          </aside>
          {detail && <div className="details">
            <section className="panel">
              <div className="title"><h2>Rechnungsdaten</h2><button onClick={() => preview.current?.showModal()}>E-Rechnung öffnen</button></div>
              <p className="muted">{detail.format}{detail.simulated && " · Fiktive Rechnung"}</p>
              <dl><dt>Lieferant</dt><dd>{detail.data.supplier || "—"}</dd>
                <dt>Rechnungsdatum</dt><dd>{detail.data.date || "—"}</dd>
                <dt>Leistungsdatum</dt><dd>{detail.data.service_date || "—"}</dd>
                <dt>Bruttobetrag</dt><dd>{detail.data.amount || "—"} {detail.data.currency}</dd></dl>
              <h3>Positionen</h3><ul>{detail.data.items.map((item, index) => <li key={index}>{item}</li>)}</ul>
              <dialog className="invoice-preview panel" ref={preview} aria-labelledby="invoice-preview-title">
                <div className="title">
                  <h2 id="invoice-preview-title">E-Rechnung {detail.data.number || ""}</h2>
                  <form method="dialog"><button>Schließen</button></form>
                </div>
                <p className="muted">Lesansicht der strukturierten Rechnungsdaten · {detail.format}</p>
                <dl>
                  <dt>Lieferant</dt><dd>{detail.data.supplier || "—"}</dd>
                  <dt>Rechnungsdatum</dt><dd>{detail.data.date || "—"}</dd>
                  <dt>Leistungsdatum</dt><dd>{detail.data.service_date || "—"}</dd>
                  <dt>Bruttobetrag</dt><dd>{detail.data.amount || "—"} {detail.data.currency}</dd>
                </dl>
                <h3>Rechnungspositionen</h3>
                <ol>{detail.data.items.map((item, i) => <li key={i}>{item}</li>)}</ol>
                <a href={`/api/invoices/${detail.id}/original`}>Originaldatei herunterladen</a>
              </dialog>
            </section>
            <section className="panel">
              <h2>Kategorie &amp; Prüfung</h2>
              {analysis && <textarea className="analysis-output" ref={analysisOutput} aria-label="Analyseergebnis"
                readOnly rows={8} value={[
                  analysis.model,
                  analysis.category,
                  analysis.reason,
                  analysis.evidence,
                  analysis.policy_reference?.title,
                  analysis.policy_reference?.text,
                ].filter(Boolean).join("\n\n")} />}
              {analysisNotice && "error" in analysisNotice &&
                <p className="warning" role="alert">{analysisNotice.error}</p>}
              <h3>Zuständigkeit</h3>
              <p>{taskLabels[detail.task]} · Erfasst von {detail.uploaded_by}</p>
              {detail.task !== "Fertig" && <p>Prüfung: {detail.assigned_reviewer || "Noch niemandem zugewiesen"}</p>}
              {canAssign && detail.task !== "Fertig" && <form key={`${detail.id}:${detail.assigned_reviewer ?? ""}:${reviewers.length}`} onSubmit={event => {
                event.preventDefault();
                const reviewer = new FormData(event.currentTarget).get("reviewer");
                void run(async () => {
                  await api(`/api/invoices/${detail.id}/assignment`, { reviewer_id: reviewer ? Number(reviewer) : null });
                  await load(detail.id);
                });
              }}>
                <label>Prüfung zuweisen<select name="reviewer" defaultValue={reviewers.find(user => user.username === detail.assigned_reviewer)?.id ?? ""}>
                  <option value="">Keine Zuweisung</option>
                  {reviewers.map(user => <option key={user.id} value={user.id}>{user.username}</option>)}
                </select></label>
                <button disabled={busy}>Zuweisung speichern</button>
              </form>}
              {detail.validation.status && <>
                <h3>XRechnung-Validierung</h3>
                <p>{{ pending: "KoSIT-Prüfung läuft", accepted: "Von KoSIT angenommen", rejected: "Von KoSIT abgelehnt", unavailable: "KoSIT-Prüfung nicht verfügbar" }[detail.validation.status]}</p>
                {detail.validation.findings?.map((finding, i) => <p key={i}>{finding.code} {finding.message}</p>)}
              </>}
              <h3>Formale Prüfindikatoren</h3>
              {detail.findings.length ? detail.findings.map(item => <div key={item.field} className="warning">
                <strong>{item.message}</strong><div>{item.basis}</div>
              </div>) : <p>Keine Auffälligkeit bei den implementierten Feldprüfungen.</p>}
              {canReview && (!detail.assigned_reviewer || detail.assigned_reviewer === session.user) && (!session.demo || detail.simulated) && <form key={`${detail.id}:${analysis?.id ?? 0}`} onSubmit={event => {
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
