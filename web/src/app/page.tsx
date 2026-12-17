"use client";

import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import Link from "next/link";
import {
  Activity, ArrowDown, ArrowRight, ArrowUpRight, BookOpen, ChevronDown, ChevronRight,
  ClipboardList, FlaskConical, ListChecks, Network, Search, ShieldCheck, Users, X,
  type LucideIcon,
} from "lucide-react";
import type { ConsultResponse, Interaction, PatientSummary } from "@/lib/types";

const NOTICE = "Decision support for clinicians. Not a diagnosis or treatment order.";
const DEMO_QUESTION = "Which hemodynamic measures did the systematic review report when evaluating response to pulmonary arterial hypertension therapy in moderate to severe portopulmonary hypertension?";
const DEMO_SUBJECT = "10000032";
const medicationStatus = {
  complete: { label: "PrimeKG check completed", tone: "ok" },
  incomplete: { label: "PrimeKG check incomplete", tone: "warning" },
  unavailable: { label: "PrimeKG check unavailable", tone: "warning" },
  not_run: { label: "PrimeKG check not run", tone: "neutral" },
} as const;

type Tone = "info" | "ok" | "warning" | "neutral";

function Pill({ tone = "info", children }: { tone?: Tone; children: ReactNode }) {
  return <span className="status-pill" data-tone={tone}>{children}</span>;
}

function PanelHeading({ title, subtitle, icon: Icon, step }: { title: string; subtitle?: string; icon?: LucideIcon; step?: string }) {
  return (
    <header className="panel-heading">
      {step ? <span className="workflow-number" aria-hidden="true">{step}</span> : Icon && <span className="panel-icon"><Icon aria-hidden="true" /></span>}
      <div className="min-w-0">
        <h2 className="text-lg leading-tight font-bold tracking-tight">{title}</h2>
        {subtitle && <p className="mt-1 text-sm leading-snug text-muted">{subtitle}</p>}
      </div>
    </header>
  );
}

function Disclosure({ title, children, className = "" }: { title: string; children: ReactNode; className?: string }) {
  return (
    <details className={`workspace-disclosure ${className}`}>
      <summary>{title}<ChevronDown size={16} aria-hidden="true" /></summary>
      <div className="mt-3">{children}</div>
    </details>
  );
}

function GraphFindings({ rows }: { rows: Interaction[] }) {
  return (
    <ul className="grid gap-2 sm:grid-cols-2">
      {rows.map((row, i) => (
        <li key={i} className="rounded-lg border border-border border-l-[3px] border-l-[var(--sky)] bg-[#f7fbff] px-3 py-2.5 text-sm [overflow-wrap:anywhere]">
          <p className="font-semibold">{row.drug_a} <span aria-hidden="true">·</span> {row.drug_b}</p>
          <p className="text-muted">{row.relation}</p>
          <p className="mt-1 text-xs text-muted">{row.via}</p>
        </li>
      ))}
    </ul>
  );
}

function HeroArtwork() {
  return (
    <svg className="hero-art" viewBox="0 0 740 265" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <pattern id="clinical-grid" width="26" height="26" patternUnits="userSpaceOnUse">
          <path d="M26 0H0V26" fill="none" stroke="#4FA3E0" strokeOpacity=".19" />
        </pattern>
        <linearGradient id="signal" x2="1" y2="0">
          <stop stopColor="#4FA3E0" stopOpacity=".2" /><stop offset=".66" stopColor="#83c9f6" /><stop offset="1" stopColor="#4FA3E0" stopOpacity=".48" />
        </linearGradient>
      </defs>
      <path fill="url(#clinical-grid)" d="M0 0h740v265H0z" />
      <g fill="none" stroke="#4FA3E0" strokeOpacity=".31">
        <circle cx="557" cy="129" r="91" /><circle cx="557" cy="129" r="70" /><circle cx="557" cy="129" r="48" />
        <path strokeDasharray="4 6" d="M557 22v214M447 129h221" />
        <path d="M375 221h90l16-17h92m50-143h55l14 14h48M438 45h-49l-14 14h-58" />
      </g>
      <path d="M20 154h376l14-12 12 12h51l15-22 12 22h31l15-52 12 77 17-39 11 14h38l12-9 10 9h124" fill="none" stroke="url(#signal)" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx="546" cy="102" r="4.5" fill="#F59E0B" />
      <g fill="#85c9fa" opacity=".8"><circle cx="375" cy="221" r="3" /><circle cx="623" cy="61" r="3" /><circle cx="317" cy="59" r="3" /></g>
    </svg>
  );
}

function Results({ result, onLoadExample }: { result: ConsultResponse; onLoadExample: () => void }) {
  const check = medicationStatus[result.medication_check?.status ?? "unavailable"];
  const empty = result.evidence_status === "no_relevant_evidence";
  const supported = result.claims.filter((claim) => claim.support === "supported");
  const verifiedSteps = result.mode === "llm" && result.evidence_status === "supported" && supported.length > 0;

  return (
    <div id="consult-results" className="workspace-enter space-y-4" aria-label="Consult results">
      <section className="workspace-surface border-t-[3px] border-t-[var(--sky)]">
        <PanelHeading title={empty ? "Literature search" : result.mode === "llm" ? "Suggested next steps" : "Evidence excerpts"} subtitle="Consult results" icon={ListChecks} />
        <div className="panel-body space-y-4">
          {verifiedSteps ? (
            <ol className="space-y-3">
              {supported.map((claim, i) => (
                <li key={i} className="flex gap-3 rounded-xl border border-border bg-[#f7fbff] p-4">
                  <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-[var(--ink)] text-xs font-bold text-white">{String(i + 1).padStart(2, "0")}</span>
                  <div className="min-w-0">
                    <p className="leading-relaxed">{claim.text}</p>
                    <div className="mt-2 flex flex-wrap gap-2">
                      {claim.citation_ids.map((id) => <a key={id} href={`#src-${id}`} className="status-pill hover:underline" data-tone="info"><BookOpen size={13} aria-hidden="true" />{id}<ArrowDown size={12} aria-hidden="true" /></a>)}
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          ) : <p className="whitespace-pre-wrap font-serif text-lg leading-relaxed">{result.recommendation}</p>}
          {empty && (
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-sm text-muted">The local corpus covers a limited range of topics. Try a focused question about one diagnosis.</p>
              <button type="button" onClick={onLoadExample} className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm font-bold text-ix hover:bg-[var(--paper)]">Load example <ArrowRight size={15} aria-hidden="true" /></button>
            </div>
          )}
          {result.claims.length > 0 && (
            <Disclosure title={`${result.mode === "llm" ? "Evidence check for drafted steps" : "Claim evidence check"} · ${result.claims.length}`} className="rounded-xl border border-border p-4 text-sm">
              <ul className="space-y-3">
                {result.claims.map((claim, i) => (
                  <li key={i} className="space-y-2 border-t border-border pt-3">
                    <p>{claim.text}</p>
                    <div className="flex flex-wrap items-center gap-2">
                      <Pill tone={claim.support === "supported" ? "ok" : "warning"}>{claim.support === "supported" ? "Supported by the source" : claim.flag || "Not supported"}</Pill>
                      {claim.citation_ids.map((id) => <a key={id} href={`#src-${id}`} className="font-semibold text-ix underline">{id}</a>)}
                    </div>
                  </li>
                ))}
              </ul>
            </Disclosure>
          )}
        </div>
      </section>

      {result.sources.length > 0 && (
        <section className="workspace-surface">
          <PanelHeading title="Evidence sources" subtitle="Open a publication or review the exact passage used." icon={BookOpen} />
          <ul className="panel-body grid gap-3">
            {result.sources.map((source) => (
              <li key={source.id} id={`src-${source.id}`} className="source-entry text-sm">
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <Pill>{source.id}</Pill>
                  <a href={source.url} target="_blank" rel="noreferrer" className="font-semibold text-ix hover:underline">{source.title} <ArrowUpRight size={13} className="inline" aria-label="Opens in a new tab" /></a>
                </div>
                {source.excerpt && <Disclosure title="Show supporting passage" className="mt-2.5 text-xs"><blockquote className="whitespace-pre-wrap border-l-[3px] border-[var(--sky)] bg-[var(--paper)] p-3 text-sm leading-relaxed">{source.excerpt}</blockquote></Disclosure>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="workspace-surface">
        <PanelHeading title="Chart medication check" subtitle="PrimeKG relationship lookup" icon={ShieldCheck} />
        <div className="panel-body space-y-3">
          <Pill tone={check.tone}>{check.label}</Pill>
          {result.medication_check?.notes.map((note) => <p key={note} className="text-sm text-muted">{note}</p>)}
          {result.interactions.length > 0 ? <GraphFindings rows={result.interactions} /> : result.medication_check?.status === "complete" && <p className="text-sm">No matches in the loaded PrimeKG slice.</p>}
          {(result.general_contraindications || []).length > 0 && (
            <Disclosure title={`General disease contraindications · ${result.general_contraindications.length}`} className="rounded-xl border border-border p-4 text-sm">
              <p className="mb-3 text-muted">These drugs were not matched to chart medications.</p>
              <GraphFindings rows={result.general_contraindications} />
            </Disclosure>
          )}
        </div>
      </section>

      {result.patient && (
        <section className="workspace-surface">
          <PanelHeading title="Patient context" subtitle={`Subject ${result.patient.subject_id} · Admission ${result.patient.hadm_id}`} icon={ClipboardList} />
          <div className="panel-body space-y-3 text-sm">
            <p className="text-muted">{[result.patient.age != null ? `Age ${result.patient.age}` : null, result.patient.sex, result.patient.admission_type].filter(Boolean).join(" · ")}</p>
            <p><strong>Diagnoses:</strong> {result.patient.diagnoses.join("; ") || "None listed"}</p>
            {result.patient.drugs.length > 0 && <div className="flex flex-wrap gap-1.5" aria-label="Chart medications">{result.patient.drugs.map((drug) => <Pill key={drug} tone="neutral">{drug}</Pill>)}</div>}
            {result.patient.abnormal_labs.length > 0 && <p><strong>Abnormal labs:</strong> {result.patient.abnormal_labs.join("; ")}</p>}
            {!!result.patient.unmatched_drugs?.length && <p className="rounded-lg bg-flag-bg p-3 text-flag"><strong>Unmatched medication names:</strong> {result.patient.unmatched_drugs.join(", ")}</p>}
          </div>
        </section>
      )}

      {(result.graph_context || []).length > 0 && (
        <section className="workspace-surface">
          <PanelHeading title="Graph context" icon={Network} />
          <div className="panel-body text-sm">
            <Disclosure title={`Show graph context · ${result.graph_context.length}`}>
              <ul className="list-disc space-y-1 pl-5 text-muted">{result.graph_context.map((row, i) => <li key={i}>{row}</li>)}</ul>
            </Disclosure>
          </div>
        </section>
      )}
    </div>
  );
}

export default function Home() {
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [patientStatus, setPatientStatus] = useState<"loading" | "ready" | "error">("loading");
  const [filter, setFilter] = useState("");
  const [selectedPatient, setSelectedPatient] = useState<PatientSummary | null>(null);
  const [question, setQuestion] = useState("");
  const [k, setK] = useState("5");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ConsultResponse | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/patients", { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not load demo charts.");
        const data = await response.json();
        const list = Array.isArray(data) ? data : data?.patients;
        if (!Array.isArray(list)) throw new Error("Invalid patient response.");
        setPatients(list);
        setPatientStatus("ready");
      })
      .catch(() => { if (!controller.signal.aborted) setPatientStatus("error"); });
    return () => controller.abort();
  }, []);

  const filtered = useMemo(() => {
    const term = filter.trim().toLowerCase();
    return term ? patients.filter((p) => p.subject_id.toLowerCase().includes(term) || p.diagnoses.join(" ").toLowerCase().includes(term)) : patients;
  }, [patients, filter]);

  function pickPatient(patient: PatientSummary | null) {
    setSelectedPatient(patient);
    setResult(null);
    setError(null);
  }

  function loadDemo() {
    pickPatient(patients.find((patient) => patient.subject_id === DEMO_SUBJECT) ?? null);
    setFilter("");
    setQuestion(DEMO_QUESTION);
    setK("5");
    document.getElementById("consult-question")?.focus();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (loading) return;
    setError(null);
    setResult(null);
    if (!question.trim() && !selectedPatient) {
      setError("Enter a clinical question or select a demo chart.");
      return;
    }
    setLoading(true);
    try {
      const response = await fetch("/api/consult", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question.trim() || null, subject_id: selectedPatient?.subject_id ?? null, k: Number(k) }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "Could not complete the consult.");
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete the consult.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <header className="masthead">
        <div className="workspace-shell flex min-h-16 items-center justify-between gap-3">
          <Link href="/" className="flex items-center gap-2.5 text-white outline-offset-4">
            <span className="grid size-8 place-items-center rounded-lg bg-[#163f66] text-[#a7d8fa]"><Activity size={19} aria-hidden="true" /></span>
            <span className="text-lg font-bold tracking-tight">Clinical RAG<span className="text-[#76bef2]">.</span></span>
          </Link>
          <span className="eyebrow inline-flex items-center gap-2 rounded-full border border-[#527a9d] px-2.5 py-1 text-[#d2eafd]"><span className="size-1.5 rounded-full bg-[var(--sky)]" aria-hidden="true" />Demo workspace</span>
        </div>
      </header>

      <section className="hero" aria-labelledby="page-title">
        <HeroArtwork />
        <div className="workspace-shell py-9 sm:py-12">
          <p className="eyebrow mb-3 flex items-center gap-2.5 text-[#a7d8fa]"><span className="h-px w-6 bg-[var(--sky)]" aria-hidden="true" />Clinical workspace</p>
          <h1 id="page-title" className="max-w-2xl font-serif text-[clamp(2rem,5vw,3.6rem)] leading-[1.08] font-semibold tracking-[-.036em]">Clinical decision support</h1>
          <p className="mt-3 max-w-xl text-base leading-relaxed text-[#d5e7f7]">Review cited literature, chart context, and medication findings in one consult.</p>
        </div>
      </section>

      <main className="workspace-shell workspace-enter py-6 sm:py-8">
        <div className="workspace-grid">
          <aside className="patient-rail workspace-surface" aria-label="Patient directory">
            <PanelHeading step="01" title="Patient directory" subtitle="Optional · MIMIC-IV demo charts" />
            <div className="px-4 pt-4 pb-3">
              <label htmlFor="patient-filter" className="sr-only">Filter by subject ID or diagnosis</label>
              <div className="relative">
                <Search size={16} className="pointer-events-none absolute top-3 left-3 text-ix" aria-hidden="true" />
                <input id="patient-filter" value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Subject ID or diagnosis" className="h-10 w-full rounded-lg border border-border bg-[#f8fbfe] pl-9 pr-2 text-sm placeholder:text-muted" />
              </div>
              {patientStatus === "ready" && <p className="mt-2.5 text-xs font-semibold text-muted">{filter.trim() ? `${filtered.length} of ` : ""}{patients.length} demo charts</p>}
            </div>
            <div className="patient-list" aria-busy={patientStatus === "loading"}>
              {patientStatus !== "ready" ? <p className="border-t border-border p-4 text-sm text-muted">{patientStatus === "loading" ? "Loading demo charts…" : "Demo charts couldn’t be loaded. You can still ask a general question."}</p> : filtered.length === 0 ? <p className="border-t border-border p-4 text-sm text-muted">No matching charts.</p> : filtered.map((patient) => (
                <button key={patient.subject_id} type="button" className="patient-row disabled:cursor-wait" aria-pressed={selectedPatient?.subject_id === patient.subject_id} disabled={loading} onClick={() => pickPatient(patient)}>
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-bold tabular-nums">{patient.subject_id}</span><ChevronRight size={15} className="shrink-0 text-ix" aria-hidden="true" />
                  </span>
                  <span className="mt-0.5 block text-xs text-muted">{[patient.age != null ? `${patient.age}y` : null, patient.sex, patient.admission_type].filter(Boolean).join(" · ")}</span>
                  <span className="mt-1 block line-clamp-2 text-sm leading-snug">{patient.diagnoses.join("; ") || "No diagnoses listed"}</span>
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 rounded-b-[1.1rem] border-t border-border bg-[#f7fbff] px-4 py-3 text-xs text-muted"><Users size={15} aria-hidden="true" /> Demo data only</div>
          </aside>

          <div className="min-w-0 space-y-4">
            <section className="workspace-surface">
              <PanelHeading step="02" title="New consult" subtitle="Ask a focused question or review a selected chart." />
              <form onSubmit={submit}>
                <fieldset disabled={loading} className="panel-body min-w-0 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-[var(--paper)] px-3.5 py-2.5 text-sm">
                    <span className="inline-flex items-center gap-2"><ClipboardList size={17} className="shrink-0 text-ix" aria-hidden="true" />{selectedPatient ? <span>Chart <strong>{selectedPatient.subject_id}</strong> <span className="text-muted">· Admission {selectedPatient.hadm_id}</span></span> : <span className="text-muted">No chart selected · General literature search</span>}</span>
                    {selectedPatient && <button type="button" className="inline-flex items-center gap-1 font-semibold text-ix hover:underline" onClick={() => pickPatient(null)}><X size={14} aria-hidden="true" /> Clear chart</button>}
                  </div>
                  <div>
                    <label htmlFor="consult-question" className="mb-1.5 block text-sm font-bold">Clinical question</label>
                    <textarea id="consult-question" rows={3} value={question} onChange={(event) => setQuestion(event.target.value)} className="question-box" placeholder="Ask about evidence for a diagnosis, finding, or decision…" aria-describedby="consult-hint" />
                    <p id="consult-hint" className="mt-1.5 text-xs text-muted">Leave blank to search the selected chart’s first three diagnoses.</p>
                  </div>
                  {!!selectedPatient?.diagnoses.length && (
                    <div className="flex flex-wrap gap-2">
                      {selectedPatient.diagnoses.map((diagnosis) => {
                        const focusQuestion = selectedPatient.focus_questions?.[diagnosis]
                          ?? `What evidence is available for ${diagnosis.toLowerCase()}?`;
                        return (
                          <button
                            key={diagnosis}
                            type="button"
                            onClick={() => setQuestion(focusQuestion)}
                            className="status-pill text-left hover:underline"
                            data-tone="info"
                          >
                            Focus on {diagnosis}
                          </button>
                        );
                      })}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                    <div className="flex items-center gap-2 text-sm">
                      <label htmlFor="top-k" className="font-semibold">Search depth</label>
                      <input id="top-k" type="number" min="1" max="20" required value={k} onChange={(event) => setK(event.target.value)} className="h-9 w-16 rounded-lg border border-border bg-[#f8fbfe] px-2 text-center font-semibold tabular-nums" />
                    </div>
                    <button type="submit" className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[var(--ix)] px-4 py-2 font-semibold text-white shadow-sm hover:bg-[#114f99] disabled:opacity-65">{loading ? "Running consult…" : "Run consult"}<ArrowRight size={17} aria-hidden="true" /></button>
                  </div>
                </fieldset>
              </form>
            </section>

            {error && <div role="alert" className="rounded-xl border border-[#edc976] bg-flag-bg p-4 text-sm font-semibold text-flag">{error}</div>}

            {loading ? (
              <section role="status" className="workspace-surface border-t-[3px] border-t-[var(--sky)]">
                <div className="panel-body flex items-center gap-3">
                  <span className="size-5 shrink-0 animate-spin rounded-full border-2 border-border border-t-[var(--ix)]" aria-hidden="true" />
                  <div><p className="font-bold">Consult in progress</p><p className="text-sm text-muted">Retrieving literature, checking chart medications, and verifying drafted steps.</p></div>
                </div>
              </section>
            ) : result ? <Results result={result} onLoadExample={loadDemo} /> : (
              <section className="workspace-surface">
                <div className="panel-body flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-start gap-3">
                    <span className="panel-icon"><FlaskConical aria-hidden="true" /></span>
                    <div><h2 className="font-bold">Rehearsed literature example</h2><p className="mt-0.5 max-w-md text-sm text-muted">Load a verified question and its companion demo chart, then run the consult.</p></div>
                  </div>
                  <button type="button" onClick={loadDemo} className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm font-bold text-ix hover:bg-[var(--paper)]">Load example <ArrowRight size={15} aria-hidden="true" /></button>
                </div>
              </section>
            )}
          </div>
        </div>
        <footer className="mt-6 flex items-start gap-2 border-t border-border py-4 text-sm text-muted"><ShieldCheck size={17} className="mt-0.5 shrink-0 text-ix" aria-hidden="true" />{NOTICE}</footer>
      </main>
    </>
  );
}
