// Runs on Greenhouse, Lever and Ashby application pages.
// Shows a small panel with one button, "Fill this form". It fills fields from your JobRadar
// profile and package, highlights what it filled, and stops. You click Submit yourself.
(function () {
  "use strict";
  const { fillForm, isSubmitControl } = window.JobRadarFill;
  let context = null; // what the API told us about this page
  let reported = false;

  function ask(message) {
    return new Promise((resolve) => chrome.runtime.sendMessage(message, resolve));
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text; // textContent only: page and API text is never parsed as HTML
    return node;
  }

  const panel = el("div", "jobradar-panel");
  const title = el("strong", null, "JobRadar");
  const status = el("p", "jobradar-status", "Checking this page…");
  const button = el("button", "jobradar-button", "Fill this form");
  const list = el("ul", "jobradar-list");
  const footer = el("p", "jobradar-footer", "JobRadar never submits. Review every field, then click Submit yourself.");
  button.type = "button";
  button.disabled = true;
  panel.append(title, status, button, list, footer);

  async function dataUrlToFile(dataUrl, filename) {
    const blob = await (await fetch(dataUrl)).blob();
    return new File([blob], filename, { type: "application/pdf" });
  }

  async function load() {
    const answer = await ask({ type: "lookup", url: location.href });
    if (!answer || !answer.ok) {
      status.textContent = "Cannot reach JobRadar. Start it with `make api`.";
      return;
    }
    context = answer.data;
    button.disabled = false;
    if (!context.job) {
      status.textContent = "This job is not in your JobRadar data. Your contact details can still be filled.";
    } else if (!context.application || !context.application.package) {
      status.textContent = `${context.job.title}: no tailored package yet. Contact details and resume will be filled.`;
    } else {
      const flagged = context.application.package.grounding.flagged;
      status.textContent = flagged
        ? `${context.job.title}: package ready, ${flagged} passage(s) flagged. Review them in JobRadar first.`
        : `${context.job.title}: package ready.`;
    }
  }

  async function fill() {
    button.disabled = true;
    let resumeFile = null;
    if (context.resume) {
      const file = await ask({ type: "resume" });
      if (file && file.ok && file.data) resumeFile = await dataUrlToFile(file.data, context.resume.filename);
    }
    const report = fillForm(document, {
      profile: context.profile,
      package: context.application ? context.application.package : null,
      resumeFile,
    });
    list.replaceChildren();
    for (const item of report.filled) list.append(el("li", "ok", `Filled: ${item}`));
    for (const item of report.needsYou) list.append(el("li", "todo", `Needs you: ${item}`));
    status.textContent = `Filled ${report.filled.length} field(s). ${report.needsYou.length} required field(s) are left for you.`;
    button.disabled = false;
    button.textContent = "Fill again";
  }

  button.addEventListener("click", fill);

  // Record the application only when a real person clicks the submit button.
  // event.isTrusted is false for clicks made by scripts, so nothing automated can trigger it.
  document.addEventListener(
    "click",
    (event) => {
      if (!event.isTrusted || reported || !context || !context.job) return;
      if (panel.contains(event.target) || !isSubmitControl(event.target)) return;
      reported = true;
      ask({ type: "applied", jobKey: context.job.job_key });
    },
    true,
  );

  function looksLikeApplication() {
    return document.querySelector("input[type=file], input[type=email], form textarea") !== null;
  }

  function mount() {
    if (panel.isConnected || !looksLikeApplication()) return;
    document.body.append(panel);
    load();
  }

  mount();
  // Ashby and the new Greenhouse boards render the form after the page loads.
  new MutationObserver(mount).observe(document.documentElement, { childList: true, subtree: true });
})();
