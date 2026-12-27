// Selects apply on change; the sort is remembered per browser, so the list
// reopens the way its editor last sorted it. Each work row remembers whether
// it was left open, unless a filter opened it because an edition matched.
(function () {
  var SORT_KEY = "catalogue:sort";
  var OPEN_KEY = "catalogue:open";
  function read(key, fallback) {
    try { var value = localStorage.getItem(key); return value === null ? fallback : value; } catch (error) { return fallback; }
  }
  function write(key, value) {
    try { localStorage.setItem(key, value); } catch (error) { /* storage is a convenience */ }
  }
  function openState() {
    try { return JSON.parse(read(OPEN_KEY, "{}")) || {}; } catch (error) { return {}; }
  }
  function restore(root) {
    var state = openState();
    root.querySelectorAll("details[data-work]:not([data-matched])").forEach(function (row) {
      if (Object.prototype.hasOwnProperty.call(state, row.dataset.work)) row.open = state[row.dataset.work];
    });
  }
  function bind(root) {
    const form = root.querySelector(".catalogue-filters");
    const search = form.elements.q;
    const error = form.querySelector("[role=alert]");
    let results = root.querySelector(".catalogue-results");
    let timer, pending;
    // Keep the original table so clearing the search is instant.
    let previous = null;

    function query() {
      const params = new URLSearchParams(new FormData(form));
      for (const key of ["q", "lang", "level"]) {
        if (!params.get(key).trim()) params.delete(key);
      }
      return params;
    }
    const params = new URLSearchParams(location.search);
    if (!search.value && !params.has("page")) previous = { key: query().toString(), results };

    function show(next, filters, hash) {
      results.remove();
      results = next;
      if (filters.has("q")) form.after(results);
      else root.append(results);
      restore(results);
      // Mark applied filters as clean for live.js's unsaved-form check.
      search.defaultValue = search.value;
      for (const select of form.querySelectorAll("select")) {
        const selected = select.selectedIndex;
        for (const option of select.options) option.defaultSelected = option.index === selected;
      }
      for (const link of form.querySelectorAll(".catalogue-tab")) {
        const target = new URL(link.href).searchParams.get("tab");
        const active = !filters.has("q") && target === filters.get("tab");
        link.classList.toggle("is-active", active);
        if (active) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
        const tab = new URLSearchParams(filters);
        tab.delete("q");
        tab.delete("page");
        tab.set("tab", target);
        link.href = "?" + tab;
      }
      history.replaceState(null, "", "?" + filters + hash);
      if (hash) document.getElementById(hash.slice(1))?.scrollIntoView();
    }

    async function update(more) {
      clearTimeout(timer);
      pending?.abort();
      error.hidden = true;
      const filters = query();
      if (more?.searchParams.has("page")) filters.set("page", more.searchParams.get("page"));
      const key = filters.toString();
      if (previous?.key === key) {
        show(previous.results, filters, "");
        return;
      }
      const request = new AbortController();
      pending = request;
      form.setAttribute("aria-busy", "true");
      try {
        const response = await fetch(form.dataset.results + "?" + key, { signal: request.signal });
        if (!response.ok || response.redirected) throw new Error("Catalogue unavailable");
        const template = document.createElement("template");
        template.innerHTML = await response.text();
        if (request.signal.aborted || !root.isConnected) return;
        const next = template.content.querySelector(".catalogue-results");
        if (!next) throw new Error("Missing results");
        if (!filters.has("q") && !more) previous = { key, results: next };
        show(next, filters, more?.hash || "");
      } catch (e) {
        if (request.signal.aborted) return;
        error.textContent = "Couldn’t update books. Press Enter to retry or reload the page.";
        error.hidden = false;
      } finally {
        if (pending === request) form.removeAttribute("aria-busy");
      }
    }

    search.addEventListener("input", function (event) {
      clearTimeout(timer);
      pending?.abort();
      if (event.isComposing) return;
      if (search.value.trim()) timer = setTimeout(update, 180);
      else update();
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      update();
    });
    form.addEventListener("change", function (event) {
      if (!event.target.matches("select")) return;
      if (event.target.matches("[data-catalogue-sort]")) write(SORT_KEY, event.target.value);
      update();
    });
    root.addEventListener("click", function (event) {
      const link = event.target.closest(".work-table-foot a, .catalogue-tab, .work-table .empty a");
      if (!link || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const url = new URL(link.href);
      if (url.searchParams.has("page")) return update(url);
      search.value = "";
      form.elements.tab.value = url.searchParams.get("tab");
      if (link.closest(".empty")) {
        form.elements.lang.value = "";
        form.elements.level.value = "";
      }
      update();
    });
    const stored = read(SORT_KEY, "");
    const sort = form.elements.sort;
    if (!params.has("sort") && stored !== sort.value && Array.from(sort.options).some(o => o.value === stored)) {
      sort.value = stored;
      update(new URL(location.href));
    }
  }
  document.addEventListener("toggle", function (event) {
    var row = event.target;
    if (!row.matches || !row.matches("details[data-work]") || row.hasAttribute("data-matched")) return;
    var state = openState();
    state[row.dataset.work] = row.open;
    write(OPEN_KEY, JSON.stringify(state));
  }, true);
  bind(document.querySelector(".catalogue"));
  restore(document);
  // "Show N more" lands on the first work it added; #sync opens the promotion panel.
  var landing = location.hash && document.getElementById(location.hash.slice(1));
  if (landing) {
    if (landing.tagName === "DETAILS") landing.open = true;
    landing.scrollIntoView();
  }
  document.addEventListener("live:refreshed", function (event) {
    bind(event.detail.root);
    restore(event.detail.root);
  });
})();
