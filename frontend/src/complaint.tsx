import { useState } from "react";

export type Category = { key: string; name: string; team: string; id: number | null };
export type Status = "Reported" | "In progress" | "Resolved";
export type Location = {
  city: string; ward: string; locality: string; street: string; landmark: string; pin: string;
  latitude: number | null; longitude: number | null;
  address_from_lookup: boolean; address_attribution: string;
};
export type Complainant = { full_name: string; mobile: string; email: string };
export type Details = { title: string; description: string; duration: string; impact: string; requested_action: string };
export type Draft = { gate: number | null; issues: string[]; location: Location; details: Record<string, Details> };
export type Attachment = { id: number; name: string; media_type: string };
export type Evidence = Omit<Attachment, "id"> & { data: string };
export type Order = {
  id: number; case_id: string; issue: string; label: string; team: string;
  status: Status; categoryId: number | null; details: Details;
};
export type WardOrder = Order & { gate: number | null; location: Partial<Location> };
export type Report = {
  id: string; gate: number | null; location: Partial<Location>; orders: Order[]; created_at: string;
  complainant?: Complainant; declaration?: boolean; evidence: Attachment[];
};

export const emptyContact: Complainant = { full_name: "", mobile: "", email: "" };
const emptyLocation: Location = {
  city: "", ward: "", locality: "", street: "", landmark: "", pin: "", latitude: null, longitude: null,
  address_from_lookup: false, address_attribution: "",
};
const emptyDetails: Details = { title: "", description: "", duration: "", impact: "", requested_action: "" };
const evidenceTypes = ["image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm"];
const MAX_ATTACHMENT = 6 * 1024 * 1024;
const MAX_TOTAL = 10 * 1024 * 1024;
const locationFields = [
  ["city", "City", 120], ["ward", "Ward number", 40], ["locality", "Locality", 120],
  ["street", "Street name", 180], ["landmark", "Nearby landmark", 180], ["pin", "PIN code", 6],
] as const;
const detailFields = [
  ["title", "Complaint title", 180], ["duration", "Duration of the issue", 100],
  ["description", "Description of the issue", 400], ["impact", "Impact on residents", 400],
  ["requested_action", "Requested action", 400],
] as const;

export function freshDraft(): Draft {
  return { gate: null, issues: [], location: { ...emptyLocation }, details: {} };
}

export function locationReady(draft: Draft) {
  const site = draft.location;
  return Boolean(site.street.trim() || (draft.gate && site.landmark.trim())
    || (site.latitude !== null && site.longitude !== null));
}

export function locationLabel(gate: number | null, site: Partial<Location>) {
  return [site.landmark, gate ? `Gate ${gate}` : "", site.street, site.locality, site.city]
    .filter(Boolean).join(" · ")
    || (site.latitude != null && site.longitude != null ? `${site.latitude}, ${site.longitude}` : "Location pending");
}

export function dateLabel(value: string) {
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" })
    .format(new Date(value.replace(" ", "T") + "Z"));
}

type FieldProps = {
  label: string; value: string | number; onChange: (value: string) => void;
  type?: string; maxLength?: number; min?: number; max?: number;
};

function Field({ label, value, onChange, type = "text", maxLength, min, max }: FieldProps) {
  return <label className="field">
    <span>{label}</span>
    <input type={type} value={value} maxLength={maxLength} min={min} max={max}
      step={type === "number" ? "any" : undefined} onChange={(event) => onChange(event.target.value)} />
  </label>;
}

type EditorProps = {
  draft: Draft; onDraft: (draft: Draft) => void; categories: Category[];
  contact: Complainant; onContact: (contact: Complainant) => void;
  evidence: Evidence[]; onEvidence: (evidence: Evidence[]) => void;
  declared: boolean; onDeclaration: (declared: boolean) => void; disabled: boolean;
  locating: boolean; locationNotice: string; onLocate: () => void; addressLookup: boolean;
};

function readFile(file: File): Promise<Evidence> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("The selected file couldn’t be read."));
    reader.onload = () => resolve({
      name: file.name, media_type: file.type, data: String(reader.result).split(",")[1],
    });
    reader.readAsDataURL(file);
  });
}

export function ComplaintEditor(props: EditorProps) {
  const { draft, categories, contact, evidence, declared, disabled } = props;
  const [category, setCategory] = useState("");
  const [evidenceError, setEvidenceError] = useState("");
  const [reading, setReading] = useState(false);
  const options = categories.filter((item) => !draft.issues.includes(item.key));

  function changeDetail(key: string, field: keyof Details, value: string) {
    props.onDraft({ ...draft, details: {
      ...draft.details, [key]: { ...emptyDetails, ...draft.details[key], [field]: value },
    } });
  }

  async function addFiles(files: File[]) {
    setEvidenceError("");
    if (!files.length) return;
    if (evidence.length + files.length > 4 || files.some((file) =>
      !evidenceTypes.includes(file.type) || file.size > MAX_ATTACHMENT || !file.size)) {
      setEvidenceError("Choose up to four JPG, PNG, WebP, MP4 or WebM files, up to 6 MB each.");
      return;
    }
    setReading(true);
    try {
      const all = [...evidence, ...await Promise.all(files.map(readFile))];
      if (all.reduce((size, item) => size + Math.ceil(item.data.length * .75), 0) > MAX_TOTAL) {
        throw new Error("Keep attachments under 10 MB in total.");
      }
      props.onEvidence(all);
    } catch (err) {
      setEvidenceError(err instanceof Error ? err.message : "Couldn’t open the attachment.");
    } finally {
      setReading(false);
    }
  }

  return <fieldset className="editor" disabled={disabled}>
    <div className="editor-group">
      <h3>Complainant</h3>
      <p className="hint">Optional for this simulated ward. Use sample contact details.</p>
      <div className="field-grid">
        <Field label="Full name" value={contact.full_name} maxLength={120}
          onChange={(value) => props.onContact({ ...contact, full_name: value })} />
        <Field label="Mobile number" type="tel" value={contact.mobile} maxLength={14}
          onChange={(value) => props.onContact({ ...contact, mobile: value })} />
        <Field label="Email address" type="email" value={contact.email} maxLength={254}
          onChange={(value) => props.onContact({ ...contact, email: value })} />
      </div>
    </div>
    <div className="editor-group">
      <h3>Location</h3>
      <div className="location-capture">
        <div>
          <strong>Are you at the issue location now?</strong>
          <p className="hint">Use your device’s location here, or enter the affected lane below.</p>
          {props.addressLookup && <p className="hint">Coordinates are sent to Geoapify to suggest address fields.</p>}
        </div>
        <button type="button" className="secondary" onClick={props.onLocate}>
          {props.locating ? "Getting location…" : "Use my current location"}
        </button>
      </div>
      {props.locationNotice && <p className="hint location-notice" role="status">{props.locationNotice}</p>}
      <div className="field-grid">
        {locationFields.map(([key, label, maxLength]) => <Field key={key} label={label}
          value={draft.location[key]} maxLength={maxLength}
          onChange={(value) => props.onDraft({ ...draft, location: { ...draft.location, [key]: value } })} />)}
        <Field label="Gate number" type="number" min={1} max={999} value={draft.gate ?? ""}
          onChange={(value) => props.onDraft({ ...draft, gate: value ? Number(value) : null })} />
        {(["latitude", "longitude"] as const).map((key) => <Field key={key}
          label={key === "latitude" ? "GPS latitude" : "GPS longitude"} type="number"
          min={key === "latitude" ? -90 : -180} max={key === "latitude" ? 90 : 180}
          value={draft.location[key] ?? ""}
          onChange={(value) => props.onDraft({ ...draft, location: { ...draft.location, [key]: value ? Number(value) : null } })} />)}
      </div>
      <LocationAttribution location={draft.location} />
    </div>
    <div className="editor-group">
      <h3>Issue details</h3>
      <div className="add-issue">
        <label className="field"><span>Complaint category</span>
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">Choose a category</option>
            {options.map((item) => <option key={item.key} value={item.key}>{item.name}</option>)}
          </select>
        </label>
        <button type="button" className="secondary" disabled={!category} onClick={() => {
          const item = options.find((option) => option.key === category);
          if (!item) return;
          props.onDraft({ ...draft, issues: [...draft.issues, item.key], details: {
            ...draft.details, [item.key]: { ...emptyDetails, title: item.name },
          } });
          setCategory("");
        }}>Add issue</button>
      </div>
      {draft.issues.map((key) => {
        const item = categories.find((option) => option.key === key);
        const details = draft.details[key] ?? { ...emptyDetails, title: item?.name ?? key };
        return <details className="issue-editor" key={key} open={draft.issues.length === 1}>
          <summary>{item?.name ?? key} <small>{item?.team}</small></summary>
          <div className="field-grid">
            {detailFields.map(([field, label, maxLength]) => field === "title" || field === "duration"
              ? <Field key={field} label={label} value={details[field]} maxLength={maxLength}
                onChange={(value) => changeDetail(key, field, value)} />
              : <label className="field span-full" key={field}><span>{label}</span>
                <textarea rows={2} value={details[field]} maxLength={maxLength}
                  onChange={(event) => changeDetail(key, field, event.target.value)} />
              </label>)}
          </div>
          <button type="button" className="quiet remove" onClick={() => {
            const remaining = { ...draft.details };
            delete remaining[key];
            props.onDraft({ ...draft, issues: draft.issues.filter((issue) => issue !== key), details: remaining });
          }}>Remove issue</button>
        </details>;
      })}
    </div>
    <div className="editor-group">
      <h3>Supporting evidence</h3>
      <label className="dropzone">
        <input type="file" accept={evidenceTypes.join(",")} multiple disabled={reading}
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            event.currentTarget.value = "";
            void addFiles(files);
          }} />
        <strong>Attach photos or video (optional)</strong>
        <small>JPG, PNG, WebP, MP4 or WebM · Up to 6 MB each</small>
      </label>
      {evidenceError && <p className="error" role="alert">{evidenceError}</p>}
      {reading && <p className="hint" role="status">Loading attachments…</p>}
      {evidence.length > 0 && <ul className="evidence-list">{evidence.map((item, index) => <li key={`${index}-${item.name}`}>
        {item.name} <button type="button" className="quiet" onClick={() =>
          props.onEvidence(evidence.filter((_, position) => position !== index))}>Remove</button>
      </li>)}</ul>}
    </div>
    <div className="editor-group declaration">
      <h3>Declaration</h3>
      <label className="check"><input type="checkbox" checked={declared}
        onChange={(event) => props.onDeclaration(event.target.checked)} />
        I confirm that this information is accurate to the best of my knowledge.
      </label>
    </div>
  </fieldset>;
}

function Fields({ values }: { values: [string, string | number | null | undefined][] }) {
  return <dl className="record-fields">{values.map(([label, value]) => <div key={label}>
    <dt>{label}</dt><dd>{value == null || value === "" ? "—" : value}</dd>
  </div>)}</dl>;
}

function LocationAttribution({ location }: { location: Partial<Location> }) {
  if (!location.address_from_lookup) return null;
  return <p className="hint">Address lookup by <a href="https://www.geoapify.com/">Geoapify</a>
    {location.address_attribution ? ` · ${location.address_attribution}` : ""}</p>;
}

export function WardRecord({ report, issue }: { report: Report; issue: string }) {
  const order = report.orders.find((item) => item.issue === issue);
  if (!order) return null;
  return <article className="card ward-record">
    <div className="record-header">
      <div className="record-meta"><span className="case-tag">{report.id.slice(0, 8)}</span>
        <span>Logged {dateLabel(report.created_at)}</span>
        <span className={`status ${order.status.toLowerCase().replace(" ", "-")}`}>{order.status}</span>
      </div>
      <h2>{order.details.title}</h2>
    </div>
    <div className="record-body">
      <section className="record-group">
        <h3>Classification</h3>
        <Fields values={[["Complaint category", order.label], ["Swachhata category ID", order.categoryId ?? "Local ward category"],
          ["Assigned team", order.team]]} />
      </section>
      <section className="record-group">
        <h3>Complainant</h3>
        <Fields values={[["Full name", report.complainant?.full_name], ["Mobile number", report.complainant?.mobile],
          ["Email address", report.complainant?.email]]} />
      </section>
      <section className="record-group">
        <h3>Location</h3>
        <Fields values={[...locationFields.map(([key, label]): [string, string | undefined] => [label, report.location[key]]),
          ["Gate number", report.gate], ["GPS latitude", report.location.latitude], ["GPS longitude", report.location.longitude]]} />
        <LocationAttribution location={report.location} />
      </section>
      <section className="record-group record-issue">
        <h3>Issue details</h3>
        <Fields values={[["Description", order.details.description], ["Duration", order.details.duration],
          ["Impact on residents", order.details.impact], ["Requested action", order.details.requested_action]]} />
      </section>
      <section className="record-group">
        <h3>Evidence &amp; declaration</h3>
        {report.evidence.length ? <ul className="evidence-grid">{report.evidence.map((item) => {
          const path = `/api/cases/${report.id}/evidence/${item.id}`;
          return <li key={item.id}><a href={path} download>
            {item.media_type.startsWith("image/") && <img src={path} alt="" loading="lazy" />}
            <span>{item.name}</span>
          </a></li>;
        })}</ul> : <p className="hint">No attachments.</p>}
        <p className="declaration-note">{report.declaration ? "Resident declaration confirmed." : "No declaration on file."}</p>
      </section>
    </div>
  </article>;
}
