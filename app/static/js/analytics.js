(() => {
  "use strict";
  const el = document.getElementById("aq-analytics");
  if (!el) return;
  const key = "aq_analytics_consent_v1", vidKey = "aq_analytics_vid", sidKey = "aq_analytics_sid";
  const path = location.pathname;
  const allowed = /^\/(?:about\/?|contact\/?|products\/(?:[a-z0-9-]{1,220}\/?|category\/[a-z0-9-]{1,120}\/?)?)?$/;
  if (!allowed.test(path)) return;
  let started = false, visitor, session, source, device, timer, lastActive = Date.now();
  const seen = new Set();
  function uid() { return Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join(""); }
  function getId(storage, k) {
    let id = storage.getItem(k);
    if (!/^[a-f0-9]{32}$/.test(id || "")) { id = uid(); storage.setItem(k, id); }
    return id;
  }
  function traffic() {
    const aliases = {whatsapp:"WhatsApp", instagram:"Instagram", facebook:"Facebook", tiktok:"TikTok", google:"Google", twitter:"X", x:"X"};
    const utm = new URLSearchParams(location.search).get("utm_source");
    if (utm && Object.prototype.hasOwnProperty.call(aliases, utm.toLowerCase())) return aliases[utm.toLowerCase()];
    try {
      const u = new URL(document.referrer);
      if (u.origin === location.origin) return sessionStorage.getItem("aq_analytics_source") || "Direct / unknown";
      const host = u.hostname.toLowerCase();
      for (const [domain,label] of [["whatsapp.com","WhatsApp"],["wa.me","WhatsApp"],["instagram.com","Instagram"],["facebook.com","Facebook"],["tiktok.com","TikTok"],["google.com","Google"],["google.com.ng","Google"],["x.com","X"],["twitter.com","X"],["t.co","X"]]) {
        if (host === domain || host.endsWith("." + domain)) return label;
      }
      return "Other referral";
    } catch (_) { return "Direct / unknown"; }
  }
  function send(kind, target = "", seconds = 0) {
    if (!started || localStorage.getItem(key) !== "yes") return;
    fetch(el.dataset.endpoint, {method:"POST", credentials:"same-origin", keepalive:true,
      headers:{"Content-Type":"application/json","X-CSRFToken":el.dataset.csrf},
      body:JSON.stringify({consent:true, visitor, session, kind, path, target, seconds, source, device})
    }).catch(() => {});
  }
  function start() {
    if (started) return;
    visitor = getId(localStorage, vidKey);
    if (Date.now() - Number(sessionStorage.getItem("aq_analytics_last") || 0) > 1800000) {
      sessionStorage.removeItem(sidKey);
      sessionStorage.removeItem("aq_analytics_source");
    }
    session = getId(sessionStorage, sidKey);
    source = traffic();
    sessionStorage.setItem("aq_analytics_source", source);
    sessionStorage.setItem("aq_analytics_last", String(Date.now()));
    const ua = navigator.userAgent;
    device = /iPad|Tablet|Android(?!.*Mobile)/i.test(ua) ? "Tablet" : /Mobi|iPhone/i.test(ua) ? "Mobile" : "Desktop";
    started = true;
    send("page_view");
    timer = setInterval(() => {
      if (!document.hidden && Date.now() - lastActive < 90000) {
        sessionStorage.setItem("aq_analytics_last", String(Date.now()));
        send("heartbeat", "", 30);
      }
    }, 30000);
  }
  function stop() {
    started = false; clearInterval(timer);
    localStorage.removeItem(vidKey); sessionStorage.removeItem(sidKey);
    sessionStorage.removeItem("aq_analytics_last"); sessionStorage.removeItem("aq_analytics_source");
  }
  const banner = document.getElementById("aq-analytics-banner");
  const settings = document.getElementById("aq-analytics-settings");
  function choice(value) {
    try {
      const previous = localStorage.getItem(key);
      localStorage.setItem(key,value);
      banner.hidden = true;
      value === "yes" ? start() : stop();
      if (previous !== value) fetch(el.dataset.choiceEndpoint, {method:"POST", credentials:"same-origin", keepalive:true,
        headers:{"Content-Type":"application/json","X-CSRFToken":el.dataset.csrf},
        body:JSON.stringify({choice:value})}).catch(() => {});
    } catch (_) { banner.hidden = true; }
  }
  try {
    const preference = localStorage.getItem(key);
    if (preference === "yes") start();
    else if (preference !== "no") banner.hidden = false;
    document.getElementById("aq-analytics-accept").addEventListener("click", () => choice("yes"));
    document.getElementById("aq-analytics-decline").addEventListener("click", () => choice("no"));
    settings.addEventListener("click", () => { banner.hidden = false; });
    window.addEventListener("storage", e => { if (e.key === key && e.newValue !== "yes") stop(); });
    document.addEventListener("click", e => {
      if (!started) return;
      lastActive = Date.now();
      const a = e.target.closest("a[href]");
      if (!a) return;
      try {
        const u = new URL(a.href, location.origin);
        if (u.protocol === "tel:") send("phone_click");
        else if (u.protocol === "mailto:") send("email_click");
        else if (["wa.me","api.whatsapp.com","web.whatsapp.com"].includes(u.hostname)) send("whatsapp_click");
        else if (u.origin === location.origin && allowed.test(u.pathname)) {
          const product = /^\/products\/[a-z0-9-]+\/?$/.test(u.pathname);
          send(product ? "product_click" : "navigation_click", u.pathname);
        }
      } catch (_) {}
    }, true);
    window.addEventListener("scroll", () => {
      if (!started) return;
      lastActive = Date.now();
      const total = document.documentElement.scrollHeight - innerHeight;
      if (total <= 0) return;
      const depth = Math.round(100 * scrollY / total);
      for (const threshold of [25,50,75,100]) {
        if (depth >= threshold && !seen.has(threshold)) { seen.add(threshold); send("scroll", String(threshold)); }
      }
    }, {passive:true});
    document.addEventListener("pointerdown", () => { lastActive = Date.now(); }, {passive:true});
  } catch (_) { /* Storage blocked: store remains usable without tracking. */ }
})();