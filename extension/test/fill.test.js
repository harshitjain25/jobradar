// Unit tests for the form-filling rules, run with `npm test` (Node's test runner + jsdom).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");

const SOURCE = fs.readFileSync(path.join(__dirname, "../src/fill.js"), "utf8");

const PROFILE = {
  first_name: "Ada",
  last_name: "Lovelace",
  email: "ada@example.com",
  phone: "555-0100",
  linkedin_url: "https://linkedin.com/in/ada",
  github_url: "https://github.com/ada",
  website_url: "",
  school: "Georgia State University",
  work_authorization: "F-1 student",
  authorized_to_work: "yes",
  needs_sponsorship: true,
};
const PACKAGE = {
  cover_letter: [{ text: "Paragraph one." }, { text: "Paragraph two." }],
  answers: [{ answer: "Because of the product." }, { answer: "I built JobRadar." }],
};

function page(html) {
  const dom = new JSDOM(`<body><form id="f">${html}</form></body>`, { runScripts: "outside-only" });
  dom.window.eval(SOURCE);
  return { doc: dom.window.document, api: dom.window.JobRadarFill, window: dom.window };
}

const GREENHOUSE = `
  <label for="first_name">First Name *</label><input id="first_name" name="first_name" required>
  <label for="last_name">Last Name *</label><input id="last_name" name="last_name" required>
  <label for="email">Email *</label><input id="email" type="text" required>
  <label for="phone">Phone</label><input id="phone" type="tel">
  <label for="q1">LinkedIn Profile</label><input id="q1" name="question_1">
  <label for="q2">Website</label><input id="q2" name="question_2">
  <label for="q3">Why are you interested in this role? *</label><textarea id="q3" required></textarea>
  <label for="cl">Cover Letter</label><textarea id="cl"></textarea>
  <label for="q4">Will you now or in the future require sponsorship for employment visa status?</label>
  <select id="q4"><option value="">Select...</option><option value="1">Yes</option><option value="0">No</option></select>
  <label for="q5">Are you legally authorized to work in the United States?</label>
  <select id="q5"><option value="">Select...</option><option value="1">Yes</option><option value="0">No</option></select>
  <label for="g">Gender</label><select id="g"><option value="">Select...</option><option>Male</option><option>Female</option></select>
  <label for="v">Veteran Status</label><input id="v">
  <label for="loc">Location (City) *</label><input id="loc" role="combobox" aria-required="true">
  <label for="how">How did you hear about us? *</label><input id="how" required>
  <button type="submit" id="submit">Submit Application</button>`;

test("fills a Greenhouse-style form from the profile and package", () => {
  const { doc, api } = page(GREENHOUSE);
  const report = api.fillForm(doc, { profile: PROFILE, package: PACKAGE });
  const value = (id) => doc.getElementById(id).value;
  assert.equal(value("first_name"), "Ada");
  assert.equal(value("last_name"), "Lovelace");
  assert.equal(value("email"), "ada@example.com");
  assert.equal(value("phone"), "555-0100");
  assert.equal(value("q1"), "https://linkedin.com/in/ada");
  assert.equal(value("q3"), "Because of the product.");
  assert.equal(value("cl"), "Paragraph one.\n\nParagraph two.");
  assert.equal(value("q4"), "1"); // needs sponsorship -> Yes
  assert.equal(value("q5"), "1"); // authorized -> Yes
  assert.equal(report.filled.length, 9);
});

test("never touches demographic questions", () => {
  const { doc, api } = page(GREENHOUSE);
  api.fillForm(doc, { profile: { ...PROFILE, veteran: "no" }, package: PACKAGE });
  assert.equal(doc.getElementById("g").selectedIndex, 0);
  assert.equal(doc.getElementById("v").value, "");
});

test("leaves unknown required fields and search boxes for the user, and says so", () => {
  const { doc, api } = page(GREENHOUSE);
  const report = api.fillForm(doc, { profile: PROFILE, package: PACKAGE });
  assert.equal(doc.getElementById("loc").value, "");
  assert.equal(doc.getElementById("how").value, "");
  assert.equal(doc.getElementById("q2").value, ""); // no website in the profile: not invented
  assert.deepEqual([...report.needsYou], ["location (city)", "how did you hear about us?"]);
});

test("never overwrites what the user already typed", () => {
  const { doc, api } = page(GREENHOUSE);
  doc.getElementById("email").value = "typed@example.com";
  doc.getElementById("q5").selectedIndex = 2;
  api.fillForm(doc, { profile: PROFILE, package: PACKAGE });
  assert.equal(doc.getElementById("email").value, "typed@example.com");
  assert.equal(doc.getElementById("q5").value, "0");
});

test("never submits the form or clicks the submit button", () => {
  const { doc, api } = page(GREENHOUSE);
  let submits = 0;
  let clicks = 0;
  doc.getElementById("f").addEventListener("submit", () => submits++);
  doc.getElementById("submit").addEventListener("click", () => clicks++);
  api.fillForm(doc, { profile: PROFILE, package: PACKAGE });
  assert.equal(submits + clicks, 0);
  assert.equal(api.isSubmitControl(doc.getElementById("submit")), true);
  assert.equal(api.isSubmitControl(doc.getElementById("email")), false);
});

test("fires input and change events so React forms register the value", () => {
  const { doc, api } = page(GREENHOUSE);
  const seen = [];
  doc.getElementById("first_name").addEventListener("input", () => seen.push("input"));
  doc.getElementById("first_name").addEventListener("change", () => seen.push("change"));
  api.fillForm(doc, { profile: PROFILE, package: null });
  assert.deepEqual([...seen], ["input", "change"]);
});

const LEVER = `
  <ul>
    <li class="application-question"><div class="application-label">Full name<span>✱</span></div>
      <input type="text" name="name" required></li>
    <li class="application-question"><div class="application-label">Email</div><input type="email" name="email"></li>
    <li class="application-question"><div class="application-label">Current company</div><input name="org"></li>
    <li class="application-question"><div class="application-label">GitHub URL</div><input name="urls[GitHub]"></li>
    <li class="application-question"><div class="application-label">Are you authorized to work in the US?</div>
      <label><input type="radio" name="auth" value="Yes"> Yes</label>
      <label><input type="radio" name="auth" value="No"> No</label></li>
    <li class="application-question"><div class="application-label">Do you require visa sponsorship?</div>
      <label><input type="radio" name="spon" value="Yes"> Yes</label>
      <label><input type="radio" name="spon" value="No"> No</label></li>
    <li class="application-question"><div class="application-label">What is your race?</div>
      <label><input type="radio" name="race" value="Yes"> Yes</label>
      <label><input type="radio" name="race" value="No"> No</label></li>
  </ul>`;

test("fills a Lever-style form, including yes/no radio groups", () => {
  const { doc, api } = page(LEVER);
  api.fillForm(doc, { profile: { ...PROFILE, needs_sponsorship: false }, package: null });
  const q = (sel) => doc.querySelector(sel);
  assert.equal(q("[name=name]").value, "Ada Lovelace");
  assert.equal(q("[name=email]").value, "ada@example.com");
  assert.equal(q("[name=org]").value, ""); // no current company in the profile
  assert.equal(q("[name='urls[GitHub]']").value, "https://github.com/ada");
  assert.equal(q("[name=auth][value=Yes]").checked, true);
  assert.equal(q("[name=spon][value=No]").checked, true);
  assert.equal(doc.querySelectorAll("[name=race]:checked").length, 0);
});

test("a yes/no question is left alone when the profile has no answer", () => {
  const { doc, api } = page(LEVER);
  api.fillForm(doc, { profile: { ...PROFILE, authorized_to_work: "" }, package: null });
  assert.equal(doc.querySelectorAll("[name=auth]:checked").length, 0);
});

test("fills the real phone box, not the country-code search beside it, and each value once", () => {
  const { doc, api } = page(`
    <label for="cc">Phone</label><input id="cc" type="text">
    <label for="ph">Phone</label><input id="ph" type="tel">
    <label for="e1">Email</label><input id="e1"><label for="e2">Confirm email</label><input id="e2">`);
  api.fillForm(doc, { profile: PROFILE, package: null });
  assert.equal(doc.getElementById("cc").value, "");
  assert.equal(doc.getElementById("ph").value, "555-0100");
  assert.equal(doc.getElementById("e1").value, "ada@example.com");
  assert.equal(doc.getElementById("e2").value, "");
});

test("a long-answer box is never filled with a short profile value", () => {
  const { doc, api } = page(`<label for="t">What is your preferred first name and last name?</label><textarea id="t"></textarea>`);
  api.fillForm(doc, { profile: PROFILE, package: PACKAGE });
  assert.equal(doc.getElementById("t").value, "");
});
