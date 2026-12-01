"use client";

import { useState } from "react";
import { Card } from "@/components/Card";
import { type Meta, type Profile, type Resume, send, useApi } from "@/lib/api";
import { dayLabel, label } from "@/lib/format";

const ANSWER_FIELDS: [keyof Profile, string, string?][] = [
  ["first_name", "First name"],
  ["last_name", "Last name"],
  ["email", "Email"],
  ["phone", "Phone"],
  ["location", "City and state"],
  ["linkedin_url", "LinkedIn URL"],
  ["github_url", "GitHub URL"],
  ["website_url", "Website or portfolio"],
  ["current_company", "Current company"],
  ["school", "School"],
  ["degree", "Degree"],
  ["graduation_date", "Graduation date", "May 2027"],
  ["work_authorization", "Work authorization", "F-1 student, eligible for CPT/OPT"],
  ["earliest_start_date", "Earliest start date"],
  ["salary_expectation", "Salary expectation"],
];

export default function ProfilePage() {
  const [version, setVersion] = useState(0);
  const resume = useApi<Resume>("/api/resume", version);
  const saved = useApi<Profile>("/api/profile");
  const meta = useApi<Meta>("/api/meta");
  // `draft` holds unsaved edits; until the user changes something we show what was loaded.
  const [draft, setDraft] = useState<Profile | null>(null);
  const profile = draft ?? saved.data;
  const [message, setMessage] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  function set<K extends keyof Profile>(key: K, value: Profile[K]) {
    if (profile) setDraft({ ...profile, [key]: value });
    setMessage(null);
  }

  function toggle(key: "role_families" | "levels", value: string) {
    if (!profile) return;
    const list = profile[key];
    set(key, list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);
  }

  async function upload(file: File | undefined) {
    if (!file) return;
    setUploading(true);
    setMessage(null);
    try {
      const form = new FormData();
      form.append("file", file);
      await send("POST", "/api/resume", form);
      setVersion((v) => v + 1);
      setMessage("Resume read and saved.");
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setUploading(false);
    }
  }

  async function save() {
    if (!profile) return;
    try {
      await send("PUT", "/api/profile", profile);
      setMessage("Profile saved.");
    } catch (e) {
      setMessage((e as Error).message);
    }
  }

  const r = resume.data;
  return (
    <main>
      <header className="top">
        <h1>Profile</h1>
        <p>Your resume, what you are looking for, and the answers the extension fills in for you.</p>
      </header>
      {message && <p className="caution" role="status">{message}</p>}

      <div className="grid">
        <Card
          title="Resume"
          subtitle="PDF, up to 5 MB. The text is sent to the Claude API to be structured; the file stays in your local database."
        >
          <label className="button">
            {uploading ? "Reading your resume (about 15 seconds)…" : r ? "Replace resume" : "Upload resume"}
            <input type="file" accept="application/pdf" hidden disabled={uploading} onChange={(e) => upload(e.target.files?.[0])} />
          </label>
          {r && (
            <div className="resume">
              <p>
                <strong>{r.filename}</strong> · uploaded {dayLabel(r.uploaded_at)} ·{" "}
                {label(r.profile.level)} · about {r.years_experience} years of experience
              </p>
              <p className="summary">{r.profile.headline}</p>
              <ul className="notes">
                {r.profile.experience.map((e) => (
                  <li key={e.company + e.title}>
                    {e.title}, {e.company} {e.dates && <span className="sub-inline">({e.dates})</span>}
                  </li>
                ))}
              </ul>
              <p className="skill-row">
                {r.skills.map((s) => (
                  <span key={s} className="chip">
                    {s}
                  </span>
                ))}
              </p>
            </div>
          )}
        </Card>

        <Card title="What you are looking for" subtitle="These filter your matches. Leave a group empty to allow anything.">
          {profile && (
            <div className="form">
              <fieldset>
                <legend>Roles</legend>
                <div className="checks">
                  {meta.data?.role_families.map((f) => (
                    <label key={f.role_family}>
                      <input type="checkbox" checked={profile.role_families.includes(f.role_family)} onChange={() => toggle("role_families", f.role_family)} />
                      {label(f.role_family)}
                    </label>
                  ))}
                </div>
              </fieldset>
              <fieldset>
                <legend>Levels</legend>
                <div className="checks">
                  {meta.data?.levels.filter((l) => l !== "new_grad_friendly").map((l) => (
                    <label key={l}>
                      <input type="checkbox" checked={profile.levels.includes(l)} onChange={() => toggle("levels", l)} />
                      {label(l)}
                    </label>
                  ))}
                </div>
              </fieldset>
              <label className="field">
                Countries (two-letter codes, separated by commas)
                <input
                  value={profile.countries.join(", ")}
                  onChange={(e) => set("countries", e.target.value.split(",").map((c) => c.trim().toUpperCase()).filter(Boolean))}
                />
              </label>
              <label className="check">
                <input type="checkbox" checked={profile.needs_sponsorship} onChange={(e) => set("needs_sponsorship", e.target.checked)} />
                I need visa sponsorship (hide jobs that say they do not sponsor)
              </label>
              <label className="check">
                <input type="checkbox" checked={profile.remote_only} onChange={(e) => set("remote_only", e.target.checked)} />
                Remote jobs only
              </label>
            </div>
          )}
        </Card>

        <Card title="Standard answers" subtitle="The browser extension uses these to fill application forms. They never leave your computer except into the form you are filling.">
          {profile && (
            <div className="form two">
              {ANSWER_FIELDS.map(([key, name, hint]) => (
                <label className="field" key={key}>
                  {name}
                  <input value={profile[key] as string} placeholder={hint} onChange={(e) => set(key, e.target.value as never)} />
                </label>
              ))}
              <label className="field">
                Legally authorized to work in the country?
                <select value={profile.authorized_to_work} onChange={(e) => set("authorized_to_work", e.target.value as Profile["authorized_to_work"])}>
                  <option value="">Do not fill</option>
                  <option value="yes">Yes</option>
                  <option value="no">No</option>
                </select>
              </label>
            </div>
          )}
          <p>
            <button type="button" className="button" onClick={save}>
              Save profile
            </button>
          </p>
        </Card>
      </div>
    </main>
  );
}
