// The add-on switches on the link checker (/check): Environment, Ethics, Data, on top of the consumer protection
// scan, which is always on. Off by default. Which ones are on is kept in this browser only (localStorage, every
// access in try/catch: private modes and blocked storage must still work) and sent with a deep check as `addons`,
// plain on/off flags the server never stores. Quick checks ignore them (docs/addons.md).

export const ADDONS = ["environment", "ethics", "data"];
export const ADDON_NAME = { environment: "Environment", ethics: "Ethics", data: "Data" };
const KEY = "unfret-addons";

/** The add-ons turned on in this browser, in ADDONS order; [] when none, nothing kept, or storage blocked. */
export function loadAddons(storage = globalThis.localStorage) {
  try {
    const kept = JSON.parse(storage.getItem(KEY) ?? "[]");
    return Array.isArray(kept) ? ADDONS.filter((name) => kept.includes(name)) : [];
  } catch {
    return [];
  }
}

/** Keep `on` (add-on names) in this browser; with none on, nothing is kept. */
export function saveAddons(on, storage = globalThis.localStorage) {
  const names = ADDONS.filter((name) => on.includes(name));
  try {
    if (names.length) storage.setItem(KEY, JSON.stringify(names));
    else storage.removeItem(KEY);
  } catch {
    // storage blocked: the switches still apply to this page's checks
  }
  return names;
}

/** What the switches' summary line says: "Add-ons: off", or the names of those on. */
export function addonsSummary(on) {
  return on.length ? `Add-ons: ${on.map((name) => ADDON_NAME[name]).join(", ")}` : "Add-ons: off";
}

/**
 * Wire the checkboxes `input[name="addon"]` under `root`: set them from storage, keep every change, and keep the
 * `summary` line up to date. Returns a function that gives the add-ons on right now.
 */
export function wireAddonSwitches(root, storage = globalThis.localStorage) {
  if (!root) return () => [];
  const boxes = [...root.querySelectorAll('input[name="addon"]')];
  const summary = root.querySelector("[data-addons-summary]");
  const current = () => ADDONS.filter((name) => boxes.some((box) => box.value === name && box.checked));
  const show = () => {
    if (summary) summary.textContent = addonsSummary(current());
  };
  const kept = loadAddons(storage);
  for (const box of boxes) {
    box.checked = kept.includes(box.value);
    box.addEventListener("change", () => {
      saveAddons(current(), storage);
      show();
    });
  }
  show();
  return current;
}
