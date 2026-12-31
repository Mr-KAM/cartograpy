/* Tailwind classes built at run time, listed for the CSS compiler:
   lg:grid-cols-1 lg:grid-cols-2 lg:grid-cols-3 lg:grid-cols-4 */
/* cartograpy WebApp runtime: renders the pages described in the JSON block #cp-app.
   Plain JavaScript, Tailwind classes, Leaflet maps and Chart.js charts. */
(function () {
  "use strict";
  const APP = JSON.parse(document.getElementById("cp-app").textContent);
  const S = { lang: APP.lang, selection: {}, variable: {}, scheme: {}, k: {}, maps: {}, charts: {}, tables: {}, explore: {}, extra: [] };
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ui = (key) => (APP.ui[S.lang] || APP.ui.en)[key] ?? APP.ui.en[key] ?? key;
  const tr = (text) => (text == null ? "" : ((APP.i18n[S.lang] || {})[text] ?? text));
  const LOCALE = { fr: "fr-FR", en: "en-US", es: "es-ES", pt: "pt-PT", ar: "ar" };
  const num = (v, digits) => {
    if (v === null || v === undefined || v === "" || (typeof v === "number" && !isFinite(v))) return "–";
    if (typeof v !== "number") return esc(v);
    const d = digits ?? (Math.abs(v) >= 100 || Number.isInteger(v) ? 0 : 2);
    return v.toLocaleString(LOCALE[S.lang] || S.lang, { maximumFractionDigits: d, numberingSystem: "latn" });
  };
  const ICONS = APP.icons;
  // built-in icons are inline SVG; any other Lucide name (lucide.dev/icons) is drawn by the Lucide library
  const icon = (name, cls) => !name ? "" : ICONS[name] ? `<svg class="${cls || "h-5 w-5"}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`
    : `<i data-lucide="${esc(name)}" class="${cls || "h-5 w-5"}" aria-hidden="true"></i>`;
  function refreshIcons() { try { window.lucide && window.lucide.createIcons({ attrs: { "stroke-width": 1.8 } }); } catch (e) { /* Lucide unavailable offline: built-in icons still show */ } }
  const isDark = () => document.documentElement.classList.contains("dark");
  const WIDTH = { full: "col-span-12", half: "col-span-12 md:col-span-6", third: "col-span-12 md:col-span-4", "two-thirds": "col-span-12 md:col-span-8", quarter: "col-span-12 sm:col-span-6 lg:col-span-3" };
  const CARD = "rounded-2xl border border-zinc-200 bg-white shadow-sm dark:border-zinc-800 dark:bg-zinc-900";
  const BTN = "inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-1";
  const GHOST = BTN + " text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800";
  const FIELD = "w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm outline-none focus:border-zinc-500 dark:border-zinc-700 dark:bg-zinc-800";
  const LABEL = "mb-1.5 block text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400";

  // ------------------------------------------------------------------ data
  const DS = APP.datasets;
  function rows(dsId) { const d = DS[dsId]; return d.kind === "geo" ? d.data.features.map((f) => f.properties) : d.data; }
  function rowByKey(dsId, key) { return rows(dsId).find((r) => String(r[DS[dsId].key]) === String(key)); }
  function currentVar(dsId, fallback) { return S.variable[dsId] || fallback || DS[dsId].numeric[0]; }
  function label(dsId, r) { return r[DS[dsId].label] ?? r[DS[dsId].key]; }
  function colName(dsId, c) { return tr((DS[dsId].aliases || {})[c] || c); }

  function classes(dsId, v, scheme, k) {
    const c = ((APP.classes[dsId] || {})[v] || {})[scheme];
    if (c && c[k]) return c[k];
    const vals = rows(dsId).map((r) => r[v]).filter((x) => typeof x === "number" && isFinite(x)).sort((a, b) => a - b);
    if (!vals.length) return [0, 1];
    const out = [vals[0]];
    for (let i = 1; i < k; i++) out.push(scheme === "equal" ? vals[0] + (vals[vals.length - 1] - vals[0]) * i / k : vals[Math.min(vals.length - 1, Math.floor(i * vals.length / k))]);
    out.push(vals[vals.length - 1]);
    return out.filter((x, i, a) => i === 0 || x > a[i - 1]);
  }
  function palette(cmap, n) { return (APP.cmaps[cmap] || APP.cmaps.Blues)[Math.max(1, Math.min(9, n))]; }
  function colorFor(value, edges, pal) {
    if (typeof value !== "number" || !isFinite(value)) return APP.nodata;
    let i = 0; while (i < edges.length - 2 && value >= edges[i + 1]) i++;
    return pal[Math.min(i, pal.length - 1)];
  }
  function styleState(block, forced) {
    const ds = block.dataset, v = forced || currentVar(ds, block.column), cat = (DS[ds].categorical || []).includes(v);
    if (cat) { const m = (APP.categories[ds] || {})[v] || {}; return { v, cat, color: (r) => m[r[v]] ?? APP.nodata, legend: Object.entries(m).map(([k, c]) => [tr(k), c]) }; }
    const scheme = S.scheme[block.id] || block.scheme, k = S.k[block.id] || block.k;
    const edges = classes(ds, v, scheme, k), pal = palette(block.cmap, edges.length - 1);
    return { v, cat, edges, pal, color: (r) => colorFor(r[v], edges, pal), legend: edges.slice(0, -1).map((a, i) => [`${num(a)} – ${num(edges[i + 1])}`, pal[i]]) };
  }

  // ------------------------------------------------------------------ shell
  function navLinks(mobile) {
    return APP.pages.map((p) => `<a href="#${p.id}" data-page="${p.id}" class="cp-nav ${mobile ? "flex" : "inline-flex"} items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-zinc-600 transition hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800 dark:hover:text-white">${icon(p.icon, "h-4 w-4")}<span>${esc(tr(p.title))}</span></a>`).join("") +
      APP.modals.filter((m) => m.nav).map((m) => `<button data-open="${m.id}" class="${mobile ? "flex" : "inline-flex"} items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800">${icon(m.icon || "info", "h-4 w-4")}<span>${esc(tr(m.title))}</span></button>`).join("");
  }
  function actionButtons(compact, primaryOnly) {
    const acts = (APP.actions || []).map((a, i) => {
      if (primaryOnly && a.kind !== "primary") return "";
      const primary = a.kind === "primary";
      const cls = primary ? `${BTN} cp-btn-primary rounded-full !px-4` : `${BTN} rounded-full border border-zinc-300 !px-4 text-zinc-700 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-200 dark:hover:bg-zinc-800`;
      const lbl = a.label == null ? ui("addData") : tr(a.label);
      const inner = compact ? icon(a.icon || (primary ? "plus" : "arrow-right"), "h-4 w-4") : `<span>${esc(lbl)}</span>${a.icon ? icon(a.icon, "h-4 w-4") : ""}`;
      return a.href ? `<a href="${esc(a.href)}" target="_blank" rel="noopener" class="${cls}${compact ? " !px-2.5" : ""}" title="${esc(lbl)}">${inner}</a>`
        : `<button data-act="${i}" class="${cls}${compact ? " !px-2.5" : ""}" title="${esc(lbl)}" aria-label="${esc(lbl)}">${inner}</button>`;
    });
    return acts.join("");
  }
  function runAction(a) {
    if (a.modal) openModal(a.modal);
    else if (a.upload) openModal("cp-upload");
    else if (a.download) { const b = APP.pages.flatMap((p) => p.blocks).find((x) => x.type === "table" && x.dataset === a.download) || { dataset: a.download, columns: DS[a.download].columns }; download(b, a.format || (DS[a.download].kind === "geo" ? "geojson" : "csv")); }
    else if (a.page) location.hash = a.page;
  }
  function tilesSpec() { return APP.tilesSwap ? APP.tilesSwap[isDark() ? "dark" : "light"] : APP.tiles; }
  function baseTiles() { const t = tilesSpec(); return L.tileLayer(t.url, { maxZoom: t.max_zoom, attribution: t.attr, subdomains: "abc" }); }
  function swapTiles() {
    if (!APP.tilesSwap) return;
    Object.values(S.maps).forEach((o) => { if (!o.base) return; o.map.removeLayer(o.base); o.base = baseTiles().addTo(o.map); o.base.bringToBack(); });
  }
  function appearanceMenu() {
    let box = $("#cp-appear");
    if (!box) { box = document.createElement("div"); box.id = "cp-appear"; box.setAttribute("role", "dialog"); box.addEventListener("click", (e) => e.stopPropagation()); document.body.appendChild(box); }
    const mode = S.mode || "auto";
    const modes = [["light", "sun"], ["dark", "moon"], ["auto", "monitor"]].map(([m, ic]) =>
      `<button data-mode="${m}" class="flex flex-1 flex-col items-center gap-1 rounded-xl px-2 py-2 text-xs transition ${m === mode ? "cp-bg-primary text-white" : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"}">${icon(ic, "h-4 w-4")}${esc(ui(m))}</button>`).join("");
    const cur = document.documentElement.dataset.cpPalette;
    const pals = (APP.palettes || []).map((p) => `<button data-pal="${p.id}" title="${esc(p.label[S.lang] || p.id)}" class="cp-swatch flex items-center gap-2 rounded-xl px-2 py-1.5 text-start text-sm transition hover:bg-zinc-100 dark:hover:bg-zinc-800 ${p.id === cur ? "cp-swatch-on" : ""}"><span class="relative h-6 w-6 shrink-0 overflow-hidden rounded-full ring-1 ring-black/10"><span class="absolute inset-0" style="background:linear-gradient(135deg, ${p.primary} 50%, ${p.accent} 50%)"></span></span><span class="truncate text-zinc-700 dark:text-zinc-200">${esc(p.label[S.lang] || p.id)}</span></button>`).join("");
    box.className = "fixed z-[2500] w-72 rounded-2xl border border-zinc-200 bg-white p-3 shadow-2xl dark:border-zinc-800 dark:bg-zinc-900";
    box.innerHTML = `<p class="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">${esc(ui("mode"))}</p><div class="flex gap-1 rounded-2xl bg-zinc-50 p-1 dark:bg-zinc-950">${modes}</div>` +
      (pals ? `<p class="mb-2 mt-4 text-xs font-semibold uppercase tracking-wide text-zinc-500">${esc(ui("palette"))}</p><div class="grid grid-cols-2 gap-1">${pals}</div>` : "");
    $$("[data-mode]", box).forEach((x) => (x.onclick = () => { setMode(x.dataset.mode); appearanceMenu(); }));
    $$("[data-pal]", box).forEach((x) => (x.onclick = () => { setPalette(x.dataset.pal); appearanceMenu(); }));
    return box;
  }
  function openAppearance(btn) {
    const box = appearanceMenu();
    if (box.dataset.open === "1" && box.dataset.from === btn.id) { closeAppearance(); return; }
    const r = btn.getBoundingClientRect(), w = 288;
    let left = r.left < window.innerWidth / 2 ? r.right + 10 : r.right - w;
    let top = r.bottom + 8;
    if (left + w > window.innerWidth - 8) left = window.innerWidth - w - 8;
    if (left < 8) left = 8;
    box.style.left = left + "px"; box.style.top = "0px"; box.style.visibility = "hidden"; box.dataset.open = "1"; box.dataset.from = btn.id || "";
    box.classList.remove("cp-appear-hide");
    const h = box.offsetHeight;
    if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 8);
    box.style.top = top + "px"; box.style.visibility = "";
  }
  function closeAppearance() { const b = $("#cp-appear"); if (b) { b.dataset.open = "0"; b.classList.add("cp-appear-hide"); } }
  document.addEventListener("click", (e) => { const b = $("#cp-appear"); if (b && b.dataset.open === "1" && !b.contains(e.target) && !e.target.closest("[data-theme-btn]")) closeAppearance(); });
  function applyMode() {
    const dark = S.mode === "dark" || (S.mode === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches);
    const changed = dark !== isDark();
    document.documentElement.classList.toggle("dark", dark);
    $$("[data-theme-btn]").forEach((b) => (b.innerHTML = icon(APP.palettes && APP.palettes.length ? "palette" : (isDark() ? "sun" : "moon"), "h-5 w-5")));
    if (changed) { swapTiles(); Object.values(S.maps).forEach((o) => { if (!o.explorer) restyleMap(o.block); }); forBlocks("chart", drawChart); }
  }
  function setMode(m) { S.mode = m; try { localStorage.setItem("cp-theme", m); } catch (e) { /* storage unavailable */ } applyMode(); }
  function setPalette(id) {
    if (!(APP.palettes || []).some((p) => p.id === id)) return;
    document.documentElement.dataset.cpPalette = id;
    try { localStorage.setItem("cp-palette", id); } catch (e) { /* storage unavailable */ }
    Object.values(S.maps).forEach((o) => { if (!o.explorer) restyleMap(o.block); });
    forBlocks("chart", drawChart); forBlocks("ranking", drawRanking);
  }
  function langButton(cls) {
    if (APP.langs.length < 2) return "";
    return `<button id="${cls}" class="grid h-10 min-w-10 place-items-center rounded-full border border-zinc-300 px-2 text-xs font-bold uppercase text-zinc-600 transition hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800" title="Langue / Language" aria-label="Langue / Language">${S.lang}</button>`;
  }
  function header() {
    const page = APP.pages.find((p) => p.id === currentPage()) || APP.pages[0];
    const logo = APP.logo ? `<span class="grid h-11 w-11 shrink-0 place-items-center overflow-hidden rounded-2xl">${APP.logo}</span>` : `<span class="cp-grad grid h-11 w-11 shrink-0 place-items-center rounded-2xl text-white shadow-lg">${icon(APP.logoIcon || "map", "h-5 w-5")}</span>`;
    const theme = APP.themeToggle ? `<button data-theme-btn class="grid h-10 w-10 place-items-center rounded-full text-zinc-600 transition hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800" title="${esc(ui(APP.palettes && APP.palettes.length ? "appearance" : "theme"))}" aria-label="${esc(ui(APP.palettes && APP.palettes.length ? "appearance" : "theme"))}">${icon(APP.palettes && APP.palettes.length ? "palette" : (isDark() ? "sun" : "moon"), "h-5 w-5")}</button>` : "";
    if (APP.layout === "topbar") {
      $("#cp-side").remove(); $("#cp-bottom").remove(); $("#cp-shell").classList.remove("lg:ps-[84px]");
      $("#cp-header").innerHTML = `<div class="mx-auto flex h-16 max-w-[1600px] items-center gap-3 px-4 sm:px-6"><a href="#${APP.pages[0].id}" class="flex min-w-0 items-center gap-2.5">${logo}<span class="min-w-0 leading-tight"><span class="block truncate font-bold text-zinc-900 dark:text-white">${esc(tr(APP.title))}</span>${APP.subtitle ? `<span class="block truncate text-xs text-zinc-500">${esc(tr(APP.subtitle))}</span>` : ""}</span></a>
        <nav class="ms-4 hidden items-center gap-1 lg:flex">${navLinks(false)}</nav><div class="ms-auto flex items-center gap-2"><span class="hidden sm:contents">${actionButtons(false)}</span>${langButton("cp-lang")}${theme}<button id="cp-burger" class="${GHOST} !px-2.5 lg:hidden" aria-label="Menu">${icon("menu", "h-5 w-5")}</button></div></div>
        <nav id="cp-mnav" class="hidden flex-col gap-1 border-t border-zinc-200 px-4 py-2 dark:border-zinc-800 lg:hidden">${navLinks(true)}</nav>`;
      $("#cp-burger").onclick = () => $("#cp-mnav").classList.toggle("hidden");
    } else {
      $("#cp-side").innerHTML = `<a href="#${APP.pages[0].id}" class="mb-8" title="${esc(tr(APP.title))}">${logo}</a>
        <nav class="flex flex-col items-center gap-2">${APP.pages.map((p) => `<a href="#${p.id}" data-page="${p.id}" class="cp-nav cp-side-link text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-900 dark:hover:text-white" aria-label="${esc(tr(p.title))}">${icon(p.icon || "layout-grid", "h-[22px] w-[22px]")}<span class="cp-tip-label rounded-lg bg-zinc-900 px-2.5 py-1.5 text-xs font-medium text-white shadow-lg dark:bg-zinc-100 dark:text-zinc-900">${esc(tr(p.title))}</span></a>`).join("")}
        ${APP.modals.filter((m) => m.nav).map((m) => `<button data-open="${m.id}" class="cp-side-link text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-900 dark:hover:text-white" aria-label="${esc(tr(m.title))}">${icon(m.icon || "info", "h-[22px] w-[22px]")}<span class="cp-tip-label rounded-lg bg-zinc-900 px-2.5 py-1.5 text-xs font-medium text-white shadow-lg dark:bg-zinc-100 dark:text-zinc-900">${esc(tr(m.title))}</span></button>`).join("")}</nav>
        <div class="mt-auto flex flex-col items-center gap-2">${theme}${langButton("cp-lang-side")}${APP.user ? `<span class="mt-2 grid h-11 w-11 place-items-center overflow-hidden rounded-full bg-zinc-200 text-sm font-bold text-zinc-700 ring-2 ring-white dark:bg-zinc-800 dark:text-zinc-200 dark:ring-zinc-900" title="${esc(APP.user.name || "")}">${APP.user.html}</span>` : ""}</div>`;
      $("#cp-header").innerHTML = `<div class="mx-auto flex min-h-[72px] max-w-[1600px] items-center gap-3 px-4 py-3 sm:px-6">
        <span class="hidden sm:block lg:hidden">${logo}</span>
        <div class="min-w-0 flex-1"><h1 class="truncate text-xl font-bold tracking-tight text-zinc-900 dark:text-white sm:text-2xl lg:text-[28px]">${esc(tr(page.title))}</h1>${page.intro || APP.subtitle ? `<p class="truncate text-sm text-zinc-500">${esc(tr(page.intro || APP.subtitle))}</p>` : ""}</div>
        <div class="flex items-center gap-2"><span class="hidden items-center gap-2 sm:flex">${actionButtons(false)}</span><span class="flex items-center gap-2 sm:hidden">${actionButtons(true, true)}</span><span class="flex items-center gap-2 lg:hidden">${langButton("cp-lang")}${theme}</span></div></div>`;
      $("#cp-bottom").innerHTML = `<div class="flex items-stretch justify-around overflow-x-auto px-1">${APP.pages.map((p) => `<a href="#${p.id}" data-page="${p.id}" class="cp-nav cp-bot-link flex min-w-[64px] flex-1 flex-col items-center gap-1 px-2 pb-2 pt-2.5 text-[11px] font-medium text-zinc-500 dark:text-zinc-400">${icon(p.icon || "layout-grid", "h-[22px] w-[22px]")}<span class="max-w-[76px] truncate">${esc(tr(p.title))}</span><span class="cp-dot h-1 w-1 rounded-full bg-current"></span></a>`).join("")}
        ${APP.modals.filter((m) => m.nav).slice(0, 1).map((m) => `<button data-open="${m.id}" class="cp-bot-link flex min-w-[64px] flex-1 flex-col items-center gap-1 px-2 pb-2 pt-2.5 text-[11px] font-medium text-zinc-500 dark:text-zinc-400">${icon(m.icon || "info", "h-[22px] w-[22px]")}<span class="max-w-[76px] truncate">${esc(tr(m.title))}</span><span class="cp-dot h-1 w-1"></span></button>`).join("")}</div>`;
      $$("[data-open]", $("#cp-side")).concat($$("[data-open]", $("#cp-bottom"))).forEach((b) => (b.onclick = () => openModal(b.dataset.open)));
    }
    let nb = 0;
    $$("[data-theme-btn]").forEach((b) => { b.id = b.id || "cp-theme-" + (nb++); b.onclick = (e) => { e.stopPropagation(); if (APP.palettes && APP.palettes.length) openAppearance(b); else toggleTheme(); }; });
    $$("#cp-lang, #cp-lang-side").forEach((b) => (b.onclick = () => setLang(APP.langs[(APP.langs.indexOf(S.lang) + 1) % APP.langs.length])));
    $$("[data-act]").forEach((b) => (b.onclick = () => runAction(APP.actions[+b.dataset.act])));
    $$("[data-open]", $("#cp-header")).forEach((b) => (b.onclick = () => openModal(b.dataset.open)));
    $$(".cp-nav").forEach((a) => (a.onclick = () => { const m = $("#cp-mnav"); m && m.classList.add("hidden"); }));
    markNav();
  }
  function markNav() {
    const id = currentPage();
    $$(".cp-nav").forEach((a) => {
      const on = a.dataset.page === id;
      a.classList.toggle("cp-on", on); a.setAttribute("aria-current", on ? "page" : "false");
      if (!a.classList.contains("cp-side-link") && !a.classList.contains("cp-bot-link")) {
        a.classList.toggle("bg-zinc-100", on); a.classList.toggle("text-zinc-900", on);
        a.classList.toggle("dark:bg-zinc-800", on); a.classList.toggle("dark:text-white", on);
      }
    });
  }

  // ------------------------------------------------------------------ blocks
  function blockMap(b) {
    const ds = DS[b.dataset];
    const vars = b.variables.length > 1 ? `<div><label class="${LABEL}" for="v-${b.id}">${esc(ui("variable"))}</label><select id="v-${b.id}" class="${FIELD}">${b.variables.map((v) => `<option value="${esc(v)}">${esc(colName(b.dataset, v))}</option>`).join("")}</select></div>` : "";
    const schemes = b.schemes.length > 1 ? `<div><span class="${LABEL}">${esc(ui("classes"))}</span><div id="s-${b.id}" class="grid gap-1 rounded-lg bg-zinc-100 p-1 text-sm dark:bg-zinc-800" style="grid-template-columns:repeat(${b.schemes.length},minmax(0,1fr))">${b.schemes.map((s) => `<button data-s="${s}" class="rounded-md py-1.5">${esc(ui(s))}</button>`).join("")}</div></div>
      <div><label class="${LABEL}" for="k-${b.id}">${esc(ui("nclasses"))} : <span id="kv-${b.id}">${b.k}</span></label><input id="k-${b.id}" type="range" min="3" max="7" value="${b.k}" class="w-full" style="accent-color:var(--cp-primary)"></div>` : "";
    const search = b.search ? `<div><label class="${LABEL}" for="q-${b.id}">${esc(ui("goto"))}</label><input id="q-${b.id}" class="${FIELD}" list="dl-${b.id}" placeholder="${esc(ui("searchPh"))}"><datalist id="dl-${b.id}">${rows(b.dataset).map((r) => `<option value="${esc(label(b.dataset, r))}">`).join("")}</datalist></div>` : "";
    const side = b.sidebar ? `<aside class="${CARD} h-fit space-y-5 p-4">${b.title ? `<h2 class="font-semibold text-zinc-900 dark:text-white">${esc(tr(b.title))}</h2>` : ""}${vars}${schemes}${search}<div class="border-t border-zinc-200 pt-4 dark:border-zinc-800"><span class="${LABEL}">${esc(ui("layers"))}</span><div id="ly-${b.id}" class="space-y-2 text-sm"></div></div></aside>` : "";
    return `<div class="grid gap-4 ${b.sidebar ? "lg:grid-cols-[290px_minmax(0,1fr)]" : ""}">${side}
      <div class="${CARD} relative overflow-hidden">${!b.sidebar && b.title ? `<div class="border-b border-zinc-200 px-4 py-3 font-semibold dark:border-zinc-800">${esc(tr(b.title))}</div>` : ""}
        <div id="m-${b.id}" style="height:${esc(b.height)}" class="min-h-[360px]"></div>
        ${b.legend ? `<div id="lg-${b.id}" class="absolute bottom-3 start-3 z-[500] max-w-[260px] rounded-xl border border-zinc-200 bg-white/95 px-3 py-2.5 text-xs shadow-sm dark:border-zinc-700 dark:bg-zinc-900/95"></div>` : ""}
      </div></div>`;
  }
  function blockKpis(b) {
    return `<div class="grid grid-cols-2 gap-4 lg:grid-cols-${Math.min(4, b.items.length)}">${b.items.map((it) => `<div class="${CARD} cp-lift p-5">
      <div class="flex items-center gap-3"><span class="grid h-10 w-10 place-items-center rounded-xl bg-zinc-100 cp-text-primary dark:bg-zinc-800">${icon(it.icon || "chart", "h-5 w-5")}</span><span class="text-sm text-zinc-500">${esc(tr(it.label))}</span></div>
      <div class="mt-3 text-2xl font-bold tabular-nums sm:text-3xl text-zinc-900 dark:text-white">${typeof it.value === "number" ? `<span data-count="${it.value}">${num(it.value)}</span>` : esc(tr(it.value))}${it.unit ? `<span class="ms-1 text-base font-semibold text-zinc-500 sm:text-lg">${esc(tr(it.unit))}</span>` : ""}</div>
      ${it.delta != null ? `<div class="mt-1 text-sm ${it.delta >= 0 ? "text-emerald-600" : "text-rose-600"}">${it.delta >= 0 ? "▲" : "▼"} ${num(Math.abs(it.delta))}${it.delta_unit ? esc(tr(it.delta_unit)) : ""}</div>` : ""}
      ${it.hint ? `<div class="mt-1 text-xs text-zinc-500">${esc(tr(it.hint))}</div>` : ""}</div>`).join("")}</div>`;
  }
  function blockChart(b) {
    return `<div class="${CARD} p-5"><div class="mb-3 flex items-center justify-between gap-3"><h2 id="ct-${b.id}" class="font-semibold text-zinc-900 dark:text-white"></h2>${b.linked && b.kind !== "line" ? `<span class="text-xs text-zinc-500">${esc(ui("clickBar"))}</span>` : ""}</div><div style="height:${esc(b.height)}"><canvas id="c-${b.id}"></canvas></div></div>`;
  }
  function blockTable(b) {
    const dl = (b.download || []).map((f) => `<button data-dl="${f}" class="${GHOST} border border-zinc-200 dark:border-zinc-700">${icon("download", "h-4 w-4")}${f.toUpperCase()}</button>`).join("");
    return `<div class="${CARD}"><div class="flex flex-wrap items-center gap-3 border-b border-zinc-200 p-4 dark:border-zinc-800"><h2 class="font-semibold text-zinc-900 dark:text-white">${esc(tr(b.title || ui("table")))}</h2>
      ${b.search ? `<input id="tq-${b.id}" class="${FIELD} ms-auto !w-56" placeholder="${esc(ui("filterPh"))}" aria-label="${esc(ui("filterPh"))}">` : `<span class="ms-auto"></span>`}${dl}</div>
      <div class="overflow-x-auto"><table class="w-full text-sm"><thead class="bg-zinc-50 text-start text-xs uppercase tracking-wide text-zinc-500 dark:bg-zinc-800/60"><tr id="th-${b.id}"></tr></thead><tbody id="tb-${b.id}" class="divide-y divide-zinc-100 dark:divide-zinc-800"></tbody></table></div>
      <div id="tf-${b.id}" class="flex items-center justify-between px-4 py-2 text-xs text-zinc-500"></div></div>`;
  }
  function blockRanking(b) { return `<div class="${CARD} p-5"><h2 id="rt-${b.id}" class="mb-3 font-semibold text-zinc-900 dark:text-white"></h2><ol id="r-${b.id}" class="space-y-2 text-sm"></ol></div>`; }
  function blockHtml(b) { return `<article class="${b.card ? CARD + " p-6" : ""} cp-prose max-w-none" data-i18n-html="${b.id}">${b.html[S.lang] ?? b.html[APP.lang]}</article>`; }
  function blockImage(b) { return `<figure class="${CARD} overflow-hidden"><img src="${b.src}" alt="${esc(tr(b.alt || b.caption || ""))}" class="w-full">${b.caption ? `<figcaption class="px-4 py-3 text-sm text-zinc-500">${esc(tr(b.caption))}</figcaption>` : ""}</figure>`; }
  function blockFrame(b) { return `<div class="${CARD} overflow-hidden">${b.title ? `<div class="border-b border-zinc-200 px-4 py-3 font-semibold dark:border-zinc-800">${esc(tr(b.title))}</div>` : ""}<iframe title="${esc(tr(b.title || "map"))}" srcdoc="${esc(b.srcdoc)}" style="height:${esc(b.height)}" class="w-full border-0" loading="lazy"></iframe></div>`; }
  // explorer: list of cards, detail panel and map (store locators, deliveries, field sites)
  function badgeHtml(b, value, small) {
    if (!b.badge || value == null) return "";
    const c = b.badges[String(value)] || "#a1a1aa", ic = (b.badge_icons || {})[String(value)];
    return `<span class="inline-flex shrink-0 items-center gap-1 rounded-full ${small ? "px-2 py-0.5" : "px-2.5 py-1"} text-xs font-semibold" style="color:${c};background:${c}22">${ic ? icon(ic, "h-3.5 w-3.5") : `<span class="h-1.5 w-1.5 rounded-full" style="background:${c}"></span>`}${esc(tr(String(value)))}</span>`;
  }
  function blockExplorer(b) {
    const cats = Object.keys(b.badges || {});
    const pills = cats.length ? `<div id="ep-${b.id}" class="flex flex-wrap gap-1.5">${["", ...cats].map((c) => `<button data-f="${esc(c)}" class="rounded-full border px-3 py-1 text-xs font-medium transition">${c ? esc(tr(c)) : esc(ui("all"))}</button>`).join("")}</div>` : "";
    const sort = b.sort.length ? `<label class="flex items-center gap-2 text-xs text-zinc-500">${icon("arrow-down-wide-narrow", "h-4 w-4")}<span class="sr-only">${esc(ui("sort"))}</span><select id="es-${b.id}" class="max-w-[150px] rounded-lg border border-zinc-300 bg-transparent px-2 py-1 text-xs dark:border-zinc-700 dark:bg-zinc-900"><option value="">${esc(ui("sort"))}</option>${b.sort.map((c) => `<option value="${esc(c)}">${esc(colName(b.dataset, c))}</option>`).join("")}</select></label>` : "";
    return `<div class="${CARD} overflow-hidden" style="height:${esc(b.height)};min-height:560px"><div class="grid grid-cols-1 lg:grid-cols-[minmax(270px,340px)_minmax(0,1fr)]" style="height:100%">
      <div class="flex min-h-0 flex-col border-zinc-200 dark:border-zinc-800 lg:border-e">
        <div class="space-y-3 p-4">
          ${b.search ? `<label class="flex items-center gap-2 rounded-full bg-zinc-100 px-4 py-2.5 text-sm dark:bg-zinc-800/80">${icon("search", "h-4 w-4 text-zinc-400")}<input id="eq-${b.id}" class="w-full bg-transparent outline-none placeholder:text-zinc-400" placeholder="${esc(ui("searchPh"))}" aria-label="${esc(ui("searchPh"))}"></label>` : ""}
          <div class="flex items-center justify-between gap-2"><span id="en-${b.id}" class="whitespace-nowrap text-xs text-zinc-500"></span>${sort}</div>${pills}
        </div>
        <div id="el-${b.id}" class="cp-scroll min-h-0 flex-1 space-y-3 overflow-y-auto px-4 pb-4"></div>
      </div>
      <div class="relative" style="min-height:420px">
        <div id="m-${b.id}" style="position:absolute;inset:0"></div>
        <aside id="ed-${b.id}" class="cp-scroll absolute start-3 top-3 z-[700] hidden max-h-[calc(100%-24px)] w-[min(360px,calc(100%-24px))] overflow-y-auto rounded-2xl border border-zinc-200 bg-white/95 p-5 shadow-xl backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/95"></aside>
        <div class="absolute end-4 top-4 z-[650]"><button data-fit="${b.id}" class="cp-mapbtn" title="${esc(ui("all"))}" aria-label="${esc(ui("all"))}">${icon("scan", "")}</button></div>
        <div class="absolute bottom-6 end-4 z-[650] flex flex-col gap-0 overflow-hidden rounded-full shadow-lg"><button data-zin="${b.id}" class="cp-mapbtn !rounded-none !shadow-none" aria-label="+">${icon("plus", "")}</button><button data-zout="${b.id}" class="cp-mapbtn !rounded-none !shadow-none border-t border-zinc-200" aria-label="-">${icon("minus", "")}</button></div>
      </div></div></div>`;
  }
  function explorerRows(b) {
    const st = S.explore[b.id] || (S.explore[b.id] = { q: "", f: "", sort: "" });
    let r = rows(b.dataset);
    if (st.f) r = r.filter((x) => String(x[b.badge]) === st.f);
    if (st.q) { const q = st.q.toLowerCase(); r = r.filter((x) => [b.title_col, ...b.subtitle, b.badge].some((c) => c && String(x[c] ?? "").toLowerCase().includes(q))); }
    if (st.sort) r = r.slice().sort((a, c) => (typeof a[st.sort] === "number" ? c[st.sort] - a[st.sort] : String(a[st.sort] ?? "").localeCompare(String(c[st.sort] ?? ""), S.lang)));
    return r;
  }
  function drawExplorerList(b) {
    const st = S.explore[b.id] || (S.explore[b.id] = { q: "", f: "", sort: "" }), key = DS[b.dataset].key, sel = S.selection[b.dataset];
    const r = explorerRows(b);
    $(`#en-${b.id}`).textContent = `${num(r.length)} / ${num(rows(b.dataset).length)} ${ui("results")}`;
    $$("button[data-f]", $(`#ep-${b.id}`) || document.createElement("div")).forEach((x) => {
      const on = x.dataset.f === st.f, c = x.dataset.f ? b.badges[x.dataset.f] : null;
      x.className = "rounded-full border px-3 py-1 text-xs font-medium transition " + (on ? "border-transparent text-white" : "border-zinc-300 text-zinc-600 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800");
      x.style.background = on ? (c || "var(--cp-primary)") : "";
    });
    $(`#el-${b.id}`).innerHTML = r.map((x) => {
      const on = sel != null && String(x[key]) === String(sel);
      const subs = b.subtitle.map((c, i) => `<div class="${i ? "text-zinc-500" : "text-zinc-700 dark:text-zinc-200"} truncate text-sm">${num(x[c])}</div>`).join("");
      const mets = b.metrics.length ? `<div class="mt-3 flex items-center justify-between gap-2 border-t border-zinc-200 pt-3 text-sm dark:border-zinc-800">${b.metrics.map((c, i) => `<span title="${esc(colName(b.dataset, c))}" class="${i ? "font-semibold text-zinc-900 dark:text-white" : "text-zinc-500"} tabular-nums">${num(x[c])}${(b.units || {})[c] ? " " + esc(tr(b.units[c])) : ""}</span>`).join("")}</div>` : "";
      return `<button data-key="${esc(x[key])}" class="cp-lift w-full rounded-2xl border border-zinc-200 bg-white p-4 text-start hover:border-zinc-300 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:border-zinc-700 ${on ? "cp-card-on" : ""}">
        <div class="flex items-start justify-between gap-2"><span class="truncate text-lg font-bold tracking-tight text-zinc-900 dark:text-white">${num(x[b.title_col])}</span>${badgeHtml(b, x[b.badge], true)}</div>
        <div class="mt-1 space-y-0.5">${subs}</div>${mets}</button>`;
    }).join("") || `<p class="py-8 text-center text-sm text-zinc-500">${esc(ui("empty"))}</p>`;
    $$("button[data-key]", $(`#el-${b.id}`)).forEach((x) => (x.onclick = () => focusExplorer(b, x.dataset.key, true)));
    const o = S.maps[b.id];
    if (o) o.markers.forEach((m, k) => { const keep = r.some((x) => String(x[key]) === k); keep ? (o.map.hasLayer(m) || m.addTo(o.layer)) : o.layer.removeLayer(m); });
  }
  function initExplorer(b) {
    const el = $(`#m-${b.id}`), key = DS[b.dataset].key;
    const m = L.map(el, { zoomControl: false, attributionControl: true });
    const tl = baseTiles().addTo(m);
    if (b.lines) L.geoJSON(DS[b.lines].data, { style: { color: b.color || getComputedStyle(document.documentElement).getPropertyValue("--cp-primary").trim(), weight: 3.5, opacity: 0.95, className: "cp-glow" }, interactive: false }).addTo(m);
    const layer = L.featureGroup().addTo(m), markers = new Map();
    DS[b.dataset].data.features.forEach((f) => {
      const k = String(f.properties[key]), c = b.badge ? (b.badges[String(f.properties[b.badge])] || "#a1a1aa") : (b.color || "#d946ef");
      let lyr;
      if (f.geometry.type === "Point") {
        const ic = L.divIcon({ className: "", html: `<div class="cp-marker" style="--c:${c}">${icon(b.icon, "")}</div>`, iconSize: [38, 38], iconAnchor: [19, 19] });
        lyr = L.marker([f.geometry.coordinates[1], f.geometry.coordinates[0]], { icon: ic, keyboard: true, title: String(f.properties[b.title_col] ?? "") });
      } else {
        lyr = L.geoJSON(f, { style: { color: c, weight: f.geometry.type.includes("Line") ? 3 : 1.2, fillColor: c, fillOpacity: 0.28 } });
      }
      lyr.on("click", () => focusExplorer(b, k, true));
      lyr.addTo(layer); markers.set(k, lyr);
    });
    const sizeMarkers = () => { const z = m.getZoom(); el.classList.toggle("cp-zoom-low", z < 12); el.classList.toggle("cp-zoom-mid", z >= 12 && z < 14); };
    m.on("zoomend", sizeMarkers);
    S.maps[b.id] = { map: m, layer, markers, block: b, fitted: false, explorer: true, base: tl };
    watchSize(el, b.id);
    const q = $(`#eq-${b.id}`); if (q) q.oninput = () => { S.explore[b.id].q = q.value; drawExplorerList(b); };
    const so = $(`#es-${b.id}`); if (so) so.onchange = () => { S.explore[b.id].sort = so.value; drawExplorerList(b); };
    $$("button[data-f]", $(`#ep-${b.id}`) || document.createElement("div")).forEach((x) => (x.onclick = () => { S.explore[b.id].f = x.dataset.f; drawExplorerList(b); }));
    $(`[data-fit="${b.id}"]`).onclick = () => { const bb = layer.getBounds(); if (bb.isValid()) m.flyToBounds(bb, { padding: [30, 30], duration: 0.6 }); };
    $(`[data-zin="${b.id}"]`).onclick = () => m.zoomIn();
    $(`[data-zout="${b.id}"]`).onclick = () => m.zoomOut();
    drawExplorerList(b);
  }
  function focusExplorer(b, key, fly) {
    const ds = b.dataset, r = rowByKey(ds, key), o = S.maps[b.id];
    if (!r || !o) return;
    S.selection[ds] = key;
    refreshDataset(ds);
    o.markers.forEach((lyr, k) => { const on = k === String(key); if (lyr.getElement && lyr.getElement()) lyr.getElement().firstElementChild?.classList.toggle("cp-on", on); });
    const lyr = o.markers.get(String(key));
    const ll = lyr.getLatLng ? lyr.getLatLng() : lyr.getBounds().getCenter();
    if (fly) { lyr.getLatLng ? o.map.flyTo(ll, Math.max(o.map.getZoom(), 13), { duration: 0.7 }) : o.map.flyToBounds(lyr.getBounds(), { padding: [40, 40], duration: 0.7 }); }
    const c = b.badge ? (b.badges[String(r[b.badge])] || "var(--cp-primary)") : "var(--cp-primary)";
    L.popup({ className: "cp-float", closeButton: false, offset: [0, -18], autoPanPadding: [380, 40] }).setLatLng(ll)
      .setContent(`<div class="flex items-center gap-3"><span class="grid h-10 w-10 shrink-0 place-items-center rounded-full" style="background:color-mix(in srgb, ${c} 20%, white);color:${c}">${icon(b.icon, "h-5 w-5")}</span><span class="leading-tight"><span class="block text-[15px] font-bold">${num(r[b.title_col])}</span><span class="block text-xs text-zinc-500">${b.popup.map((p) => num(r[p])).join(" · ")}</span></span></div>`).openOn(o.map);
    const d = $(`#ed-${b.id}`);
    d.innerHTML = `<div class="flex items-start justify-between gap-3"><div class="min-w-0"><h3 class="truncate text-2xl font-bold tracking-tight text-zinc-900 dark:text-white">${num(r[b.title_col])}</h3><div class="mt-2">${badgeHtml(b, r[b.badge])}</div></div><button data-x class="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-zinc-100 text-zinc-600 hover:bg-zinc-200 dark:bg-zinc-800 dark:text-zinc-300" aria-label="${esc(ui("close"))}">${icon("x", "h-4 w-4")}</button></div>
      <dl class="mt-5 grid grid-cols-2 gap-x-5 gap-y-4 border-b border-zinc-200 pb-5 dark:border-zinc-800">${b.details.map((c) => `<div class="min-w-0"><dt class="text-xs text-zinc-500">${esc(colName(ds, c))}</dt><dd class="mt-0.5 break-words font-medium text-zinc-900 dark:text-zinc-100">${num(r[c])}</dd></div>`).join("")}</dl>
      <p class="mt-4 flex items-center gap-2 text-xs text-zinc-500">${icon("map-pin", "h-4 w-4")}${num(ll.lat, 5)}, ${num(ll.lng, 5)}</p>`;
    d.classList.remove("hidden");
    $("[data-x]", d).onclick = () => { d.classList.add("hidden"); o.map.closePopup(); S.selection[ds] = null; refreshDataset(ds); };
    const card = $(`#el-${b.id} button[data-key="${CSS.escape(String(key))}"]`); if (card) card.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
  function blockCallout(b) {
    const T = { info: ["#38bdf8", "info"], success: ["#4ade80", "circle-check"], warning: ["#facc15", "alert"], danger: ["#f87171", "octagon-x"], tip: ["var(--cp-primary)", "lightbulb"] }[b.tone] || ["#38bdf8", "info"];
    return `<div class="flex gap-3 rounded-2xl border p-4" style="border-color:color-mix(in srgb, ${T[0]} 45%, transparent);background:color-mix(in srgb, ${T[0]} 9%, transparent)"><span class="mt-0.5 shrink-0" style="color:${T[0]}">${icon(b.icon || T[1], "h-5 w-5")}</span><div class="min-w-0">${b.title ? `<p class="font-semibold text-zinc-900 dark:text-white">${esc(tr(b.title))}</p>` : ""}<div class="cp-prose text-sm text-zinc-600 dark:text-zinc-300">${b.html[S.lang] ?? b.html[APP.lang]}</div></div></div>`;
  }
  function blockProgress(b) {
    return `<div class="${CARD} p-5">${b.title ? `<h2 class="mb-4 font-semibold text-zinc-900 dark:text-white">${esc(tr(b.title))}</h2>` : ""}<ul class="space-y-3.5">${b.items.map((it) => { const pct = Math.max(0, Math.min(100, 100 * it.value / (it.max || 100)));
      return `<li><div class="mb-1.5 flex items-center justify-between gap-2 text-sm"><span class="flex items-center gap-2">${it.icon ? icon(it.icon, "h-4 w-4 text-zinc-400") : ""}${esc(tr(it.label))}</span><span class="font-semibold tabular-nums">${num(it.value)}${it.unit ? " " + esc(tr(it.unit)) : ""}</span></div><div class="h-2 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800"><div class="h-full rounded-full ${it.color ? "" : "cp-bar"}" style="width:${pct.toFixed(1)}%;${it.color ? "background:" + esc(it.color) : ""}"></div></div></li>`; }).join("")}</ul></div>`;
  }
  function blockStrip(b) {
    return `<div class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl px-1 text-sm text-zinc-500">${b.items.map((it, i) => `${i ? '<span class="text-zinc-400">•</span>' : ""}<span class="inline-flex items-center gap-1.5">${it.icon ? icon(it.icon, "h-4 w-4") : ""}<b class="font-semibold text-zinc-800 tabular-nums dark:text-zinc-100">${typeof it.value === "number" ? num(it.value) : esc(tr(it.value))}</b> ${esc(tr(it.label))}</span>`).join("")}</div>`;
  }
  const RENDER = { explorer: blockExplorer, callout: blockCallout, progress: blockProgress, strip: blockStrip, map: blockMap, kpis: blockKpis, chart: blockChart, table: blockTable, ranking: blockRanking, html: blockHtml, image: blockImage, frame: blockFrame };

  function renderPages() {
    $("#cp-main").innerHTML = APP.pages.map((p) => `<section id="page-${p.id}" class="cp-page"><div class="grid grid-cols-12 gap-4 sm:gap-5">${p.intro && APP.layout === "topbar" ? `<div class="col-span-12"><h1 class="text-2xl font-bold text-zinc-900 dark:text-white">${esc(tr(p.title))}</h1><p class="mt-1 max-w-3xl text-zinc-500">${esc(tr(p.intro))}</p></div>` : ""}${p.blocks.map((b, i) => `<div class="cp-block min-w-0 ${WIDTH[b.width] || WIDTH.full}" style="--i:${i}">${RENDER[b.type](b)}</div>`).join("")}</div></section>`).join("");
    $("#cp-footer").innerHTML = APP.footer ? (APP.footer[S.lang] ?? APP.footer[APP.lang]) : "";
  }

  // ------------------------------------------------------------------ maps
  function initMap(b) {
    const el = $(`#m-${b.id}`);
    const m = L.map(el, { zoomControl: true, attributionControl: true });
    const base = baseTiles().addTo(m);
    L.control.scale({ imperial: false, position: "topright" }).addTo(m);
    const layer = L.geoJSON(DS[b.dataset].data, {
      pointToLayer: (f, ll) => L.circleMarker(ll, { radius: b.radius || 7 }),
      onEachFeature: (f, l) => {
        l.on({ mouseover: (e) => { e.target.setStyle({ weight: 2.5, color: isDark() ? "#f8fafc" : "#0f172a" }); e.target.bringToFront && e.target.bringToFront(); },
          mouseout: () => restyleMap(b), click: () => select(b.dataset, f.properties[DS[b.dataset].key], b) });
      },
    }).addTo(m);
    S.maps[b.id] = { map: m, layer, base, block: b, fitted: false };
    watchSize(el, b.id);
    if (b.sidebar) wireSidebar(b);
    restyleMap(b);
  }
  function watchSize(el, id) {
    // Tailwind's CDN build styles the page a moment after Leaflet starts: refit when the map gets its size
    new ResizeObserver(() => { const o = S.maps[id]; if (!o || !el.clientWidth || !el.clientHeight) return; o.map.invalidateSize(); if (!o.fitted) fitMap(id); }).observe(el);
  }
  function fitMap(id) { const o = S.maps[id]; if (!o) return; const el = o.map.getContainer(); if (!el.clientWidth || !el.clientHeight) return; o.map.invalidateSize(); if (!o.fitted) { const bb = o.layer.getBounds(); if (bb.isValid()) o.map.fitBounds(bb, { padding: [12, 12] }); o.fitted = true; } }
  function restyleMap(b) {
    const o = S.maps[b.id]; if (!o) return;
    const st = styleState(b), sel = S.selection[b.dataset], key = DS[b.dataset].key;
    o.layer.eachLayer((l) => {
      const p = l.feature.properties, on = sel != null && String(p[key]) === String(sel);
      l.setStyle({ fillColor: st.color(p), fillOpacity: b.fill_opacity, color: on ? (isDark() ? "#f8fafc" : "#0f172a") : "#ffffff", weight: on ? 3 : (l.feature.geometry.type.includes("Point") ? 1 : 1.1), opacity: 1 });
      if (on && l.bringToFront) l.bringToFront();
      const tip = [`<b>${esc(label(b.dataset, p))}</b>`].concat((b.tooltip.length ? b.tooltip : [st.v]).filter((c) => c !== DS[b.dataset].label).map((c) => `${esc(colName(b.dataset, c))} : ${num(p[c])}`)).join("<br>");
      l.bindTooltip(tip, { sticky: true, className: "cp-tip", direction: "top" });
    });
    if (b.legend) $(`#lg-${b.id}`).innerHTML = `<div class="mb-1.5 font-semibold text-zinc-900 dark:text-white">${esc(colName(b.dataset, st.v))}</div>` +
      st.legend.map(([t, c]) => `<div class="flex items-center gap-2"><span class="h-3 w-4 shrink-0 rounded-sm border border-black/10" style="background:${c}"></span><span>${esc(t)}</span></div>`).join("");
    drawLayers(b);
  }
  function wireSidebar(b) {
    const v = $(`#v-${b.id}`); if (v) { v.value = currentVar(b.dataset, b.column); v.onchange = () => { S.variable[b.dataset] = v.value; refreshDataset(b.dataset); }; }
    const s = $(`#s-${b.id}`);
    const paint = () => $$("button", s).forEach((x) => (x.className = "rounded-md py-1.5 " + (x.dataset.s === (S.scheme[b.id] || b.scheme) ? "bg-white font-semibold shadow-sm dark:bg-zinc-700" : "text-zinc-500")));
    if (s) { $$("button", s).forEach((x) => (x.onclick = () => { S.scheme[b.id] = x.dataset.s; paint(); restyleMap(b); })); paint(); }
    const k = $(`#k-${b.id}`); if (k) k.oninput = () => { S.k[b.id] = +k.value; $(`#kv-${b.id}`).textContent = k.value; restyleMap(b); };
    const q = $(`#q-${b.id}`); if (q) q.onchange = () => { const r = rows(b.dataset).find((x) => String(label(b.dataset, x)).toLowerCase() === q.value.toLowerCase()); if (r) zoomTo(b.dataset, r[DS[b.dataset].key]); };
  }
  function drawLayers(b) {
    const box = $(`#ly-${b.id}`); if (!box) return;
    const o = S.maps[b.id];
    const items = [{ name: tr(b.name || b.dataset), layer: o.layer, color: "var(--cp-primary)" }].concat(S.extra.map((x) => ({ name: x.name, layer: x.layers[b.id], color: x.color })));
    box.innerHTML = items.map((x, i) => `<label class="flex cursor-pointer items-center gap-2"><input type="checkbox" data-i="${i}" ${o.map.hasLayer(x.layer) ? "checked" : ""} style="accent-color:var(--cp-primary)"><span class="h-3 w-3 rounded-sm" style="background:${x.color}"></span><span class="truncate">${esc(x.name)}</span></label>`).join("");
    $$("input", box).forEach((cb) => (cb.onchange = () => { const x = items[+cb.dataset.i]; cb.checked ? x.layer.addTo(o.map) : o.map.removeLayer(x.layer); }));
  }

  // ------------------------------------------------------------------ charts, rankings, tables
  function chartRows(b) {
    const y = b.y || currentVar(b.dataset);
    let r = rows(b.dataset).filter((x) => typeof x[y] === "number" && isFinite(x[y]));
    if (b.sort) r = r.slice().sort((a, c) => c[y] - a[y]);
    if (b.top) r = r.slice(0, b.top);
    return { y, r };
  }
  function drawChart(b) {
    const { y, r } = chartRows(b), dark = isDark(), sel = S.selection[b.dataset], key = DS[b.dataset].key;
    const mapBlock = APP.linkedMap[b.dataset];
    const st = mapBlock ? styleState(mapBlock, y) : null;
    $(`#ct-${b.id}`).textContent = tr(b.title) || colName(b.dataset, y);
    const labels = r.map((x) => String(b.x ? x[b.x] : label(b.dataset, x)));
    const base = b.color || getComputedStyle(document.documentElement).getPropertyValue("--cp-primary").trim();
    const colorsList = r.map((x) => (sel != null && String(x[key]) === String(sel)) ? getComputedStyle(document.documentElement).getPropertyValue("--cp-accent").trim() : (st && !st.cat && b.kind === "bar" ? st.color(x) : base));
    const pie = b.kind === "pie" || b.kind === "doughnut";
    const pal = palette(b.cmap || "Set2", Math.min(9, Math.max(3, r.length)));
    const grid = dark ? "#1e293b" : "#eef2f7", tick = dark ? "#94a3b8" : "#64748b";
    const horizontal = b.horizontal ?? (b.kind === "bar" && r.length > 6);
    const cfg = {
      type: b.kind,
      data: { labels, datasets: [{ label: colName(b.dataset, y), data: r.map((x) => x[y]), backgroundColor: pie ? r.map((_, i) => pal[i % pal.length]) : (b.kind === "line" ? base + "33" : colorsList), borderColor: b.kind === "line" ? base : (pie ? (dark ? "#0f172a" : "#fff") : colorsList), borderWidth: b.kind === "line" ? 2.5 : (pie ? 2 : 0), borderRadius: b.kind === "bar" ? 6 : 0, fill: b.kind === "line", tension: 0.3, pointRadius: b.kind === "line" ? 3 : 0 }] },
      options: {
        indexAxis: horizontal ? "y" : "x", maintainAspectRatio: false, animation: { duration: 250 },
        locale: LOCALE[S.lang] || S.lang,
        plugins: { legend: { display: pie, position: "right", labels: { color: tick } }, tooltip: { callbacks: { label: (c) => ` ${num(c.raw)}` } } },
        scales: pie ? {} : { x: { grid: { color: horizontal ? grid : "transparent" }, ticks: { color: tick } }, y: { grid: { color: horizontal ? "transparent" : grid }, ticks: { color: tick } } },
        onClick: (e, el) => { if (b.linked && el.length) select(b.dataset, r[el[0].index][key], null); },
      },
    };
    if (S.charts[b.id]) S.charts[b.id].destroy();
    S.charts[b.id] = new Chart($(`#c-${b.id}`), cfg);
  }
  function drawRanking(b) {
    const y = b.column || currentVar(b.dataset), key = DS[b.dataset].key, sel = S.selection[b.dataset];
    const r = rows(b.dataset).filter((x) => typeof x[y] === "number").sort((a, c) => (b.ascending ? a[y] - c[y] : c[y] - a[y])).slice(0, b.n);
    const max = Math.max(...r.map((x) => Math.abs(x[y])), 1e-12);
    $(`#rt-${b.id}`).textContent = tr(b.title) || `${ui("ranking")} · ${colName(b.dataset, y)}`;
    $(`#r-${b.id}`).innerHTML = r.map((x, i) => `<li><button data-key="${esc(x[key])}" class="w-full rounded-lg px-2 py-1 text-start hover:bg-zinc-50 dark:hover:bg-zinc-800 ${sel != null && String(x[key]) === String(sel) ? "bg-zinc-100 dark:bg-zinc-800" : ""}">
      <div class="flex justify-between gap-2"><span class="truncate"><span class="me-2 text-zinc-400">${i + 1}</span>${esc(label(b.dataset, x))}</span><b class="tabular-nums">${num(x[y])}</b></div>
      <div class="mt-1 h-1.5 rounded-full bg-zinc-100 dark:bg-zinc-800"><div class="cp-bar h-full rounded-full" style="width:${(100 * Math.abs(x[y]) / max).toFixed(1)}%"></div></div></button></li>`).join("");
    $$("button[data-key]", $(`#r-${b.id}`)).forEach((x) => (x.onclick = () => select(b.dataset, x.dataset.key, null)));
  }
  function drawTable(b) {
    const t = S.tables[b.id] || (S.tables[b.id] = { sort: null, dir: 1, page: 0 });
    const cols = b.columns, key = DS[b.dataset].key, sel = S.selection[b.dataset];
    $(`#th-${b.id}`).innerHTML = cols.map((c) => `<th scope="col" data-sort="${esc(c)}" class="px-4 py-3 font-semibold">${esc(colName(b.dataset, c))} ${t.sort === c ? (t.dir > 0 ? "▲" : "▼") : ""}</th>`).join("");
    $$("th[data-sort]", $(`#th-${b.id}`)).forEach((th) => (th.onclick = () => { const c = th.dataset.sort; t.dir = t.sort === c ? -t.dir : 1; t.sort = c; drawTable(b); }));
    const q = (($(`#tq-${b.id}`) || {}).value || "").toLowerCase();
    let r = rows(b.dataset).filter((x) => !q || cols.some((c) => String(x[c] ?? "").toLowerCase().includes(q)));
    if (t.sort) r = r.slice().sort((a, c) => { const A = a[t.sort], C = c[t.sort]; return (typeof A === "number" && typeof C === "number" ? A - C : String(A ?? "").localeCompare(String(C ?? ""), S.lang)) * t.dir; });
    const size = b.page_size || r.length || 1, pages = Math.max(1, Math.ceil(r.length / size));
    t.page = Math.min(t.page, pages - 1);
    const view = r.slice(t.page * size, t.page * size + size);
    $(`#tb-${b.id}`).innerHTML = view.map((x) => `<tr data-key="${esc(x[key])}" class="cursor-pointer hover:bg-zinc-50 dark:hover:bg-zinc-800/60 ${sel != null && String(x[key]) === String(sel) ? "bg-zinc-100 dark:bg-zinc-800" : ""}">${cols.map((c, i) => `<td class="px-4 py-2.5 ${i === 0 ? "font-medium" : ""} ${typeof x[c] === "number" ? "tabular-nums" : ""}">${num(x[c])}</td>`).join("")}</tr>`).join("") ||
      `<tr><td colspan="${cols.length}" class="px-4 py-6 text-center text-zinc-500">${esc(ui("empty"))}</td></tr>`;
    $$("tr[data-key]", $(`#tb-${b.id}`)).forEach((x) => (x.onclick = () => select(b.dataset, x.dataset.key, null)));
    const tf = $(`#tf-${b.id}`);
    tf.innerHTML = `<span>${num(r.length)} ${esc(ui("rows"))}</span>` + (pages > 1 ? `<span class="flex items-center gap-1"><button data-p="-1" class="${GHOST} !px-2 !py-1">‹</button>${t.page + 1} / ${pages}<button data-p="1" class="${GHOST} !px-2 !py-1">›</button></span>` : "");
    $$("button[data-p]", tf).forEach((x) => (x.onclick = () => { t.page = Math.max(0, Math.min(pages - 1, t.page + +x.dataset.p)); drawTable(b); }));
  }
  function download(b, fmt) {
    const cols = b.columns, r = rows(b.dataset);
    let text, type;
    if (fmt === "csv") { text = [cols.join(","), ...r.map((x) => cols.map((c) => JSON.stringify(x[c] ?? "")).join(","))].join("\n"); type = "text/csv"; }
    else if (fmt === "geojson" && DS[b.dataset].kind === "geo") { text = JSON.stringify(DS[b.dataset].data); type = "application/geo+json"; }
    else { text = JSON.stringify(r, null, 1); type = "application/json"; fmt = "json"; }
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob(["\ufeff" + text], { type })), download: `${b.dataset}.${fmt}` });
    document.body.appendChild(a); a.click(); a.remove();
  }

  // ------------------------------------------------------------------ selection and modals
  function forBlocks(type, fn, dsId) { APP.pages.forEach((p) => p.blocks.forEach((b) => { if (b.type === type && (!dsId || b.dataset === dsId)) fn(b); })); }
  function refreshDataset(dsId) {
    forBlocks("map", restyleMap, dsId); forBlocks("chart", drawChart, dsId); forBlocks("ranking", drawRanking, dsId); forBlocks("table", drawTable, dsId);
    forBlocks("explorer", drawExplorerList, dsId);
  }
  function select(dsId, key, fromMap) {
    S.selection[dsId] = key;
    refreshDataset(dsId);
    const m = fromMap || APP.linkedMap[dsId];
    if (m && m.on_click === "modal") featureModal(dsId, key, m);
    else if (m && m.on_click === "zoom") zoomTo(dsId, key);
    else if (!m) { let ex = null; forBlocks("explorer", (b) => (ex = ex || b), dsId);
      if (ex) { const page = APP.pages.find((p) => p.blocks.includes(ex)); if (page && currentPage() !== page.id) location.hash = page.id; setTimeout(() => { fitMap(ex.id); focusExplorer(ex, key, true); }, 90); } }
  }
  function zoomTo(dsId, key) {
    const mb = APP.linkedMap[dsId]; if (!mb) return;
    const page = APP.pages.find((p) => p.blocks.some((b) => b.id === mb.id));
    if (page && currentPage() !== page.id) location.hash = page.id;
    setTimeout(() => { fitMap(mb.id); const o = S.maps[mb.id]; o.layer.eachLayer((l) => { if (String(l.feature.properties[DS[dsId].key]) === String(key)) { l.getBounds ? o.map.fitBounds(l.getBounds(), { padding: [30, 30], maxZoom: 12 }) : o.map.setView(l.getLatLng(), 11); } }); }, 80);
  }
  function featureModal(dsId, key, mb) {
    const r = rowByKey(dsId, key); if (!r) return;
    const v = currentVar(dsId, mb.column), cols = (mb.popup_columns.length ? mb.popup_columns : DS[dsId].columns).filter((c) => c !== DS[dsId].label);
    const vals = rows(dsId).map((x) => x[v]).filter((x) => typeof x === "number");
    const mean = vals.reduce((a, c) => a + c, 0) / (vals.length || 1), max = Math.max(...vals.map(Math.abs), 1e-12);
    $("#cp-feature-title").textContent = label(dsId, r);
    $("#cp-feature-kicker").textContent = tr(mb.name || dsId);
    $("#cp-feature-body").innerHTML = `<div class="grid grid-cols-2 gap-3">${cols.map((c) => `<div class="rounded-xl bg-zinc-50 p-3 dark:bg-zinc-800 ${c === v ? "cp-ring-primary" : ""}"><div class="text-xs text-zinc-500">${esc(colName(dsId, c))}</div><div class="text-lg font-semibold tabular-nums text-zinc-900 dark:text-white">${num(r[c])}</div></div>`).join("")}</div>` +
      (typeof r[v] === "number" ? `<div class="mt-5"><p class="mb-2 text-sm text-zinc-500">${esc(colName(dsId, v))} : ${num(r[v])} · ${esc(ui("mean"))} : ${num(mean)}</p><div class="h-2.5 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800"><div class="cp-bar h-full rounded-full" style="width:${(100 * Math.abs(r[v]) / max).toFixed(1)}%"></div></div></div>` : "");
    $("#cp-feature-zoom").onclick = () => { closeModal("cp-feature"); zoomTo(dsId, key); };
    openModal("cp-feature");
  }
  function modalShell(id, title, body, footer, wide) {
    return `<dialog id="${id}" class="m-auto w-[min(${wide ? 760 : 560}px,92vw)] rounded-2xl bg-white p-0 text-zinc-800 shadow-2xl dark:bg-zinc-900 dark:text-zinc-200" aria-labelledby="${id}-title">
      <div class="p-6"><div class="flex items-start justify-between gap-4"><div>${title}</div><button class="${GHOST} !p-2" data-close="${id}" aria-label="${esc(ui("close"))}">${icon("x", "h-5 w-5")}</button></div>${body}${footer || ""}</div></dialog>`;
  }
  function renderModals() {
    let h = modalShell("cp-feature", `<p id="cp-feature-kicker" class="cp-text-primary text-xs font-semibold uppercase tracking-wide"></p><h3 id="cp-feature-title" class="text-2xl font-bold text-zinc-900 dark:text-white"></h3>`, `<div id="cp-feature-body" class="mt-5"></div>`,
      `<div class="mt-6 flex justify-end gap-2"><button class="${GHOST}" data-close="cp-feature">${esc(ui("close"))}</button><button id="cp-feature-zoom" class="${BTN} cp-bg-primary text-white hover:opacity-90">${icon("search", "h-4 w-4")}${esc(ui("zoom"))}</button></div>`);
    APP.modals.forEach((m) => (h += modalShell(m.id, `<h3 id="${m.id}-title" class="text-xl font-bold text-zinc-900 dark:text-white">${esc(tr(m.title))}</h3>`, `<div class="cp-prose mt-4 max-h-[65vh] overflow-y-auto" data-i18n-html="${m.id}">${m.html[S.lang] ?? m.html[APP.lang]}</div>`, "", m.wide)));
    if (APP.upload) h += modalShell("cp-upload", `<h3 class="text-xl font-bold text-zinc-900 dark:text-white">${esc(tr(APP.uploadLabel) || ui("addData"))}</h3>`,
      `<p class="mt-3 text-sm text-zinc-500">${esc(ui("addHelp"))}</p>
      <label id="cp-drop" class="mt-4 flex h-40 cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-zinc-300 text-sm transition hover:bg-zinc-50 dark:border-zinc-700 dark:hover:bg-zinc-800">${icon("upload", "h-8 w-8 cp-text-primary")}<span>${esc(ui("drop"))}</span><span class="text-xs text-zinc-400">.geojson · .json · .csv (lat, lon)</span><input id="cp-file" type="file" accept=".geojson,.json,.csv" class="hidden"></label>
      <div class="mt-4"><label class="${LABEL}" for="cp-lname">${esc(ui("layerName"))}</label><input id="cp-lname" class="${FIELD}"></div>`);
    $("#cp-modals").innerHTML = h;
    $$("[data-close]").forEach((b) => (b.onclick = () => closeModal(b.dataset.close)));
    $$("dialog").forEach((d) => d.addEventListener("click", (e) => { if (e.target === d) d.close(); }));
    if (APP.upload) wireUpload();
  }
  function openModal(id) { const d = document.getElementById(id); d && d.showModal(); }
  function closeModal(id) { const d = document.getElementById(id); d && d.close(); }
  function toast(msg) { const t = $("#cp-toast"); $("#cp-toast-msg").textContent = msg; t.classList.remove("cp-toast-hide"); clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.add("cp-toast-hide"), 3200); }
  function countUp(el) {
    const end = parseFloat(el.dataset.count); if (!isFinite(end) || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t0 = performance.now(), dur = 900, dec = Number.isInteger(end) ? 0 : 2;
    const step = (t) => { const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3); el.textContent = num(+(end * e).toFixed(dec), dec || undefined); if (p < 1) requestAnimationFrame(step); else el.textContent = num(end); };
    requestAnimationFrame(step);
  }

  // ------------------------------------------------------------------ upload
  const EXTRA_COLORS = ["#e4572e", "#f3a712", "#2a9d8f", "#9b5de5", "#3a86ff", "#ef476f"];
  function parseCSV(text) {
    const lines = text.replace(/^\ufeff/, "").trim().split(/\r?\n/), sep = (lines[0].match(/;/g) || []).length > (lines[0].match(/,/g) || []).length ? ";" : ",";
    const head = lines[0].split(sep).map((s) => s.trim().replace(/^"|"$/g, "")), low = head.map((h) => h.toLowerCase());
    const la = low.findIndex((h) => ["lat", "latitude", "y"].includes(h)), lo = low.findIndex((h) => ["lon", "lng", "long", "longitude", "x"].includes(h));
    if (la < 0 || lo < 0) throw new Error("lat/lon");
    return { type: "FeatureCollection", features: lines.slice(1).map((line) => { const c = line.split(sep).map((s) => s.trim().replace(/^"|"$/g, "")); const props = Object.fromEntries(head.map((h, i) => [h, isNaN(+c[i]) || c[i] === "" ? c[i] : +c[i]]));
      return { type: "Feature", properties: props, geometry: { type: "Point", coordinates: [parseFloat(c[lo].replace(",", ".")), parseFloat(c[la].replace(",", "."))] } }; }).filter((f) => isFinite(f.geometry.coordinates[0]) && isFinite(f.geometry.coordinates[1])) };
  }
  function addExtra(geojson, name) {
    const color = EXTRA_COLORS[S.extra.length % EXTRA_COLORS.length], layers = {};
    Object.values(S.maps).forEach((o) => {
      layers[o.block.id] = L.geoJSON(geojson, { style: { color, weight: 2, fillOpacity: 0.25 }, pointToLayer: (f, ll) => L.circleMarker(ll, { radius: 5, color: "#fff", weight: 1, fillColor: color, fillOpacity: 0.95 }),
        onEachFeature: (f, ly) => ly.bindPopup(Object.entries(f.properties || {}).slice(0, 12).map(([k, v]) => `<b>${esc(k)}</b> : ${num(v)}`).join("<br>")) }).addTo(o.map);
    });
    S.extra.push({ name, color, layers });
    Object.values(S.maps).forEach((o) => drawLayers(o.block));
    const first = Object.values(S.maps)[0];
    if (first) { const page = APP.pages.find((p) => p.blocks.some((b) => b.id === first.block.id)); location.hash = page.id; setTimeout(() => { fitMap(first.block.id); const bb = layers[first.block.id].getBounds(); if (bb.isValid()) first.map.fitBounds(bb, { padding: [20, 20], maxZoom: 13 }); }, 80); }
    closeModal("cp-upload"); toast(`${ui("added")} ${name} (${num(geojson.features ? geojson.features.length : 1)})`);
  }
  function readFile(file) {
    const name = $("#cp-lname").value.trim() || file.name.replace(/\.[^.]+$/, "");
    file.text().then((t) => { const gj = file.name.toLowerCase().endsWith(".csv") ? parseCSV(t) : JSON.parse(t); if (!gj || (!gj.features && !gj.type)) throw new Error("geojson"); addExtra(gj, name); })
      .catch(() => toast(ui("badFile")));
  }
  function wireUpload() {
    const drop = $("#cp-drop");
    $("#cp-file").onchange = (e) => e.target.files[0] && readFile(e.target.files[0]);
    ["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.style.borderColor = "var(--cp-primary)"; }));
    drop.addEventListener("dragleave", () => (drop.style.borderColor = ""));
    drop.addEventListener("drop", (e) => { e.preventDefault(); e.dataTransfer.files[0] && readFile(e.dataTransfer.files[0]); });
  }

  // ------------------------------------------------------------------ language, theme, routing
  function setLang(l) {
    S.lang = l;
    document.documentElement.lang = l;
    document.documentElement.dir = l === "ar" ? "rtl" : "ltr";
    document.title = tr(APP.title);
    const page = currentPage();
    Object.values(S.charts).forEach((c) => c.destroy()); S.charts = {};
    Object.values(S.maps).forEach((o) => o.map.remove()); S.maps = {};
    const extra = S.extra; S.extra = [];
    build();
    extra.forEach((x) => { const gj = Object.values(x.layers)[0].toGeoJSON(); addExtra(gj, x.name); });
    location.hash = page; route();
  }
  function toggleTheme() { setMode(isDark() ? "light" : "dark"); }
  function currentPage() { const id = (location.hash || "").slice(1); return APP.pages.some((p) => p.id === id) ? id : APP.pages[0]?.id; }
  function route() {
    const id = currentPage();
    $$(".cp-page").forEach((p) => p.classList.toggle("cp-active", p.id === "page-" + id));
    if (APP.layout !== "topbar" && route.last !== id) header();
    route.last = id;
    markNav();
    window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
    setTimeout(() => $$(`#page-${id} [data-count]`).forEach(countUp), 60);
    const page = APP.pages.find((p) => p.id === id);
    if (page) setTimeout(() => page.blocks.forEach((b) => { if (b.type === "map" || b.type === "explorer") fitMap(b.id); if (b.type === "chart" && S.charts[b.id]) S.charts[b.id].resize(); }), 40);
  }
  function build() {
    header(); renderPages(); renderModals();
    APP.pages.forEach((p) => p.blocks.forEach((b) => {
      if (b.type === "map") initMap(b);
      if (b.type === "explorer") initExplorer(b);
      if (b.type === "chart") drawChart(b);
      if (b.type === "ranking") drawRanking(b);
      if (b.type === "table") { drawTable(b); const q = $(`#tq-${b.id}`); if (q) q.oninput = () => { S.tables[b.id].page = 0; drawTable(b); }; $$("[data-dl]", $(`#th-${b.id}`).closest("div.rounded-2xl")).forEach((x) => (x.onclick = () => download(b, x.dataset.dl))); }
    }));
  }

  S.mode = APP.theme;
  try {
    const t = localStorage.getItem("cp-theme"); if (t && APP.themeToggle && ["light", "dark", "auto"].includes(t)) S.mode = t;
    const p = localStorage.getItem("cp-palette"); if (p && (APP.palettes || []).some((x) => x.id === p)) document.documentElement.dataset.cpPalette = p;
  } catch (e) { /* storage unavailable */ }
  document.documentElement.classList.toggle("dark", S.mode === "dark" || (S.mode === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches));
  if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => { if (S.mode === "auto") applyMode(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { $$("dialog[open]").forEach((d) => d.close()); closeAppearance(); } });
  window.addEventListener("hashchange", route);
  let iconTimer = null;
  new MutationObserver(() => { if (document.querySelector("i[data-lucide]")) { clearTimeout(iconTimer); iconTimer = setTimeout(refreshIcons, 0); } })
    .observe(document.body, { childList: true, subtree: true });
  $("#cp-loading").remove();
  build(); document.title = tr(APP.title); route();
  window.cartograpyApp = { state: S, select, zoomTo, setLang, openModal, closeModal, toast };
})();
