// /check: check a product link from any browser, phones first. The link goes to POST /v1/analyze/stream with only
// a URL; the server fetches the page itself and streams progress, then the result. A page it can't check that way
// (the shop blocks automatic visitors, a bot check, a page that needs a browser) comes back as a free 422, shown as
// such and never as a verdict.
//
// On a phone, this page in the browser is Unfret (it doesn't install as an app). Checks are free and need no pass or
// sign-in: a deep check is sent with no Authorization and a solved proof of work (GET /v1/analyze/challenge, solved
// here with new-pass.js's solver), so it is tied to no one. When the day's free deep checks are used up (429
// FREE_CHECKS_PAUSED, the free pool), a quick check runs instead, saying that free checks run on donations, with a
// link to /donate.
//
// What this page keeps, in localStorage: nothing about the checks. No history: the link lives in the text field and
// in memory for the one check (and goes into a shared result only when the shopper shares it, after a preview). A
// shared link (/check?url=… or /check#url=…) is read here and removed from the address bar at once; so is the pass
// in an old QR code's /check#pass=…, unread. A contributor key is kept only for someone who asks for one (below).
//
// Earlier versions kept a pass or a wallet's sign-in here (OLD_SIGN_IN), shared with /my-checks. That sign-in
// now belongs to the developer pages alone: a value left over is moved to their key (DEVELOPER_SIGN_IN), never used
// here, so a pass with bought checks on it isn't lost.
import {
  BAND_SYMBOL,
  BAND_WORD,
  CHECKLISTS,
  SseParser,
  bandOf,
  checklistDone,
  checklistFor,
  extractLink,
  sharedLink,
  shopOf,
  unreadableKind,
} from "./check-core.js";
import {
  chargeNoteOf,
  deepHintNode,
  deepHintOf,
  el,
  newContributorKey,
  reportGroups,
  reportableFindings,
  resultNodes,
} from "./check-render.js";
import { addonsSummary, wireAddonSwitches } from "./addon-switches.js";
import { solve } from "./new-pass.js";
import { takeHandedLink } from "./start-check.js";

const OLD_SIGN_IN = "unfret-account"; // this page's sign-in in earlier versions
const DEVELOPER_SIGN_IN = "unfret-developer-sign-in"; // the developer pages' (/my-checks, /checkout) sign-in
const UNREADABLE = {
  PAGE_BLOCKED: {
    heading: "This site turns automatic visits away",
    body: "It refused Unfret, or showed it a robot check instead of the page. Unfret won't guess from half a page, so there is no verdict.",
  },
  PAGE_TOO_THIN: {
    heading: "This page only shows itself in a browser",
    body: "Opened by Unfret, it was almost empty: too little to judge. If this was a search or home page, try the link to the product, the ad or the company itself.",
  },
  PAGE_UNAVAILABLE: {
    heading: "Couldn't open this page",
    body: "The address may be wrong, the page gone or the site down. Check the link and try again.",
  },
};
// A product, an ad or a profile that came back empty: the shop builds its pages in the browser, so a hint to try the
// product's own link would send the shopper round in circles.
const BROWSER_ONLY_ITEM = {
  heading: "This shop only shows its pages in a browser",
  body: "Opened by Unfret's server, the page was almost empty: the shop builds it in your browser. Pages from this shop only work with the Unfret browser extension or the Android app.",
};
// The big shops known to turn the server away (listed on the page, from the server: routes/pages.py).
const BROWSER_ONLY_SHOPS = [...document.querySelectorAll("#browser-only [data-hosts]")].map((item) => ({
  name: item.textContent.trim(),
  hosts: item.dataset.hosts.split(" ").filter(Boolean),
}));

const $ = (id) => document.getElementById(id);
const form = $("form");
const field = $("link");
const pasteButton = $("paste");
const checkButton = $("check");

let running = null; // the AbortController of the check in progress
let last = null; // { body, result } of the check on screen, for a report or a share
let preview = null; // what sharing the check on screen would make public
// The add-ons turned on (Environment, Ethics, Data): kept in this browser only, sent with a deep check (addon-switches.js).
const addonsOn = wireAddonSwitches($("addon-switches"));

// ── Storage (try/catch: private modes and blocked storage must still work) ─────────────────────────────────

// A pass or a wallet's sign-in left here by an earlier version goes to the developer pages, unless they have their own.
function moveOldSignIn() {
  try {
    const old = localStorage.getItem(OLD_SIGN_IN);
    if (old === null) return;
    if (localStorage.getItem(DEVELOPER_SIGN_IN) === null) localStorage.setItem(DEVELOPER_SIGN_IN, old);
    localStorage.removeItem(OLD_SIGN_IN);
  } catch {
    // nothing stored, or storage blocked
  }
}

// ── Network ──────────────────────────────────────────────────────────────────────────────────────────────

async function failure(response) {
  const body = await response.json().catch(() => ({}));
  return {
    status: response.status,
    code: typeof body.error_code === "string" ? body.error_code : `HTTP_${response.status}`,
    detail: typeof body.detail === "string" ? body.detail : "",
  };
}

async function getJson(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw await failure(response);
  return response.json();
}

// ── The link ─────────────────────────────────────────────────────────────────────────────────────────────

const canPaste = Boolean(navigator.clipboard?.readText);

function renderPaste() {
  pasteButton.hidden = !canPaste || field.value.trim() !== "" || running !== null;
}

function linkError(text) {
  $("link-error").textContent = text;
  $("link-error").hidden = !text;
}

// Read the clipboard only on a tap of "Paste link", never by itself.
async function paste() {
  try {
    const link = extractLink(await navigator.clipboard.readText());
    if (link) {
      field.value = link;
      linkError("");
      checkButton.focus();
    } else {
      linkError("No link found on the clipboard.");
    }
  } catch {
    linkError("The browser didn't allow reading the clipboard. Paste into the field instead.");
  }
  renderPaste();
}

// A shared link arrives as ?url=… or #url=…; take it and clear the address bar (an old QR code's #pass=… with it).
function takeSharedLink() {
  const params = new URLSearchParams(window.location.search);
  for (const [name, value] of new URLSearchParams(window.location.hash.slice(1))) params.append(name, value);
  const link = sharedLink(params);
  if (window.location.search || window.location.hash) history.replaceState(null, "", window.location.pathname);
  if (link) field.value = link;
  return link;
}

// ── Views ────────────────────────────────────────────────────────────────────────────────────────────────

function showOnly(...ids) {
  for (const id of ["progress", "result", "unreadable", "no-checks", "error", "again-row"]) $(id).hidden = !ids.includes(id);
}

function busy(on) {
  checkButton.disabled = on;
  field.readOnly = on;
  checkButton.textContent = on ? "Checking…" : "Check";
  renderPaste();
}

let stepsKind = "shop";

function buildSteps(kind = "shop") {
  stepsKind = kind;
  $("steps").replaceChildren(
    ...CHECKLISTS[kind].map((item) => {
      const li = el("li");
      const tick = el("span", "tick");
      tick.setAttribute("aria-hidden", "true");
      li.append(tick, el("span", undefined, item.label));
      return li;
    }),
  );
}

function updateSteps(done) {
  [...$("steps").children].forEach((li, i) => {
    if (li.classList.contains("done") === done[i]) return;
    li.classList.toggle("done", done[i]);
    if (done[i]) li.setAttribute("aria-label", `${CHECKLISTS[stepsKind][i].label}: done`);
  });
}

function renderResult(result, because = null) {
  const band = bandOf(result);
  const { nodes } = resultNodes(result, {
    band,
    label: result.verdict?.label ?? (band ? BAND_WORD[band] : "Not assessed"),
    symbol: band ? BAND_SYMBOL[band] : "–",
  });

  if (band === null) {
    nodes.push(
      el("p", "small", "Unfret checks products on marketplaces and web shops, second-hand ads, and the websites of tradespeople and local services. Try the link to the product, the ad or the business itself."),
    );
  }
  nodes.push(
    el("p", "muted small source-note", "Unfret opened this page itself, so it may look a little different from what you see."),
  );
  const hint = deepHintOf(result);
  if (result.tier === "quick") {
    nodes.push(el("p", "small", "Quick check: Unfret read only this page, by its rules, without looking the shop up elsewhere."));
    const on = addonsOn();
    if (on.length) nodes.push(el("p", "small", `${addonsSummary(on)}. They run with deep checks only, so this result doesn't include them.`));
  }
  // What the check cost, as a sentence: "This check used one of your free checks; 4 are left.", "Quick checks are free."
  const charge = chargeNoteOf(result);
  if (charge) nodes.push(el("p", "small charge-note", charge));
  // Once, under the quick result: what a deep check would add here, what it costs, one button.
  if (result.tier === "quick" && hint) nodes.push(deepHintNode(hint, { run: runDeep, checkoutHref: "/checkout" }));
  const reason = because ? QUICK_BECAUSE[because] : null;
  if (reason) {
    $("no-checks-heading").textContent = reason.heading;
    // With the suggestion under the result, this says only why the check was quick: the offer is made once.
    $("no-checks-body").textContent = hint ? reason.short : reason.body;
  }
  // Paused free checks: one way to help, to /donate (which goes to the current way to donate).
  $("buy-card").hidden = Boolean(hint) || !reason?.donate;

  $("result-body").replaceChildren(...nodes);

  resetReport(result);
  resetShare(result);
}

function showError(message, refunded) {
  $("error-message").textContent = message;
  $("error-refunded").hidden = !refunded;
  showOnly("error", "again-row");
}

/** What to say about a page the server couldn't read: by the reason, the shop and whether the link is one item. */
function unreadableText(code, link) {
  const kind = unreadableKind(code, link, BROWSER_ONLY_SHOPS);
  if (kind === "shop") {
    return {
      heading: UNREADABLE[code === "PAGE_TOO_THIN" ? code : "PAGE_BLOCKED"].heading,
      body: `${shopOf(link, BROWSER_ONLY_SHOPS).name} turns automatic checks away, so its pages only work with the Unfret browser extension or the Android app.`,
    };
  }
  if (kind === "item") return BROWSER_ONLY_ITEM;
  return UNREADABLE[code] ?? UNREADABLE.PAGE_UNAVAILABLE;
}

function showUnreadable(code, link) {
  const text = unreadableText(code, link);
  $("unreadable-heading").textContent = text.heading;
  $("unreadable-body").textContent = text.body;
  let shop = "";
  try {
    shop = new URL(link).hostname.replace(/^www\./, "");
  } catch {
    // no shop name to show
  }
  $("unreadable-shop").textContent = shop ? `Shop: ${shop}` : "";
  showOnly("unreadable", "again-row");
}

// ── Checking ─────────────────────────────────────────────────────────────────────────────────────────────

async function failed(error, link) {
  if (error.code === "INVALID_URL" || error.code === "VALIDATION_ERROR") {
    showOnly();
    linkError("That isn't a link to a public web page.");
    field.focus();
    return;
  }
  if (error.code in UNREADABLE) {
    showUnreadable(error.code, link);
    return;
  }
  if (error.status === 429) return showError("Too many links in a short time; wait a minute and try again.", true);
  if (error.status === 503) return showError("Unfret checks aren't available right now. Please try again later.", true);
  showError("The check failed.", true);
}

// Why a quick check ran instead of a deep one, in the words shown above its result.
const QUICK_BECAUSE = {
  paused: {
    heading: "Free deep checks are paused until tomorrow",
    body: "Free checks run on donations, and today's share is used up. Here's a quick check instead: it reads only this page, by its rules.",
    short: "Free deep checks run on donations, and today's share is used up, so here's a quick check.",
    donate: true,
  },
  none: {
    heading: "A quick check",
    body: "Unfret couldn't start a deep check just now, so it read only this page, by its rules. Try again in a moment.",
    short: "Unfret couldn't start a deep check just now, so it read only this page, by its rules.",
  },
};

// "Run a deep check" under a quick result: a normal check of the same link (charged as any deep check).
function runDeep() {
  const link = last?.body?.url;
  if (!link || running) return;
  field.value = link;
  void check(link);
}

// A free deep check's proof of work: a challenge from the server, solved here (a few seconds on a phone). Null when
// free deep checks are paused until 00:00 UTC (the free pool), or the challenge couldn't be had.
async function proofOfWork() {
  try {
    const challenge = await getJson("/v1/analyze/challenge");
    if (challenge.paused) return { paused: true };
    $("progress-status").textContent = "Getting your free deep check ready… a few seconds.";
    return { challenge: challenge.challenge, solution: await solve(challenge.challenge, challenge.bits) };
  } catch {
    return null;
  }
}

async function check(link) {
  const abort = new AbortController();
  running = abort;
  last = null;
  busy(true);
  showOnly("progress");
  buildSteps();
  updateSteps(checklistDone([], false));
  try {
    // The deep check is free and anonymous. For a shop known to turn the server away, ask the server first, so its
    // "no" comes at once, before any work.
    if (shopOf(link, BROWSER_ONLY_SHOPS) && (await unreadableFirst(link, abort))) return;
    const work = await proofOfWork();
    if (!work || work.paused) return await run(link, "quick", abort, work ? "paused" : "none");
    if ((await run(link, "deep", abort, null, work)) === "paused") await run(link, "quick", abort, "paused");
  } finally {
    running = null;
    busy(false);
  }
}

// Whether the server can't read `link`, asked with a free quick check : true when that's on screen.
// A page it can read after all is left for the usual check (the quick check's stream is dropped unread).
async function unreadableFirst(link, abort) {
  $("progress-status").textContent = "Opening the shop's page…";
  try {
    const response = await fetch("/v1/analyze/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ url: link, tier: "quick" }),
      signal: abort.signal,
      cache: "no-store",
    });
    if (response.ok) {
      void response.body?.cancel();
      return false;
    }
    const error = await failure(response);
    if (!(error.code in UNREADABLE)) return false;
    showUnreadable(error.code, link);
    return true;
  } catch {
    if (!abort.signal.aborted) return false; // the usual check says what went wrong
    showError("Cancelled. A check that hadn't finished costs nothing.", false);
    return true;
  }
}

// One check of `link`; resolves "paused" when free deep checks are paused (a quick check follows), else when the
// outcome is on screen.
async function run(link, tier, abort, because = null, work = null) {
  const body = tier === "quick" ? { url: link, tier } : { url: link };
  if (work) body.proof_of_work = { challenge: work.challenge, solution: work.solution };
  // The add-ons run with deep checks only; a quick check is sent without them.
  const addons = tier === "quick" ? [] : addonsOn();
  if (addons.length) body.addons = addons;
  $("progress-status").textContent = "Opening the shop's page…";
  const steps = [];
  try {
    // Sent with no Authorization: a check is tied to no one.
    const response = await fetch("/v1/analyze/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(body),
      signal: abort.signal,
      cache: "no-store",
    });
    if (!response.ok) {
      const error = await failure(response);
      if (tier === "deep" && error.code === "FREE_CHECKS_PAUSED") return "paused";
      return await failed(error, link);
    }
    $("progress-status").textContent =
      tier === "quick" ? "A quick check… a few seconds." : "Checking… this usually takes 10–30 seconds.";
    const outcome = await readStream(response.body, (skill, pageType) => {
      // The classifier names the kind of page: a shop, a second-hand ad or a company; its own checklist follows.
      if (pageType && checklistFor(pageType) !== stepsKind) buildSteps(checklistFor(pageType));
      steps.push(skill);
      updateSteps(checklistDone(steps, false, stepsKind));
    });
    if (outcome.kind === "result") {
      updateSteps(checklistDone(steps, true, stepsKind));
      last = { body: { url: body.url, ...(body.tier ? { tier: body.tier } : {}) }, result: outcome.result };
      renderResult(outcome.result, because);
      showOnly("result", ...(because ? ["no-checks"] : []), "again-row");
    } else if (outcome.kind === "error") {
      showError(outcome.detail || "The check failed.", true);
    } else {
      showError("The connection was lost. Checking the same link again won't cost a second check.", false);
    }
  } catch (error) {
    if (abort.signal.aborted) showError("Cancelled. A check that hadn't finished costs nothing.", false);
    else showError("Couldn't reach Unfret. Check your connection.", false);
  }
  return null;
}

async function readStream(stream, onStep) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  const handle = (events) => {
    for (const { event, data } of events) {
      let parsed;
      try {
        parsed = JSON.parse(data);
      } catch {
        continue;
      }
      if (event === "step" && typeof parsed.skill === "string") onStep(parsed.skill, parsed.page_type);
      else if (event === "result") return { kind: "result", result: parsed };
      else if (event === "error") return { kind: "error", detail: parsed.detail };
    }
    return null;
  };
  try {
    for (;;) {
      const { done, value } = await reader.read();
      const outcome = handle(done ? [...parser.feed(decoder.decode()), ...parser.end()] : parser.feed(decoder.decode(value, { stream: true })));
      if (outcome) return outcome;
      if (done) return { kind: "lost" };
    }
  } finally {
    reader.releaseLock();
  }
}

// ── "Wrong result?" ─────────────────────────────────────────────────────────────────────────────────────
// One flow (POST /v1/labels): the level the shopper thinks is right and the findings that are wrong, with the result's
// label_token and the request exactly as it was sent ({url, tier}: the server fetches that page again). No sign-in: a
// report keeps the page, never who sent it. Only someone who asks for it gets a contributor key: 32 random bytes made
// here and kept in this browser (CONTRIBUTOR_KEY), sent only with reports and profile calls.

const CONTRIBUTOR_KEY = "unfret-contributor-key";

function contributorKey() {
  try {
    return localStorage.getItem(CONTRIBUTOR_KEY);
  } catch {
    return null;
  }
}

function keepContributorKey(key) {
  try {
    if (key) localStorage.setItem(CONTRIBUTOR_KEY, key);
    else localStorage.removeItem(CONTRIBUTOR_KEY);
  } catch {
    // not remembered: this report still counts, anonymously next time
  }
}

const REPORT_OUTCOME = {
  queued: "Thanks! We'll review this page.",
  already_reported: "Thanks! Someone reported this page first; your report counts as confirmation.",
  already_known: "Thanks! We reviewed this page recently.",
};
const REPORT_ERROR = {
  ALREADY_LABELLED: "You've already reported this page.",
  LABEL_LIMIT: "That's today's reports from this browser. Thank you!",
  QUEUE_FULL: "Our review queue is full right now; please try again in a few days.",
  BAD_LABEL_TOKEN: "This check can't be reported any more; check the page again first.",
  LABELS_PAUSED: "Reports are paused for today; please try again tomorrow.",
  LABELS_OFF: "Reports are off right now.",
  BAD_HANDLE: "A name is 3–24 letters, digits, - or _.",
  HANDLE_TAKEN: "That name is taken; pick another.",
};

function reportStatus(text) {
  $("report-status").textContent = text;
  $("report-status").hidden = false;
}

function resetReport(result) {
  const findings = reportableFindings(result);
  $("report-area").hidden = !result.label_token;
  $("report-open-row").hidden = false;
  $("report").hidden = true;
  $("report").reset();
  $("report-status").hidden = true;
  $("report-send").disabled = true;
  // Only what the result card shows, unless the shopper asks for every finding behind the level ("Show all N").
  const folded = findings.some((f) => f.shown) && findings.some((f) => !f.shown);
  $("report-wrong").replaceChildren(...reportChecks("wrong", findings, folded));
  $("report-wrong-set").hidden = findings.length === 0;
  $("report-missing-box").open = false;
  $("report-forget-row").hidden = !contributorKey();
}

function reportChoice() {
  const level = document.querySelector('#report input[name="level"]:checked')?.value;
  const wrong = [...document.querySelectorAll('#report input[name="wrong"]:checked')].map((box) => box.value);
  const missing = [...document.querySelectorAll('#report input[name="missing"]:checked')].map((box) => box.value);
  return { level: level ? Number(level) : null, wrong, missing };
}

// What a report can name as missing: the server's catalogue (GET /v1/catalogue/findings), less what the result
// showed. Loaded once, when the shopper first opens "Something Unfret missed?".
let catalogue = null;

async function loadMissing() {
  try {
    catalogue ??= (await getJson("/v1/catalogue/findings")).findings ?? [];
  } catch {
    $("report-missing").replaceChildren(el("p", "small muted", "Couldn't load the list right now."));
    return;
  }
  const shown = new Set(reportableFindings(last?.result).map((f) => f.type));
  const missing = catalogue
    .filter((f) => f?.type && f.title && !shown.has(f.type))
    .map(({ type, title, level }) => ({ type, title, level, shown: true }));
  $("report-missing").replaceChildren(...reportChecks("missing", missing, false));
}

// A report's checkboxes, grouped by level (worst first) under the level's words. When `folded`, only the findings on
// the result card show at first, the rest (and groups with none on the card) behind "Show all N"; a ticked box stays
// ticked whether it shows or not, and the form sends what is ticked either way.
function reportChecks(name, items, folded) {
  const nodes = [];
  const folds = []; // what "Show all" shows: the boxes off the card, and groups with none on it
  for (const group of reportGroups(items)) {
    const box = el("div", "report-group");
    box.append(el("p", "report-level", group.words));
    for (const { type, title, shown } of group.items) {
      const label = el("label");
      const input = el("input");
      input.type = "checkbox";
      input.name = name;
      input.value = type;
      label.append(input, ` ${title}`);
      if (folded && !shown) {
        label.hidden = true;
        folds.push(label);
      }
      box.append(label);
    }
    if (folded && group.items.every((f) => !f.shown)) {
      box.hidden = true;
      folds.push(box);
    }
    nodes.push(box);
  }
  if (folded) {
    const more = el("button", "link report-all", `Show all ${items.length}`);
    more.type = "button";
    more.setAttribute("aria-expanded", "false");
    more.addEventListener("click", () => {
      const open = more.getAttribute("aria-expanded") !== "true";
      // A ticked box stays in sight when the list folds again (and stays ticked either way).
      for (const node of folds) node.hidden = !open && !node.querySelector("input:checked");
      more.setAttribute("aria-expanded", String(open));
      more.textContent = open ? "Show fewer" : `Show all ${items.length}`;
    });
    const row = el("p", "report-more");
    row.append(more);
    nodes.push(row);
  }
  return nodes;
}

async function postJson(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!response.ok) throw await failure(response);
  return response.json();
}

// A name asked for: a contributor key (made now if this browser has none) and a public profile with that name.
async function contributorFor(handle) {
  if (!handle) return contributorKey();
  const key = contributorKey() ?? newContributorKey();
  await postJson("/v1/contributors", { contributor_key: key, handle, public: true });
  keepContributorKey(key);
  return key;
}

async function sendReport() {
  if (!last?.result?.label_token) return;
  const { level, wrong, missing } = reportChoice();
  if (level === null && !wrong.length && !missing.length) return;
  const comment = $("report-comment").value.trim();
  $("report-send").disabled = true;
  reportStatus("Sending…");
  try {
    const key = await contributorFor($("report-handle").value.trim());
    const outcome = await postJson("/v1/labels", {
      label_token: last.result.label_token,
      request: last.body,
      ...(level === null ? {} : { level }),
      ...(wrong.length ? { wrong } : {}),
      ...(missing.length ? { missing } : {}),
      ...(comment ? { comment } : {}),
      explanation: last.result.explanation ?? "",
      ...(last.result.verdict ? { verdict: last.result.verdict } : {}),
      ...(key ? { contributor_key: key } : {}),
    });
    $("report").hidden = true;
    reportStatus(REPORT_OUTCOME[outcome.status] ?? REPORT_OUTCOME.queued);
  } catch (error) {
    reportStatus(REPORT_ERROR[error?.code] ?? "The report didn't go through. Please try again later.");
    $("report-send").disabled = false;
  }
}

async function forgetContributor() {
  const key = contributorKey();
  if (!key) return;
  try {
    await postJson("/v1/contributors/forget", { contributor_key: key });
    keepContributorKey(null);
    $("report-forget-row").hidden = true;
    reportStatus("Your contributor profile is deleted. Reports you sent stay, without any link to you.");
  } catch {
    reportStatus("Couldn't delete it right now. Please try again later.");
  }
}

// ── "Share this result" ──────────────────────────────────────────────────────────────────────────────────
// Sent with no Authorization header: nothing on the shared page, or kept with it, says who checked.
// The server shows a preview of exactly what becomes public first; only "Share" stores it.

const SHARE_ERROR = {
  CHECKOUT_NOT_SHAREABLE: "A check that included a checkout page can't be shared.",
  SHARE_TOKEN_EXPIRED: "This check is too old to share; check the link again first.",
  BAD_SHARE_TOKEN: "This result can't be shared; check the link again first.",
  NOT_SHAREABLE: "This result can't be shared.",
};

function shareStatus(text) {
  $("share-status").textContent = text;
  $("share-status").hidden = !text;
}

function resetShare(result) {
  preview = null;
  $("share-area").hidden = !result.share_token;
  $("share-open-row").hidden = false;
  $("share-preview").hidden = true;
  $("share-done").hidden = true;
  $("share-code").textContent = "";
  shareStatus("");
}

function shareBody() {
  const { score, explanation, assessment, verdict, share_token } = last.result;
  return { share_token, url: last.body.url, result: { score, explanation, assessment, verdict } };
}

async function postShare(path) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(shareBody()),
    cache: "no-store",
  });
  if (!response.ok) throw await failure(response);
  return response.json();
}

function shareFailed(error) {
  if (error?.status === 429) return shareStatus("Too many shares from here for now; please try again later.");
  shareStatus(SHARE_ERROR[error?.code] ?? "Sharing isn't available right now. Please try again later.");
}

async function openShare() {
  if (!last?.result?.share_token) return;
  $("share-open").disabled = true;
  shareStatus("Preparing the preview…");
  try {
    preview = await postShare("/v1/shares/preview");
    const { nodes } = resultNodes(preview.result, {
      band: preview.band,
      label: preview.label,
      symbol: preview.symbol,
    });
    const meta = el("p", "case-meta");
    meta.append(el("span", "host", preview.host), document.createTextNode(" · "), el("span", "share-link", preview.product_url));
    $("share-preview-body").replaceChildren(
      el("p", "case-title", preview.title),
      meta,
      el("p", "muted small", `Checked by an Unfret user on ${preview.checked_on_text}; the page may have changed.`),
      ...nodes,
    );
    $("share-notice").replaceChildren(el("strong", undefined, preview.notice));
    $("share-open-row").hidden = true;
    $("share-preview").hidden = false;
    shareStatus("");
  } catch (error) {
    shareFailed(error);
  } finally {
    $("share-open").disabled = false;
  }
}

function onPhone() {
  return typeof navigator.share === "function" && window.matchMedia?.("(pointer: coarse)").matches;
}

async function copyLink(link) {
  try {
    await navigator.clipboard.writeText(link);
    shareStatus("Link copied.");
  } catch {
    shareStatus("Copy the link above to pass it on.");
  }
}

// On a phone, the system share sheet; elsewhere (or if it fails), the clipboard.
async function passOn(link) {
  if (onPhone()) {
    try {
      await navigator.share({ title: preview?.title ?? "Checked with Unfret", url: link });
      return;
    } catch (error) {
      if (error?.name === "AbortError") return;
    }
  }
  await copyLink(link);
}

async function confirmShare() {
  if (!preview) return;
  $("share-confirm").disabled = true;
  shareStatus("Sharing…");
  try {
    const created = await postShare("/v1/shares");
    const link = new URL(created.link, window.location.origin).href;
    $("share-link").href = link;
    $("share-link").textContent = link;
    $("share-code").textContent = created.delete_code;
    $("share-again").hidden = !onPhone();
    $("share-preview").hidden = true;
    $("share-done").hidden = false;
    shareStatus("");
    await passOn(link);
  } catch (error) {
    shareFailed(error);
  } finally {
    $("share-confirm").disabled = false;
  }
}

// ── Wiring ───────────────────────────────────────────────────────────────────────────────────────────────

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (running) return; // one check at a time: a double tap must not run two
  const link = extractLink(field.value);
  if (!link) {
    linkError(field.value.trim() ? "That doesn't look like a link. Copy the whole address from the shop's page." : "Paste or type a link first.");
    field.focus();
    return;
  }
  field.value = link;
  linkError("");
  void check(link);
});
field.addEventListener("input", () => {
  linkError("");
  renderPaste();
});
pasteButton.addEventListener("click", () => void paste());
$("cancel").addEventListener("click", () => running?.abort());
$("again").addEventListener("click", () => {
  last = null;
  field.value = "";
  linkError("");
  showOnly();
  renderPaste();
  field.focus();
});
// The examples are links to the made-up shops: a plain click checks one here; a click for a new tab opens the shop.
for (const example of document.querySelectorAll("[data-example]")) {
  example.addEventListener("click", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (running) return;
    field.value = new URL(example.dataset.example, window.location.origin).href;
    linkError("");
    renderPaste();
    form.requestSubmit();
  });
}
$("report-open").addEventListener("click", () => {
  $("report-open-row").hidden = true;
  $("report").hidden = false;
});
$("report-cancel").addEventListener("click", () => {
  $("report").hidden = true;
  $("report-open-row").hidden = false;
});
$("report").addEventListener("change", () => {
  const { level, wrong, missing } = reportChoice();
  $("report-send").disabled = level === null && !wrong.length && !missing.length;
});
$("report-missing-box").addEventListener("toggle", () => {
  if ($("report-missing-box").open) void loadMissing();
});
$("report-forget").addEventListener("click", () => void forgetContributor());
$("share-open").addEventListener("click", () => void openShare());
$("share-cancel").addEventListener("click", () => {
  $("share-preview").hidden = true;
  $("share-open-row").hidden = false;
});
$("share-confirm").addEventListener("click", () => void confirmShare());
$("share-again").addEventListener("click", () => void passOn($("share-link").href));
$("share-copy").addEventListener("click", () => void copyLink($("share-link").href));
$("report").addEventListener("submit", (event) => {
  event.preventDefault();
  void sendReport();
});

moveOldSignIn();
const shared = takeSharedLink();
renderPaste();
// A link pasted on the home page or /nl (start-check.js) is checked at once, as if Check was tapped here. Only this
// site's own pages can hand one over (this tab's session storage), so no other site can start a check this way.
const handed = takeHandedLink();
if (handed && !shared) {
  field.value = handed;
  renderPaste();
  if (form.requestSubmit) form.requestSubmit();
  else form.dispatchEvent(new Event("submit", { cancelable: true }));
}
// This page used to install as a web app, with a service worker. A browser that still has that worker drops it here
// (the worker's last version, /check-sw.js, removes itself too, the next time the browser looks for an update).
navigator.serviceWorker
  ?.getRegistrations()
  .then((registrations) => {
    for (const registration of registrations) registration.unregister();
  })
  .catch(() => {});
