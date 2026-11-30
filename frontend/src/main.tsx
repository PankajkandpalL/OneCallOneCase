import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const issues = {
  garbage: { label: "Uncollected garbage", team: "Sanitation" },
  drain: { label: "Blocked drain", team: "Drainage" },
  streetlight: { label: "Broken streetlight", team: "Street Lighting" },
};
const issueKeys = Object.keys(issues) as Issue[];
const statuses = ["Reported", "In progress", "Resolved"] as const;
const sample = "Shiv Public School ke peeche kachra pada hai, naali band hai, aur streetlight nahi jal rahi.";

type Issue = keyof typeof issues;
type Status = (typeof statuses)[number];
type Draft = { gate: 2 | 3 | null; issues: Issue[] };
type Order = { id: number; case_id: string; issue: Issue; label: string; team: string; status: Status };
type WardOrder = Order & { gate: 2 | 3 };
type Report = { id: string; gate: 2 | 3; orders: Order[] };
type Interpretation = { draft: Draft; confirm: boolean; message: string };
type Config = { voice_input: boolean; voice_output: boolean };

function freshDraft(): Draft {
  return { gate: null, issues: [] };
}

async function request(path: string, options?: RequestInit) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "The request failed. Try again.");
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

function location(gate: number) {
  return `Shiv Public School · Gate ${gate} lane`;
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
  async function play(path: string, draft?: Draft) {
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

function Resident() {
  const [mode, setMode] = useState<"report" | "track">("report");
  const [config, setConfig] = useState<Config | null>(null);
  const [draft, setDraft] = useState<Draft>(freshDraft);
  const [text, setText] = useState("");
  const [reply, setReply] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [otherCases, setOtherCases] = useState<Report[]>([]);
  const [saved, setSaved] = useState(readSaved);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const clipLimit = useRef<number | undefined>(undefined);
  const requestId = useRef<string | null>(null);
  const audio = useAudio();

  useEffect(() => {
    json<Config>("/api/config").then(setConfig).catch((err) => setError(message(err)));
    return () => {
      window.clearTimeout(clipLimit.current);
      recorder.current?.stream.getTracks().forEach((track) => track.stop());
    };
  }, []);

  async function run(action: () => Promise<void>) {
    setError("");
    setBusy(true);
    try { await action(); } catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }

  function updateDraft(value: Draft) {
    requestId.current = null;
    setDraft(value);
    setReply("");
  }

  async function save(value: Draft) {
    requestId.current ??= crypto.randomUUID();
    const created = await json<Report>("/api/cases", "POST", { ...value, id: requestId.current });
    const ids = [...new Set([created.id, ...saved])];
    try { localStorage.setItem("one-call-cases", JSON.stringify(ids)); } catch { /* Session still holds the ID. */ }
    setSaved(ids);
    updateDraft(freshDraft());
    setText("");
    setReport(created);
    setMode("track");
  }

  async function applyTurn() {
    const turn = await json<Interpretation>("/api/interpret", "POST", { transcript: text.trim(), draft });
    if (turn.confirm) {
      await save(turn.draft);
      return;
    }
    if (JSON.stringify(turn.draft) !== JSON.stringify(draft)) updateDraft(turn.draft);
    setReply(turn.message);
    setText("");
  }

  async function lookup() {
    setReport(null);
    setOtherCases([]);
    const found = await Promise.all(saved.map(async (id) => {
      const response = await fetch(`/api/cases/${encodeURIComponent(id)}`);
      if (response.status === 404) return null;
      if (!response.ok) throw new Error("Could not load your reports.");
      return await response.json() as Report;
    }));
    const reports = found.filter((item): item is Report => item !== null);
    const gate = /(?:gate|गेट)\s*(2|3|२|३|two|three|दो|तीन|do|teen)\b|(?:गेट)\s*(दो|तीन|२|३)/i.exec(text);
    const gateToken = gate?.[1] ?? gate?.[2];
    const selectedGate = gateToken && /2|२|two|दो|^do$/i.test(gateToken) ? 2 : gateToken ? 3 : null;
    const matches = selectedGate ? reports.filter((item) => item.gate === selectedGate) : reports;
    if (!matches.length) throw new Error("No matching reports are saved in this browser.");
    if (matches.length === 1) setReport(matches[0]);
    else setOtherCases(matches);
  }

  function switchMode(next: typeof mode) {
    audio.stop();
    setMode(next);
    setText("");
    setError("");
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

  return (
    <main>
      <div className="intro">
        <p className="section-label">Resident services</p>
        <h1>One report.<br />Every issue tracked.</h1>
        <p className="intro-copy">Report problems on the same street together and follow their progress in one place.</p>
      </div>
      <section className="card resident-card" aria-label="Resident services">
        <div className="tabs">
          <button className={mode === "report" ? "selected" : ""} disabled={busy || recording}
                  aria-pressed={mode === "report"} onClick={() => switchMode("report")}>Report a problem</button>
          <button className={mode === "track" ? "selected" : ""} disabled={busy || recording}
                  aria-pressed={mode === "track"} onClick={() => switchMode("track")}>Check my report</button>
        </div>
        <form className="entry" onSubmit={(event) => {
          event.preventDefault();
          void run(mode === "report" ? applyTurn : lookup);
        }}>
          <label htmlFor="transcript">{mode === "report" ? "What needs attention?" : "Which report are you looking for?"}</label>
          <textarea id="transcript" rows={3} maxLength={1200} value={text}
                    onChange={(event) => setText(event.target.value)}
                    placeholder={mode === "report" ? "Describe the issue and a nearby landmark" : "School wali gali mein kya theek hua?"} />
          <div className="actions">
            <button className="primary" disabled={busy || recording || (mode === "report" && !text.trim())}>
              {mode === "report" ? "Apply to report" : "Find my report"}
            </button>
            <button type="button" className="secondary" disabled={busy || !config?.voice_input}
                    onClick={() => recording ? recorder.current?.stop() : void run(startRecording)}>
              {recording ? "Stop recording" : "Speak"}
            </button>
            {mode === "report" && <button type="button" className="quiet" disabled={busy || recording}
              onClick={() => setText(sample)}>Try a sample</button>}
          </div>
          {config && !config.voice_input && <p className="hint">ElevenLabs key not set. Type your report to continue.</p>}
          {recording && <p role="status" className="hint">Listening. Stop when you finish speaking.</p>}
          {busy && <p role="status" className="hint">Working…</p>}
          {error && <p className="error" role="alert">{error}</p>}
        </form>
        {mode === "report" && <section className="section" aria-label="Review report">
          <h2>Review your report</h2>
          {reply && <p className="callout" role="status">{reply}</p>}
          <label htmlFor="gate">Location</label>
          <select id="gate" value={draft.gate ?? ""} disabled={busy || recording}
                  onChange={(event) => updateDraft({ ...draft, gate: event.target.value ? Number(event.target.value) as Draft["gate"] : null })}>
            <option value="">Choose a gate</option>
            {[2, 3].map((gate) => <option key={gate} value={gate}>{location(gate)}</option>)}
          </select>
          <fieldset disabled={busy || recording}>
            <legend>Issues to report</legend>
            {issueKeys.map((issue) => <label className="check" key={issue}>
              <input type="checkbox" checked={draft.issues.includes(issue)}
                     onChange={(event) => updateDraft({
                       ...draft,
                       issues: event.target.checked ? [...draft.issues, issue] : draft.issues.filter((item) => item !== issue),
                     })} />
              {issues[issue].label}
            </label>)}
          </fieldset>
          <div className="actions">
            <button className="primary" disabled={busy || recording || !draft.gate || !draft.issues.length}
                    onClick={() => void run(() => save(draft))}>Confirm and submit</button>
            {config?.voice_output && <button className="secondary" disabled={busy || recording || !draft.issues.length}
              onClick={() => void run(() => audio.play("/api/voice/review", draft))}>Listen to summary</button>}
          </div>
        </section>}
        {mode === "track" && otherCases.length > 0 && <section className="section">
          <h2>Choose a saved report</h2>
          {otherCases.map((item) => <button className="case-button" key={item.id}
            onClick={() => { setReport(item); setOtherCases([]); }}>{location(item.gate)} · {item.id.slice(0, 8)}</button>)}
        </section>}
        {mode === "track" && report && <section className="section">
          <h2>{location(report.gate)}</h2>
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
    </main>
  );
}

function Ward() {
  const [orders, setOrders] = useState<WardOrder[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [caseFilter, setCaseFilter] = useState("");

  async function refresh() {
    setBusy(true);
    setError("");
    try { setOrders(await json<WardOrder[]>("/api/ward/orders")); }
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
    } catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }

  const visible = caseFilter ? orders.filter((order) => order.case_id === caseFilter) : orders;
  return <main className="ward">
    <div className="intro">
      <p className="section-label">Simulated ward operations</p>
      <h1>Ward dashboard</h1>
      <p className="intro-copy">Review incoming work orders and update what residents hear when they check their report.</p>
      <div className="actions">
        <button className="secondary" disabled={busy} onClick={() => void refresh()}>Refresh orders</button>
        {caseFilter && <button className="secondary" onClick={() => setCaseFilter("")}>Show all cases</button>}
      </div>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {busy && !orders.length && <p role="status">Loading work orders…</p>}
    {!busy && !orders.length && <p className="callout">No work orders yet. Submit a report from the resident screen to see it here.</p>}
    {issueKeys.map((issue) => {
      const group = visible.filter((item) => item.issue === issue);
      return group.length ? <section className="card section ward-group" key={issue}>
        <h2>{issues[issue].team}</h2>
        {group.map((order) => <div className="order" key={order.id}>
          <div>
            <strong>{order.label}</strong>
            <small>{location(order.gate)}</small>
            <button className="quiet" onClick={() => setCaseFilter(order.case_id)}>Case {order.case_id.slice(0, 8)}</button>
          </div>
          <select aria-label={`Status for order ${order.id}`} disabled={busy} value={order.status}
                  onChange={(event) => void update(order, event.target.value as Status)}>
            {statuses.map((status) => <option key={status}>{status}</option>)}
          </select>
        </div>)}
      </section> : null;
    })}
  </main>;
}

function App() {
  const ward = window.location.pathname === "/ward";
  return <>
    <header><div className="header-inner">
      <a href="/" className="brand"><span aria-hidden="true">OC</span>One Call, One Case</a>
      <nav aria-label="Views">
        <a href="/" aria-current={ward ? undefined : "page"}>Resident</a>
        <a href="/ward" aria-current={ward ? "page" : undefined}>Ward dashboard</a>
      </nav>
    </div></header>
    {ward ? <Ward /> : <Resident />}
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
