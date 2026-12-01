// The install button for the visitor's device and browser ([data-get="main"], with [data-get="also"] for the other
// ways and [data-get="link"] for the link checker), on the home page and wherever a page offers Unfret.

// One main button rather than a row of stores. On a computer: Chrome's store for Chrome and its relatives (Edge,
// Brave, Opera and Vivaldi install from it too), Firefox Add-ons for Firefox; in a narrow window the link checker
// comes first instead (a filled button, "Check a link") and the store button follows. On Android: the app on Google
// Play, with the APK from /android one line below for phones without Play (and the add-on in Firefox, which runs it
// on Android). On an iPhone, an iPad or another phone, where there is no app and no add-on: the link checker alone.
// Without JavaScript the page shows every way: Chrome first, then Firefox, Google Play and the APK.
//
// Only what the browser already knows: navigator.userAgentData's low-entropy platform and mobile flag where the
// browser has them (Chromium), the User-Agent string otherwise. Nothing is asked for or sent anywhere.

/**
 * The visitor's device and browser.
 *
 * @param {string} agent - navigator.userAgent.
 * @param {{platform?: string, mobile?: boolean} | undefined} hints - navigator.userAgentData (Client Hints).
 * @param {number} touchPoints - navigator.maxTouchPoints: an iPad asks for desktop pages as a Mac, with touch.
 * @returns {"android" | "android-firefox" | "ios" | "phone" | "firefox" | "edge" | "opera" | "chrome"}
 */
export function browserChoice(
  agent = navigator.userAgent,
  hints = navigator.userAgentData,
  touchPoints = navigator.maxTouchPoints ?? 0,
) {
  const firefox = /Firefox\//.test(agent);
  if (hints?.platform === "Android" || /Android/i.test(agent)) return firefox ? "android-firefox" : "android";
  if (/iPhone|iPad|iPod/i.test(agent) || (/Macintosh/.test(agent) && touchPoints > 1)) return "ios";
  if (hints?.mobile === true || /Mobi/.test(agent)) return "phone";
  if (firefox) return "firefox";
  if (/Edg\//.test(agent)) return "edge";
  if (/OPR\//.test(agent)) return "opera";
  return "chrome";
}

// A narrow screen, or one used by touch: the link checker first on a computer. The same width as the site's phone
// layout.
const SMALL_QUERIES = ["(max-width: 40rem)", "(pointer: coarse)"];

function smallScreen() {
  return SMALL_QUERIES.some((query) => window.matchMedia?.(query).matches);
}

/**
 * The buttons for a device, browser and screen: which comes first, where the main button goes and its words.
 *
 * @param {string} choice - From browserChoice().
 * @param {boolean} small - A narrow or touch screen.
 * @returns {{linkFirst: boolean, store: "chrome" | "firefox" | "play" | null, mainText: string, linkText: string,
 *   also: "chrome" | "firefox" | "computer" | "android" | "android-firefox"}}
 *   store null: no main button (the link checker is the only one).
 */
export function buttonPlan(choice, small) {
  if (choice === "android" || choice === "android-firefox") {
    const mainText = "Get it on Google Play";
    return { linkFirst: false, store: "play", mainText, linkText: "Check a link instead", also: choice };
  }
  if (choice === "ios" || choice === "phone") {
    return { linkFirst: true, store: null, mainText: "", linkText: "Check a link", also: "computer" };
  }
  const store = choice === "firefox" ? "firefox" : "chrome";
  const mainText = { firefox: "Add to Firefox", edge: "Add to Edge", opera: "Add to Opera" }[choice] ?? "Add to Chrome";
  return {
    linkFirst: small,
    store,
    mainText,
    linkText: small ? "Check a link" : "Check a link instead",
    also: store === "firefox" ? "chrome" : "firefox",
  };
}

function anchor(href, text, outside = true) {
  const a = document.createElement("a");
  if (outside) a.rel = "noopener";
  a.href = href;
  a.textContent = text;
  return a;
}

function alsoLine(also, stores) {
  if (also === "computer") {
    return ["On a computer: add Unfret to ", anchor("/extension", "Chrome, Firefox and other browsers", false), "."];
  }
  if (also === "android" || also === "android-firefox") {
    const apk = ["No Google Play? ", anchor("/android#download", "Download the app", false), " from Unfret."];
    if (also === "android") return apk;
    return ["Or add the ", anchor(stores.firefox, "Firefox add-on"), ". ", ...apk];
  }
  const store = anchor(stores[also], also === "chrome" ? "Chrome, Edge and Brave" : "Firefox");
  return ["Also for ", store, " and ", anchor("/extension#phone", "your phone", false), "."];
}

function apply(choice, stores) {
  const plan = buttonPlan(choice, smallScreen());
  for (const main of document.querySelectorAll('[data-get="main"]')) {
    main.hidden = !plan.store;
    if (plan.store) {
      main.href = stores[plan.store];
      main.textContent = plan.mainText;
    }
    main.classList.toggle("primary", !plan.linkFirst);
    main.classList.toggle("quiet", plan.linkFirst);
    const link = main.parentElement?.querySelector('[data-get="link"]');
    if (!link) continue;
    link.textContent = plan.linkText;
    link.classList.toggle("primary", plan.linkFirst);
    link.classList.toggle("quiet", !plan.linkFirst);
    if (plan.linkFirst) main.before(link);
    else link.before(main);
  }
  for (const also of document.querySelectorAll('[data-get="also"]')) also.replaceChildren(...alsoLine(plan.also, stores));
}

export function chooseButtons() {
  const choice = browserChoice();
  // The store addresses, as the page has them before any change (with JavaScript off it offers them all).
  const href = (store) => document.querySelector(`[data-store="${store}"]`)?.href ?? "";
  const stores = { chrome: href("chrome"), firefox: href("firefox"), play: href("play") };
  apply(choice, stores);
  // A window made narrower or wider (or a tablet turned) gets the other order.
  for (const query of SMALL_QUERIES) window.matchMedia?.(query).addEventListener?.("change", () => apply(choice, stores));
}
