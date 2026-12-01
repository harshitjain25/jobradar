// Service worker: the only part of the extension that talks to the local JobRadar API.
// Content scripts run inside the job board's page and are bound by that page's rules, so they
// ask this worker to make the requests instead.

const DEFAULT_API = "http://localhost:8000";

async function apiUrl() {
  const { apiBase } = await chrome.storage.local.get("apiBase");
  return apiBase || DEFAULT_API;
}

async function getJson(path, options) {
  const res = await fetch((await apiUrl()) + path, options);
  if (!res.ok) throw new Error(`JobRadar API answered ${res.status}`);
  return res.json();
}

async function resumeAsDataUrl() {
  const res = await fetch((await apiUrl()) + "/api/resume/file");
  if (!res.ok) return null;
  const blob = await res.blob();
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return `data:application/pdf;base64,${btoa(binary)}`;
}

const handlers = {
  lookup: ({ url }) => getJson(`/api/extension/lookup?url=${encodeURIComponent(url)}`),
  resume: () => resumeAsDataUrl(),
  applied: ({ jobKey }) =>
    getJson("/api/extension/applied", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_key: jobKey }),
    }),
  health: () => getJson("/health"),
};

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  const handler = handlers[message.type];
  if (!handler) return false;
  handler(message)
    .then((data) => sendResponse({ ok: true, data }))
    .catch((error) => sendResponse({ ok: false, error: String(error.message || error) }));
  return true; // keep the channel open for the async answer
});
