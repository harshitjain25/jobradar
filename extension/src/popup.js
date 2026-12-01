const status = document.getElementById("status");
const input = document.getElementById("api");

function check() {
  chrome.runtime.sendMessage({ type: "health" }, (answer) => {
    status.textContent = answer && answer.ok ? "Connected to JobRadar." : "Cannot reach JobRadar. Start it with `make api`.";
  });
}

chrome.storage.local.get("apiBase").then(({ apiBase }) => {
  input.value = apiBase || "";
  check();
});

document.getElementById("save").addEventListener("click", async () => {
  const value = input.value.trim().replace(/\/+$/, "");
  // Only a local address is accepted: your profile and resume must not be sent anywhere else.
  if (value && !/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(value)) {
    status.textContent = "Use a local address such as http://localhost:8000.";
    return;
  }
  await chrome.storage.local.set({ apiBase: value });
  check();
});
