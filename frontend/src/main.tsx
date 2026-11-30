import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { ComplaintEditor, WardRecord, dateLabel, emptyContact, freshDraft, locationLabel, locationReady } from "./complaint";
import type { Category, Draft, Evidence, Order, Report, Status, WardOrder } from "./complaint";
import { currentPosition, mergeLocationHints } from "./location";
import type { LocationHints, LocationLookup } from "./location";
import "@fontsource-variable/inter";
import "@fontsource-variable/plus-jakarta-sans";
import "./style.css";

const statuses = ["Reported", "In progress", "Resolved"] as const;
const teams = ["Sanitation", "Drainage", "Street Lighting"];
const sample = "Shiv Public School ke peeche kachra pada hai, teen din se naali ka paani bahar aa raha hai, aur streetlight nahi jal rahi.";
type Interpretation = { draft: Draft; confirm: boolean; message: string; repeat: boolean };
type Config = {
  voice_input: boolean; voice_output: boolean; categories: Category[];
  address_lookup: boolean; ward_lookup: boolean;
};
type ResidentMode = "report" | "track";

async function request(path: string, options?: RequestInit) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const first = Array.isArray(data.detail) ? data.detail[0] : undefined;
    throw new Error(typeof data.detail === "string" ? data.detail : first?.msg ?? "The request failed. Try again.");
  }
  return response;
}

async function json<T>(path: string, method = "GET", data?: unknown): Promise<T> {
  const options = data === undefined ? { method } : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  };
  return (await request(path, options)).json();
}

function message(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

function readSaved(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem("one-call-cases") ?? "[]");
    return Array.isArray(value) ? value.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

function useAudio() {
  const active = useRef<{ player: HTMLAudioElement; url: string } | null>(null);
  function stop() {
    active.current?.player.pause();
    if (active.current) URL.revokeObjectURL(active.current.url);
    active.current = null;
  }
  useEffect(() => stop, []);
  async function play(path: string, draft?: Draft & { repeat?: boolean }) {
    stop();
    const response = await request(path, draft ? {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(draft),
    } : undefined);
    const url = URL.createObjectURL(await response.blob());
    const player = new Audio(url);
    active.current = { player, url };
    player.onended = () => { if (active.current?.player === player) stop(); };
    try {
      await player.play();
    } catch (error) {
      stop();
      throw error;
    }
  }
  return { play, stop };
}

function Resident({ mode, setMode, setNavLocked }: {
  mode: ResidentMode; setMode: (mode: ResidentMode) => void; setNavLocked: (locked: boolean) => void;
}) {
  const [config, setConfig] = useState<Config | null>(null);
  const [draft, setDraft] = useState<Draft>(freshDraft);
  const [contact, setContact] = useState(emptyContact);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [declared, setDeclared] = useState(false);
  const [showEditor, setShowEditor] = useState(false);
  const [text, setText] = useState("");
  const [clarification, setClarification] = useState("");
  const [reply, setReply] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [otherCases, setOtherCases] = useState<Report[]>([]);
  const [saved, setSaved] = useState(readSaved);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [locating, setLocating] = useState(false);
  const [locationNotice, setLocationNotice] = useState("");
  const [error, setError] = useState("");
  const [reviewError, setReviewError] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const clipLimit = useRef<number | undefined>(undefined);
  const requestId = useRef<string | null>(null);
  const locationHints = useRef<LocationHints>({});
  const audio = useAudio();
  const ready = draft.issues.length > 0 && locationReady(draft);

  useEffect(() => {
    json<Config>("/api/config").then(setConfig).catch((err) => setError(message(err)));
    return () => {
      window.clearTimeout(clipLimit.current);
      recorder.current?.stream.getTracks().forEach((track) => track.stop());
    };
  }, []);

  useEffect(() => {
    audio.stop();
    setText("");
    setError("");
  }, [mode]);

  useEffect(() => { setNavLocked(busy || recording); }, [busy, recording, setNavLocked]);

  async function run(action: () => Promise<void>, review = false) {
    setError("");
    setReviewError("");
    setBusy(true);
    try { await action(); } catch (err) { (review ? setReviewError : setError)(message(err)); }
    finally { setBusy(false); }
  }

  function updateDraft(value: Draft, fromLocationCapture = false) {
    requestId.current = null;
    if (!fromLocationCapture && (value.location.latitude !== draft.location.latitude
      || value.location.longitude !== draft.location.longitude)) {
      value = { ...value, location: mergeLocationHints(value.location, locationHints.current).location };
      locationHints.current = {};
      setLocationNotice("");
    }
    setDraft(value);
    setReply("");
  }

  async function captureLocation() {
    audio.stop();
    setLocating(true);
    setLocationNotice("");
    try {
      const { latitude, longitude, accuracy } = await currentPosition();
      let lookup: LocationLookup | undefined;
      let lookupFailed = false;
      if (config?.address_lookup || config?.ward_lookup) {
        try {
          lookup = await json<LocationLookup>("/api/location/lookup", "POST", {
            latitude, longitude, look_up_address: config.address_lookup,
          });
        } catch {
          lookupFailed = Boolean(config.address_lookup);
        }
      }
      const { location, applied } = mergeLocationHints(
        { ...draft.location, latitude, longitude }, locationHints.current, lookup,
      );
      locationHints.current = applied;
      updateDraft({ ...draft, location }, true);
      const captured = `Coordinates filled (about ±${Math.round(accuracy)} m).`;
      const next = lookupFailed || lookup?.address_unavailable
        ? "Address lookup was unavailable. You can enter the address below."
        : "Review the issue location before submitting.";
      setLocationNotice(`${captured} ${next}`);
    } catch (err) {
      setLocationNotice(message(err));
    } finally {
      setLocating(false);
    }
  }

  async function save(value: Draft) {
    if (!declared) throw new Error("Confirm the declaration before submitting.");
    requestId.current ??= crypto.randomUUID();
    const created = await json<Report>("/api/cases", "POST", {
      ...value, id: requestId.current, complainant: contact, declaration: declared, evidence,
    });
    const ids = [...new Set([created.id, ...saved])];
    try { localStorage.setItem("one-call-cases", JSON.stringify(ids)); } catch { /* Session still holds the ID. */ }
    setSaved(ids);
    updateDraft(freshDraft());
    setContact(emptyContact);
    setEvidence([]);
    setDeclared(false);
    setShowEditor(false);
    setText("");
    setReport(created);
    setMode("track");
  }

  async function applyTurn(input = text, fromVoice = false) {
    const turn = await json<Interpretation>("/api/interpret", "POST", { transcript: input.trim(), draft });
    setShowEditor(true);
    if (turn.confirm) {
      if (declared) {
        await save(turn.draft);
      } else {
        setReply("Confirm the declaration on the form before submitting.");
      }
      return;
    }
    if (JSON.stringify(turn.draft) !== JSON.stringify(draft)) updateDraft(turn.draft);
    setReply(turn.message);
    if (fromVoice && config?.voice_output) {
      await audio.play("/api/voice/review", { ...turn.draft, repeat: turn.repeat });
    }
  }

  async function lookup(query = text, fromVoice = false) {
    setReport(null);
    setOtherCases([]);
    const found = await Promise.all(saved.map(async (id) => {
      const response = await fetch(`/api/cases/${encodeURIComponent(id)}`);
      if (response.status === 404) return null;
      if (!response.ok) throw new Error("Could not load your reports.");
      return await response.json() as Report;
    }));
    const reports = found.filter((item): item is Report => item !== null);
    const selectedGate = query.trim()
      ? (await json<Interpretation>("/api/interpret", "POST", { transcript: query.trim() })).draft.gate
      : null;
    const matches = selectedGate ? reports.filter((item) => item.gate === selectedGate) : reports;
    if (!matches.length) throw new Error("No matching reports are saved in this browser.");
    if (matches.length === 1) {
      setReport(matches[0]);
      if (fromVoice && config?.voice_output) await audio.play(`/api/voice/cases/${matches[0].id}`);
    }
    else setOtherCases(matches);
  }

  async function startRecording() {
    if (!navigator.mediaDevices || typeof MediaRecorder === "undefined") {
      throw new Error("Recording requires a supported browser on localhost or HTTPS.");
    }
    audio.stop();
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true }).catch(() => {
      throw new Error("Microphone unavailable. Allow access or type your update.");
    });
    try {
      const mic = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorder.current = mic;
      mic.ondataavailable = (event) => chunks.push(event.data);
      mic.onstop = () => {
        window.clearTimeout(clipLimit.current);
        stream.getTracks().forEach((track) => track.stop());
        recorder.current = null;
        setRecording(false);
        void run(async () => {
          const kind = mic.mimeType || chunks[0]?.type || "audio/webm";
          const clip = new Blob(chunks, { type: kind });
          const type = kind.includes("mp4") ? "mp4" : kind.includes("ogg") ? "ogg" : "webm";
          const form = new FormData();
          form.set("audio", clip, `report.${type}`);
          const response = await request("/api/voice/transcribe", { method: "POST", body: form });
          const result = await response.json() as { text: string };
          setText(result.text);
          if (mode === "report") await applyTurn(result.text, true);
          else await lookup(result.text, true);
        });
      };
      mic.start();
      setRecording(true);
      clipLimit.current = window.setTimeout(() => {
        if (mic.state === "recording") mic.stop();
      }, 20000);
    } catch (err) {
      stream.getTracks().forEach((track) => track.stop());
      throw err;
    }
  }

  function toggleRecording() {
    const mic = recorder.current;
    if (mic?.state === "recording") {
      mic.stop();
    } else if (!recording) {
      void run(startRecording);
    }
  }

  return (
    <main className="resident-layout">
      <div className="intro">
        <p className="section-label intake-label">Civic intake</p>
        <h1>Report civic issues in one conversation.</h1>
        <p className="intro-copy">Describe what’s happening on your street in Hindi or Hinglish. Review the complaint details before submitting.</p>
      </div>
      <section className="card resident-card" aria-label="Resident services">
        <div className="tabs">
          <button className={mode === "report" ? "selected" : ""} disabled={busy || recording}
                  aria-pressed={mode === "report"} onClick={() => setMode("report")}>Report a problem</button>
          <button className={mode === "track" ? "selected" : ""} disabled={busy || recording}
                  aria-pressed={mode === "track"} onClick={() => setMode("track")}>Check my report</button>
        </div>
        <form className="entry" onSubmit={(event) => {
          event.preventDefault();
          void run(mode === "report" ? applyTurn : lookup);
        }}>
          <div className="voice-panel">
            <button type="button" className={recording ? "mic-button recording" : "mic-button"}
                    disabled={busy || !config?.voice_input}
                    aria-label={recording ? "Stop recording" : "Speak"}
                    onClick={toggleRecording}>
              {recording ? <><span className="stop-icon" aria-hidden="true" />Stop recording</>
                : <span className="mic-icon" aria-hidden="true" />}
            </button>
            <div role="status"><strong>{recording ? "Listening…" : busy ? "Working…" : "Speak Hindi or Hinglish"}</strong>
              <small>{recording ? "Tap stop when you finish speaking"
                : config?.voice_input ? "Tap to start voice capture or type below" : "Type your report below"}</small></div>
          </div>
          <label htmlFor="transcript">{mode === "report" ? "Conversation transcript" : "Which report are you looking for?"}</label>
          <textarea id="transcript" rows={3} maxLength={1200} value={text}
                    onChange={(event) => setText(event.target.value)}
                    placeholder={mode === "report" ? "Describe the issue and a nearby landmark" : "School wali gali mein kya theek hua?"} />
          <div className="actions capture-actions">
            <button className="primary" disabled={busy || recording || (mode === "report" && !text.trim())}>
              {mode === "report" ? "Apply to report" : "Find my report"}
            </button>
            {mode === "report" && <button type="button" className="secondary sample-button" disabled={busy || recording}
              onClick={() => setText(sample)}>Try a sample</button>}
            {mode === "report" && !showEditor && <button type="button" className="quiet" disabled={busy || recording}
              onClick={() => setShowEditor(true)}>Open form</button>}
          </div>
          {config && !config.voice_input && <p className="hint">ElevenLabs key not set. Type your report to continue.</p>}
          {error && <p className="error" role="alert">{error}</p>}
        </form>
        {mode === "report" && (draft.issues.length > 0 || reply) && <div className="capture-results">
          {draft.issues.length > 0 && <>
            <p className="section-label">Detected issues ({draft.issues.length})</p>
            <ul className="detected-issues">{draft.issues.map((key) => <li key={key}>
              {config?.categories.find((category) => category.key === key)?.name ?? key}
            </li>)}</ul>
          </>}
          {reply && (!ready && draft.issues.length > 0
            ? <form className="clarification" onSubmit={(event) => {
              event.preventDefault();
              void run(async () => {
                await applyTurn(clarification);
                setClarification("");
              });
            }}>
              <span className="clarification-label">Clarification needed</span>
              <p role="status">{reply}</p>
              <label htmlFor="clarification">Confirm exact lane or gate</label>
              <div className="clarification-input">
                <input id="clarification" value={clarification} maxLength={1200}
                  placeholder={draft.location.landmark && draft.location.landmark !== "Shiv Public School"
                    ? "For example, saamne wali gali" : "For example, Gate 3 ke peeche"}
                  onChange={(event) => setClarification(event.target.value)} />
                <button type="submit" className="secondary" disabled={busy || recording || !clarification.trim()}>Apply</button>
              </div>
            </form> : <p className="callout" role="status">{reply}</p>)}
        </div>}
        {mode === "track" && otherCases.length > 0 && <section className="section">
          <h2>Choose a saved report</h2>
          {otherCases.map((item) => <button className="case-button" key={item.id}
            onClick={() => { setReport(item); setOtherCases([]); }}>{locationLabel(item.gate, item.location)} · {dateLabel(item.created_at)} · {item.id.slice(0, 8)}</button>)}
        </section>}
        {mode === "track" && report && <section className="section">
          <h2>{locationLabel(report.gate, report.location)}</h2>
          <p className="hint">Case {report.id.slice(0, 8)} · {report.orders.every((item) => item.status === "Resolved") ? "Resolved" : "Open"}</p>
          {report.orders.map((order) => <div className="order" key={order.id}>
            <div><strong>{order.label}</strong><small>{order.team}</small></div>
            <span className={`status ${order.status.toLowerCase().replace(" ", "-")}`}>{order.status}</span>
          </div>)}
          <div className="actions">
            <button className="secondary" disabled={busy}
                    onClick={() => void run(async () => setReport(await json<Report>(`/api/cases/${report.id}`)))}>Refresh status</button>
            {config?.voice_output && <button className="primary" disabled={busy} onClick={() => void run(async () => {
              setReport(await json<Report>(`/api/cases/${report.id}`));
              await audio.play(`/api/voice/cases/${report.id}`);
            })}>Listen to status</button>}
          </div>
        </section>}
      </section>
      {mode === "report" && showEditor && <section className="card section resident-review" aria-label="Review report">
        <div className="review-heading">
          <div><p className="section-label">Structured municipal complaint</p>
            <h2>Review &amp; complete your report</h2></div>
          {config?.voice_output && <button className="secondary" disabled={busy || recording || !draft.issues.length}
            onClick={() => void run(() => audio.play("/api/voice/review", draft), true)}>Listen to summary</button>}
        </div>
        <ComplaintEditor draft={draft} onDraft={updateDraft} categories={config?.categories ?? []}
          contact={contact} onContact={(value) => { requestId.current = null; setContact(value); }}
          evidence={evidence} onEvidence={(value) => { requestId.current = null; setEvidence(value); }}
          declared={declared} onDeclaration={(value) => { requestId.current = null; setDeclared(value); }}
          locating={locating} locationNotice={locationNotice}
          addressLookup={Boolean(config?.address_lookup)} onLocate={() => void run(captureLocation, true)}
          disabled={busy || recording} />
        {reviewError && <p className="error" role="alert">{reviewError}</p>}
        <div className="actions review-actions">
          <button className="primary" disabled={busy || recording || !ready || !declared}
                  onClick={() => void run(() => save(draft), true)}>Review and confirm</button>
        </div>
      </section>}
    </main>
  );
}

function Ward() {
  const [orders, setOrders] = useState<WardOrder[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [caseFilter, setCaseFilter] = useState("");
  const [selected, setSelected] = useState<{ report: Report; issue: string } | null>(null);

  async function refresh() {
    setBusy(true);
    setError("");
    try {
      const updated = await json<WardOrder[]>("/api/ward/orders");
      setOrders(updated);
      const preferred = updated.find((order) => order.case_id === selected?.report.id && order.issue === selected.issue)
        ?? teams.map((team) => updated.find((order) => order.team === team)).find(Boolean);
      if (preferred) {
        setSelected({ report: await json<Report>(`/api/cases/${preferred.case_id}`), issue: preferred.issue });
      } else {
        setSelected(null);
      }
    }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }

  useEffect(() => { void refresh(); }, []);

  async function update(order: WardOrder, status: Status) {
    setBusy(true);
    setError("");
    try {
      const saved = await json<Order>(`/api/ward/orders/${order.id}`, "PATCH", { status });
      setOrders((items) => items.map((item) => item.id === order.id ? { ...item, ...saved } : item));
      setSelected((value) => value?.report.id === order.case_id ? {
        ...value, report: { ...value.report, orders: value.report.orders.map((item) => item.id === saved.id ? saved : item) },
      } : value);
    } catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }

  async function openOrder(order: WardOrder) {
    setBusy(true);
    setError("");
    try { setSelected({ report: await json<Report>(`/api/cases/${order.case_id}`), issue: order.issue }); }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }

  const visible = caseFilter ? orders.filter((order) => order.case_id === caseFilter) : orders;
  return <main className="ward">
    <div className="ward-top">
      <div className="intro">
        <p className="section-label">Simulated ward operations</p>
        <h1>Ward dashboard</h1>
        <p className="intro-copy">Review simulated municipal complaints.</p>
      </div>
      <div className="count-grid" aria-label="Work order counts">
        {statuses.map((status) => <div className="card count" key={status}>
          <span>{status}</span><strong>{orders.filter((order) => order.status === status).length}</strong>
        </div>)}
      </div>
    </div>
    <div className="actions ward-actions">
      <button className="quiet" disabled={busy} onClick={() => void refresh()}>Refresh orders</button>
      {caseFilter && <button className="quiet" onClick={() => setCaseFilter("")}>Show all cases</button>}
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {busy && !orders.length && <p role="status">Loading work orders…</p>}
    {!busy && !orders.length && <p className="callout">No work orders yet. Submit a report from the resident screen to see it here.</p>}
    <div className="ward-grid">
      <div>
      {teams.map((team) => {
      const group = visible.filter((item) => item.team === team);
      return group.length ? <section className="ward-group" key={team}>
        <div className="team-heading"><h2>{team}</h2><span>{group.length} {group.length === 1 ? "order" : "orders"}</span></div>
        {group.map((order) => <div key={order.id} className={`card work-card${selected?.report.id === order.case_id && selected.issue === order.issue ? " active" : ""}`}>
          <div className="work-top">
            <button className="case-tag" disabled={busy} aria-label={`Filter case ${order.case_id.slice(0, 8)}`}
              onClick={() => { setCaseFilter(order.case_id); void openOrder(order); }}>{order.case_id.slice(0, 8)}</button>
            <select aria-label={`Status for order ${order.id}`} disabled={busy} value={order.status}
                    onChange={(event) => void update(order, event.target.value as Status)}>
              {statuses.map((status) => <option key={status}>{status}</option>)}
            </select>
          </div>
          <button className="work-title" disabled={busy} onClick={() => void openOrder(order)}>{order.details.title}</button>
          <p className="work-location">{locationLabel(order.gate, order.location)}</p>
        </div>)}
      </section> : null;
      })}
      </div>
      {selected ? <WardRecord report={selected.report} issue={selected.issue} />
        : orders.length > 0 ? <aside className="card section"><h2>Complaint details</h2>
          <p className="hint">Select a work order to view its municipal complaint record.</p></aside> : null}
    </div>
  </main>;
}

function App() {
  const ward = window.location.pathname === "/ward";
  const [mode, setMode] = useState<ResidentMode>("report");
  const [navLocked, setNavLocked] = useState(false);
  return <>
    <header><div className="header-inner">
      <div className="brand-group"><a href="/" className="brand"><span aria-hidden="true"><i className="mic-icon" /></span>One Call, One Case</a>
        <small>Resident portal</small></div>
      <nav aria-label="Views">
        {ward ? <><a href="/">Resident</a><a href="/ward" aria-current="page">Ward dashboard</a></> : <>
          <button type="button" aria-current={mode === "report" ? "page" : undefined}
            disabled={navLocked} onClick={() => setMode("report")}>Report issue</button>
          <button type="button" aria-current={mode === "track" ? "page" : undefined}
            disabled={navLocked} onClick={() => setMode("track")}>Track case</button>
          <a href="/ward">Ward updates</a>
        </>}
      </nav>
    </div></header>
    {ward ? <Ward /> : <Resident mode={mode} setMode={setMode} setNavLocked={setNavLocked} />}
    <footer><div className="footer-inner"><span>One Call, One Case</span>
      <span>Civic Services</span></div></footer>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
