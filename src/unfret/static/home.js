// The landing pages (/ and /nl, which imports this): the browser link for the visitor's browser
// (install-button.js), the test shop's ticking countdown and its pre-ticked extra, the marks that lead to their
// receipt lines and back, and the add-on switches of the example receipt. Without JavaScript the page reads the same:
// the marks just don't move, and the browser link goes to /extension.
import { chooseBrowserLink } from "./install-button.js";

const LIT_MS = 1600;

function reducedMotion() {
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Whether an element is wholly in the window. */
function inView(element) {
  const box = element.getBoundingClientRect();
  return box.top >= 0 && box.bottom <= (window.innerHeight || document.documentElement.clientHeight);
}

/** Bring the element with this id into view if it isn't, light it up for a moment, and move focus to it. */
export function showTarget(id) {
  const target = document.getElementById(id);
  if (!target) return;
  if (!inView(target)) target.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" });
  const focusable = target.matches("button") ? target : target.querySelector("button");
  focusable?.focus({ preventScroll: true });
  target.classList.add("is-lit");
  setTimeout(() => target.classList.remove("is-lit"), LIT_MS);
}

function wireMarks() {
  for (const element of document.querySelectorAll(".lp [data-to]")) {
    element.addEventListener("click", () => showTarget(element.dataset.to));
  }
}

/** The countdown "Sale ends in" ticks like the test shop's, which starts over at 15:00 on every reload. */
export function clockText(left) {
  const m = Math.floor(left / 60);
  const s = left % 60;
  return `00:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function tick() {
  const clock = document.querySelector("[data-clock]");
  if (!clock || reducedMotion()) return;
  let left = 14 * 60 + 59;
  setInterval(() => {
    left = left > 0 ? left - 1 : 15 * 60;
    clock.textContent = clockText(left);
  }, 1000);
}

/** Unticking the shop's pre-ticked extra changes its receipt line. */
function wireExtra() {
  const box = document.getElementById("protect");
  const value = document.querySelector("[data-extra-value]");
  const text = document.querySelector("[data-extra-text]");
  if (!box || !value || !text) return;
  const ticked = [value.textContent, text.textContent];
  box.addEventListener("change", () => {
    value.textContent = box.checked ? ticked[0] : "$0.00";
    text.textContent = box.checked ? ticked[1] : text.dataset.unticked;
  });
}

/**
 * The example receipt's total: the worst line that is switched on, and what raised it.
 *
 * @param {number} base - The shop check's own level.
 * @param {{addon: string, on: boolean, level: number | null}[]} lines - The add-on lines.
 * @returns {{total: number, by: string}} by is "" when no add-on raised the total.
 */
export function addonTotal(base, lines) {
  let total = base;
  let by = "";
  for (const line of lines) {
    if (line.on && Number.isFinite(line.level) && line.level > total) {
      total = line.level;
      by = line.addon;
    }
  }
  return { total, by };
}

function wireAddons() {
  const box = document.querySelector("[data-addons]");
  if (!box) return;
  const base = Number(box.dataset.base);
  const rows = [...box.querySelectorAll(".aln[data-addon]")];
  const recount = () => {
    const lines = rows.map((row) => ({
      addon: row.dataset.addon,
      on: row.querySelector(".toggle").getAttribute("aria-pressed") === "true",
      level: row.dataset.level === "" ? null : Number(row.dataset.level),
    }));
    const { total, by } = addonTotal(base, lines);
    box.querySelector("[data-addon-total]").textContent = String(total);
    box.querySelector("[data-addon-why]").textContent = by
      ? box.dataset.raised.replace("{addon}", by).replace("{base}", String(base))
      : box.dataset.plain;
  };
  for (const row of rows) {
    const button = row.querySelector(".toggle");
    const value = row.querySelector(".row .v");
    const found = row.querySelector(".found");
    button.addEventListener("click", () => {
      const on = button.getAttribute("aria-pressed") !== "true";
      button.setAttribute("aria-pressed", String(on));
      button.textContent = on ? "ON" : "OFF";
      row.classList.toggle("off", !on);
      if (found) found.hidden = !on;
      value.textContent = on ? row.dataset.level || "n/a" : "–";
      recount();
    });
  }
}

if (typeof document !== "undefined" && document.querySelector(".lp")) {
  chooseBrowserLink();
  wireMarks();
  tick();
  wireExtra();
  wireAddons();
}
