// The form-filling logic, kept free of any Chrome API so it can be unit-tested with jsdom.
//
// Rules this file must never break:
//   1. It never submits a form and never clicks a submit button.
//   2. It never overwrites something the user already typed.
//   3. It never touches demographic questions (gender, race, veteran, disability, age).
//   4. It fills only what it recognises with confidence; everything else is left for the user.
(function (root) {
  "use strict";

  // Which profile value answers which field. Checked in order; first match wins.
  const TEXT_RULES = [
    ["first_name", /first.?name|given.?name/],
    ["last_name", /last.?name|family.?name|surname/],
    ["email", /e-?mail/],
    ["phone", /phone|mobile/],
    ["linkedin_url", /linkedin/],
    ["github_url", /github/],
    ["website_url", /website|portfolio|personal (site|url)|other (url|link)/],
    ["current_company", /current (company|employer)|^(company|employer)( name)?$|^org$/],
    ["school", /school|university|college/],
    ["degree", /degree/],
    ["graduation_date", /graduat/],
    ["earliest_start_date", /start date|when can you start|earliest .*start|available to start/],
    ["salary_expectation", /salary|compensation|pay expectation/],
    ["work_authorization", /work authori[sz]ation|visa status|immigration status/],
    ["location", /^(current )?location|^city|where are you (based|located)|current city/],
    ["full_name", /^(full |legal |your )?name$|full.?name|legal.?name/],
  ];

  // Yes/no questions answered from the profile.
  const CHOICE_RULES = [
    ["sponsorship", /sponsor/],
    ["authorized", /authori[sz]ed to work|legally (authori[sz]ed|eligible|permitted)|eligible to work|right to work/],
  ];

  const NEVER_FILL =
    /gender|race|ethnic|hispanic|latino|veteran|disab|sexual|orientation|pronoun|date of birth|birthday|\bage\b|religio|marital|criminal|convict/;

  const QUESTION_RULES = [
    // [which answer, pattern on the field's label]
    [0, /why (are|do) you (interested|want)|why (this|our) (role|company|position|team)|what interests you|why .* (apply|join)/],
    [1, /project .*proud|proud of|describe a project|tell us about a project|most (challenging|interesting) project/],
  ];

  function norm(text) {
    return (text || "").replace(/[*✱]/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
  }

  /** The human-readable question for a form control, from wherever the page put it. */
  function labelOf(el) {
    const doc = el.ownerDocument;
    const parts = [];
    if (el.getAttribute("aria-label")) parts.push(el.getAttribute("aria-label"));
    const labelledBy = el.getAttribute("aria-labelledby");
    if (labelledBy) {
      for (const id of labelledBy.split(/\s+/)) {
        const ref = doc.getElementById(id);
        if (ref) parts.push(ref.textContent);
      }
    }
    if (el.id) {
      for (const label of doc.querySelectorAll("label")) {
        if (label.htmlFor === el.id) parts.push(label.textContent);
      }
    }
    const wrapping = el.closest("label");
    if (wrapping) parts.push(wrapping.textContent);
    if (parts.length === 0) {
      // Lever and some Ashby forms: the question is a sibling element inside a shared wrapper.
      const wrapper = el.closest(".application-question, .field, [class*='fieldEntry'], li, fieldset");
      const title = wrapper && wrapper.querySelector(".application-label, .text, legend, label, [class*='label']");
      if (title) parts.push(title.textContent);
    }
    if (parts.length === 0 && el.placeholder) parts.push(el.placeholder);
    return norm(parts.join(" "));
  }

  /** The question for a group of radio buttons (the legend or the wrapper's title). */
  function groupLabelOf(el) {
    const fieldset = el.closest("fieldset");
    const legend = fieldset && fieldset.querySelector("legend");
    if (legend) return norm(legend.textContent);
    const wrapper = el.closest(".application-question, .field, [class*='fieldEntry'], li");
    const title = wrapper && wrapper.querySelector(".application-label, .text, [class*='label']");
    return norm(title ? title.textContent : "");
  }

  function hints(el) {
    return norm([el.name, el.id, el.getAttribute("autocomplete")].filter(Boolean).join(" ").replace(/[_\-[\].]/g, " "));
  }

  function isUsable(el) {
    if (el.disabled || el.readOnly) return false;
    if (el.type === "hidden" || el.type === "password") return false;
    if (el.getAttribute("aria-hidden") === "true") return false;
    return true;
  }

  function classifyText(el) {
    const label = labelOf(el);
    const hint = hints(el);
    if (NEVER_FILL.test(label) || NEVER_FILL.test(hint)) return null;
    if (el.type === "email") return "email";
    if (el.type === "tel") return "phone";
    for (const [key, pattern] of TEXT_RULES) {
      if (pattern.test(label)) return key;
    }
    for (const [key, pattern] of TEXT_RULES) {
      if (key !== "full_name" && key !== "location" && pattern.test(hint)) return key;
    }
    if (/^name$/.test(hint)) return "full_name";
    return null;
  }

  function classifyChoice(label) {
    if (NEVER_FILL.test(label)) return null;
    for (const [key, pattern] of CHOICE_RULES) {
      if (pattern.test(label)) return key;
    }
    return null;
  }

  /** "yes" / "no" / null for a yes-no question, from the profile. */
  function choiceAnswer(kind, profile) {
    if (kind === "sponsorship") return profile.needs_sponsorship ? "yes" : "no";
    if (kind === "authorized") return profile.authorized_to_work || null;
    return null;
  }

  function valueFor(key, profile) {
    if (key === "full_name") return [profile.first_name, profile.last_name].filter(Boolean).join(" ");
    return profile[key] || "";
  }

  /** Set a value the way a person typing would, so React/Vue forms notice the change. */
  function setValue(el, value) {
    const proto = el.tagName === "TEXTAREA" ? root.HTMLTextAreaElement.prototype : root.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value");
    if (setter && setter.set) setter.set.call(el, value);
    else el.value = value;
    el.dispatchEvent(new root.Event("input", { bubbles: true }));
    el.dispatchEvent(new root.Event("change", { bubbles: true }));
    el.dispatchEvent(new root.Event("blur", { bubbles: true }));
  }

  function isYes(text) {
    return /^(yes|y|true)\b/.test(norm(text));
  }
  function isNo(text) {
    return /^(no|n|false)\b/.test(norm(text));
  }

  /**
   * Fill what we recognise. Returns a report; it does not submit anything.
   * data = { profile, package (or null), resumeFile (File or null) }
   */
  function fillForm(doc, data) {
    const profile = data.profile || {};
    const pkg = data.package || null;
    const report = { filled: [], skipped: [], needsYou: [] };
    const used = new Set();
    const mark = (el, what) => {
      el.setAttribute("data-jobradar-filled", "true");
      report.filled.push(what);
    };

    // ---- text inputs and textareas
    const fields = doc.querySelectorAll(
      "input:not([type=file]):not([type=radio]):not([type=checkbox]):not([type=submit]):not([type=button]), textarea",
    );
    for (const el of fields) {
      if (!isUsable(el)) continue;
      const label = labelOf(el);
      if (el.value && el.value.trim()) {
        report.skipped.push(`${label || el.name || "field"} (already filled)`);
        continue;
      }
      // Search-as-you-type boxes need the user to pick an option; typing text alone is wrong.
      if (el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete")) {
        if (el.required || el.getAttribute("aria-required") === "true") report.needsYou.push(label || "a dropdown");
        continue;
      }
      if (el.tagName === "TEXTAREA" && pkg) {
        if (/cover.?letter/.test(label) && pkg.cover_letter && pkg.cover_letter.length) {
          setValue(el, pkg.cover_letter.map((p) => p.text).join("\n\n"));
          mark(el, "Cover letter");
          continue;
        }
        const rule = QUESTION_RULES.find(([, pattern]) => pattern.test(label));
        if (rule && pkg.answers && pkg.answers[rule[0]]) {
          setValue(el, pkg.answers[rule[0]].answer);
          mark(el, `Answer: ${label.slice(0, 60)}`);
          continue;
        }
      }
      // Long-answer boxes only ever get the cover letter or a prepared answer (above).
      const key = el.tagName === "TEXTAREA" ? null : classifyText(el);
      const value = key ? valueFor(key, profile) : "";
      // Each profile value goes into one field only. Some forms have a second box that also
      // says "Phone" (the country-code search); the real one is the type="tel" input.
      const better = key === "phone" && el.type !== "tel" && doc.querySelector("input[type=tel]");
      if (key && value && !used.has(key) && !better) {
        used.add(key);
        setValue(el, value);
        mark(el, key.replace(/_/g, " "));
      } else if (key && (used.has(key) || better)) {
        continue;
      } else if (el.required || el.getAttribute("aria-required") === "true") {
        report.needsYou.push(label || el.name || "a required field");
      }
    }

    // ---- native dropdowns with a yes/no answer
    for (const el of doc.querySelectorAll("select")) {
      if (!isUsable(el) || el.selectedIndex > 0) continue;
      const label = labelOf(el);
      const answer = choiceAnswer(classifyChoice(label), profile);
      const option = answer && [...el.options].find((o) => (answer === "yes" ? isYes(o.textContent) : isNo(o.textContent)));
      if (option) {
        el.value = option.value;
        el.dispatchEvent(new root.Event("change", { bubbles: true }));
        mark(el, `${label.slice(0, 60)} → ${answer}`);
      } else if (el.required) {
        report.needsYou.push(label || "a dropdown");
      }
    }

    // ---- yes/no radio groups
    const groups = new Map();
    for (const el of doc.querySelectorAll("input[type=radio]")) {
      if (!isUsable(el) || !el.name) continue;
      if (!groups.has(el.name)) groups.set(el.name, []);
      groups.get(el.name).push(el);
    }
    for (const radios of groups.values()) {
      if (radios.some((r) => r.checked)) continue;
      const label = groupLabelOf(radios[0]);
      const answer = choiceAnswer(classifyChoice(label), profile);
      if (!answer) continue;
      const pick = radios.find((r) => {
        const text = (r.closest("label") && r.closest("label").textContent) || r.value;
        return answer === "yes" ? isYes(text) : isNo(text);
      });
      if (pick) {
        pick.checked = true;
        pick.dispatchEvent(new root.Event("click", { bubbles: true }));
        pick.dispatchEvent(new root.Event("change", { bubbles: true }));
        mark(pick, `${label.slice(0, 60)} → ${answer}`);
      }
    }

    // ---- resume upload
    if (data.resumeFile) {
      const inputs = [...doc.querySelectorAll("input[type=file]")].filter((el) => !el.disabled);
      const resumeInput =
        inputs.find((el) => /resume|cv/.test(`${labelOf(el)} ${hints(el)}`) && !/cover/.test(`${labelOf(el)} ${hints(el)}`)) ||
        (inputs.length === 1 ? inputs[0] : null);
      if (resumeInput && resumeInput.files.length === 0) {
        const transfer = new root.DataTransfer();
        transfer.items.add(data.resumeFile);
        resumeInput.files = transfer.files;
        resumeInput.dispatchEvent(new root.Event("change", { bubbles: true }));
        mark(resumeInput, `Resume (${data.resumeFile.name})`);
      }
    }
    return report;
  }

  /** True when the element is a submit control. Used only to notice the USER clicking it. */
  function isSubmitControl(el) {
    const button = el && el.closest && el.closest("button, input[type=submit]");
    if (!button) return false;
    if (button.type === "submit") return true;
    return /^(submit|submit application|apply|send application)$/.test(norm(button.textContent || button.value));
  }

  root.JobRadarFill = { fillForm, labelOf, classifyText, classifyChoice, isSubmitControl, norm };
})(typeof window !== "undefined" ? window : globalThis);
