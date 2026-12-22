// The install buttons for the visitor's device and browser ([data-get="main"] and [data-get="second"], with
// [data-get="also"] for the other ways and [data-get="fallback"] over the paste-a-link field), on the home page and
// wherever a page offers Unfret.
//
// The extension and the app come first; checking a link on the site is the fallback, below them. On a computer: the
// extension from Chrome's store for Chrome and its relatives (Edge, Brave, Opera and Vivaldi install from it too) or
// Firefox Add-ons for Firefox, and the Android app on Google Play as the second button. On Android: the app on Google
// Play, with the APK from /android as the second button for phones without Play (and the add-on in Firefox, which runs
// it on Android). On an iPhone, an iPad or another phone, where there is no app and no add-on: no buttons, and the
// paste-a-link field is the way. Without JavaScript the page shows every way: Chrome and Google Play as buttons, then
// Firefox, the other browsers and the APK.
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

/**
 * The buttons for a device and browser: the main one, the second one, the line under them and the fallback's heading.
 *
 * @param {string} choice - From browserChoice().
 * @returns {{store: "chrome" | "firefox" | "play" | null, mainText: string, second: "play" | "apk" | null,
 *   secondText: string, also: "chrome" | "firefox" | "computer" | "android" | "android-firefox", fallback: string}}
 *   store null: no buttons (the paste-a-link field is the only way on this device).
 */
export function buttonPlan(choice) {
  if (choice === "android" || choice === "android-firefox") {
    return { store: "play", mainText: "Get it on Google Play", second: "apk", secondText: "Download the app (APK)",
      also: choice, fallback: "No app? Paste a link" };
  }
  if (choice === "ios" || choice === "phone") {
    return { store: null, mainText: "", second: null, secondText: "", also: "computer", fallback: "Paste a link to check it" };
  }
  const store = choice === "firefox" ? "firefox" : "chrome";
  const mainText = { firefox: "Add to Firefox", edge: "Add to Edge", opera: "Add to Opera" }[choice] ?? "Add to Chrome";
  return { store, mainText, second: "play", secondText: "Get the Android app",
    also: store === "firefox" ? "chrome" : "firefox", fallback: "No extension? Paste a link" };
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
    return ["On a computer: add Unfret to ", anchor("/extension", "Chrome, Firefox and other browsers", false),
      ". On Android: ", anchor(stores.play, "the Unfret app"), "."];
  }
  if (also === "android") return ["Or add the ", anchor("/extension", "browser extension", false), " on a computer."];
  if (also === "android-firefox") {
    return ["Or add the ", anchor(stores.firefox, "Firefox add-on"), ", on this phone or on a computer."];
  }
  const store = anchor(stores[also], also === "chrome" ? "Chrome, Edge, Brave" : "Firefox");
  return ["Also for ", store, " and ", anchor("/extension", "other browsers", false), ". No Google Play? ",
    anchor("/android#download", "Download the app", false), " from Unfret."];
}

function apply(choice, stores) {
  const plan = buttonPlan(choice);
  const seconds = { play: stores.play, apk: "/android#download" };
  for (const main of document.querySelectorAll('[data-get="main"]')) {
    main.hidden = !plan.store;
    if (plan.store) {
      main.href = stores[plan.store];
      main.textContent = plan.mainText;
    }
  }
  for (const second of document.querySelectorAll('[data-get="second"]')) {
    second.hidden = !plan.second;
    if (plan.second) {
      second.href = seconds[plan.second];
      second.textContent = plan.secondText;
      if (plan.second === "apk") second.removeAttribute("rel");
    }
  }
  for (const buttons of document.querySelectorAll(".get-buttons")) buttons.hidden = !plan.store;
  for (const also of document.querySelectorAll('[data-get="also"]')) also.replaceChildren(...alsoLine(plan.also, stores));
  for (const head of document.querySelectorAll('[data-get="fallback"]')) head.textContent = plan.fallback;
  // On a phone without an app or an add-on the paste-a-link field is the way: its button becomes the main one.
  for (const check of document.querySelectorAll('[data-get="check"]')) check.classList.toggle("primary", !plan.store);
}

export function chooseButtons() {
  // The store addresses, as the page has them before any change (with JavaScript off it offers them all).
  const href = (store) => document.querySelector(`[data-store="${store}"]`)?.href ?? "";
  apply(browserChoice(), { chrome: href("chrome"), firefox: href("firefox"), play: href("play") });
}

/**
 * Where the landing page's "Add Unfret to your browser" link goes, for a device and browser: the store of the
 * visitor's own browser on a computer (and Firefox Add-ons in Firefox on Android), else /extension, which lists them
 * all. The link's words stay the same; without JavaScript it goes to /extension.
 *
 * @param {string} choice - From browserChoice().
 * @returns {"chrome" | "firefox" | "extension"}
 */
export function browserLink(choice) {
  if (choice === "firefox" || choice === "android-firefox") return "firefox";
  if (choice === "chrome" || choice === "edge" || choice === "opera") return "chrome";
  return "extension";
}

/** Point the landing page's browser link ([data-get="browser"]) at the visitor's store (data-chrome, data-firefox). */
export function chooseBrowserLink() {
  const list = document.querySelector("[data-chrome]");
  const link = document.querySelector('[data-get="browser"]');
  if (!list || !link) return;
  const target = browserLink(browserChoice());
  const href = target === "extension" ? "" : list.dataset[target];
  if (href) {
    link.href = href;
    link.rel = "noopener";
  }
}
