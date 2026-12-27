// Buttons and filters work on the open page: no form here loads the page again.
//
// Every form goes through this one listener. It is sent in the background, and the page's
// content is then replaced by what the server shows now. The place on the screen, the open
// panels, the focus and anything half typed in another form stay as they were, and what the
// server has to say appears in the corner. A view answers as it always did, with a redirect:
// one to this page refreshes it, one to another page goes there (catalog/middleware.py puts
// the address in a header, because a script cannot read a redirect).
//
// A panel with data-refresh names an address that draws it alone. After a button inside it
// only that is asked for, which is much faster than a page that counts every edition.
//
// Left to the browser: a form that carries a file, so that it shows the upload, and the
// reader's chapter and comparison lists, which open another text and start at its top.
(function () {
  "use strict";

  if (!window.fetch || !window.DOMParser) return;

  var sending = 0; // forms sent and not answered yet
  var latest = 0; // the newest page asked for; an older one is not shown over it
  var owed = null; // what to ask for once every form sent is answered: the page, or one panel
  var submitted = null; // the form pressed last, to hold it in place on the screen

  function main() { return document.querySelector("main.shell"); }

  // The same form, panel or field before and after a swap.

  function countedKeys(nodes, name) {
    var seen = {};
    var keys = new Map();
    nodes.forEach(function (node) {
      var base = name(node);
      seen[base] = (seen[base] || 0) + 1;
      keys.set(node, base + "#" + seen[base]);
    });
    return keys;
  }

  function formKeys(scope) {
    return countedKeys(scope.querySelectorAll("form"), function (form) {
      var parts = [form.getAttribute("action") || "", form.className];
      Array.prototype.forEach.call(form.elements, function (field) {
        if (field.type === "hidden" && field.name !== "csrfmiddlewaretoken") {
          parts.push(field.name + "=" + field.defaultValue);
        }
      });
      return parts.join("|");
    });
  }

  function panelKeys(scope) {
    return countedKeys(scope.querySelectorAll("details"), function (panel) {
      if (panel.id) return "#" + panel.id;
      var holder = panel.parentElement.closest("[id]");
      var summary = panel.querySelector("summary");
      // Numbers in a heading move with the work, and it is the same panel.
      var heading = summary ? summary.textContent.replace(/\d+/g, "").replace(/\s+/g, " ").trim() : "";
      return (holder ? holder.id : "") + "|" + panel.className + "|" + heading;
    });
  }

  function byKey(keys) {
    var found = new Map();
    keys.forEach(function (key, node) { found.set(key, node); });
    return found;
  }

  function isPost(form) { return (form.getAttribute("method") || "get").toLowerCase() === "post"; }

  function isTyped(field) {
    if (field.tagName === "SELECT") {
      var marked = Array.prototype.some.call(field.options, function (option) { return option.defaultSelected; });
      return Array.prototype.some.call(field.options, function (option, index) {
        return option.selected !== (marked || field.multiple ? option.defaultSelected : index === 0);
      });
    }
    if (field.type === "checkbox" || field.type === "radio") return field.checked !== field.defaultChecked;
    if (field.tagName !== "TEXTAREA" && field.tagName !== "INPUT") return false;
    if (/^(hidden|submit|button|file)$/.test(field.type)) return false;
    return field.value !== field.defaultValue;
  }

  // What the person left on the page, to be put back on the one that replaces it.
  function remember(scope) {
    var forms = formKeys(scope);
    var state = { panels: new Map(), fields: [], focus: null, anchor: null };
    panelKeys(scope).forEach(function (key, panel) {
      // A small panel that only holds the form just sent has done its work: the server says
      // whether it is open.
      var done = submitted && !panel.id && panel.contains(submitted) && panel.querySelectorAll("form").length === 1;
      state.panels.set(key, { open: panel.open, done: done });
    });
    forms.forEach(function (key, form) {
      var own = form.hasAttribute("data-sending");
      if (form === submitted && form.getClientRects().length) state.anchor = { key: key, top: form.getBoundingClientRect().top };
      Array.prototype.forEach.call(form.elements, function (field, index) {
        if (field === document.activeElement) state.focus = { key: key, index: index };
        if (!isPost(form) || !isTyped(field)) return;
        state.fields.push({
          key: key,
          index: index,
          name: field.name,
          own: own,
          value: field.value,
          checked: field.checked,
          selected: field.multiple
            ? Array.prototype.map.call(field.options, function (option) { return option.selected; })
            : null,
        });
      });
    });
    return state;
  }

  // refused: the server said no, so what was typed in the form sent is still wanted.
  function putBack(scope, state, refused) {
    var forms = byKey(formKeys(scope));
    panelKeys(scope).forEach(function (key, panel) {
      var was = state.panels.get(key);
      if (was && (!was.done || refused)) panel.open = was.open;
    });
    var changed = [];
    state.fields.forEach(function (kept) {
      if (kept.own && !refused) return;
      var form = forms.get(kept.key);
      var field = form && form.elements[kept.index];
      if (!field || field.name !== kept.name) return;
      if (field.type === "checkbox" || field.type === "radio") field.checked = kept.checked;
      else if (kept.selected && field.options) {
        Array.prototype.forEach.call(field.options, function (option, index) { option.selected = kept.selected[index]; });
      } else field.value = kept.value;
      if (!kept.own) changed.push(field);
    });
    if (state.focus) {
      var held = forms.get(state.focus.key);
      var target = held && held.elements[state.focus.index];
      if (target) target.focus({ preventScroll: true });
    }
    return { forms: forms, changed: changed };
  }

  // What the server says, in the corner: it is seen wherever on the page the button was.

  function say(text, tags) {
    var corner = document.querySelector(".toasts");
    if (!corner) {
      corner = document.createElement("div");
      corner.className = "toasts";
      corner.setAttribute("role", "status");
      document.body.appendChild(corner);
    }
    var lasting = /error|warning/.test(tags);
    var toast = document.createElement("div");
    toast.className = "message " + tags;
    if (/error/.test(tags)) toast.setAttribute("role", "alert");
    var words = document.createElement("span");
    words.textContent = text;
    var close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", "Dismiss");
    close.textContent = "×";
    close.addEventListener("click", function () { toast.remove(); });
    toast.append(words, close);
    corner.appendChild(toast);
    while (corner.children.length > 4) corner.firstElementChild.remove();
    if (!lasting) setTimeout(function () { toast.remove(); }, 7000);
  }

  // Prices follow these fields, and a limit typed but not sent yet is still saved.
  function tellChanged(fields) {
    fields.forEach(function (field) { field.dispatchEvent(new Event("change", { bubbles: true })); });
  }

  // Replaces only the panels the server drew, each by its id.
  function showParts(fresh, refused) {
    var changed = [];
    Array.prototype.slice.call(fresh.children).forEach(function (part) {
      var old = part.id && document.getElementById(part.id);
      if (!old) return;
      var state = remember(old);
      if (old.open) part.open = true;
      old.replaceWith(part);
      changed = changed.concat(putBack(part, state, refused).changed);
    });
    submitted = null;
    document.dispatchEvent(new CustomEvent("page:swapped", { detail: { part: true } }));
    tellChanged(changed);
  }

  // Puts the server's page in place of this one. Returns false when it is not a Studio page.
  // quiet: only say its messages. drawn: a form came back with what was typed and its faults.
  function show(markup, quiet, drawn) {
    var page = new DOMParser().parseFromString(markup, "text/html");
    var fresh = page.querySelector("main.shell");
    var now = main();
    if (!fresh || !now) return false;
    var refused = false;
    fresh.querySelectorAll(":scope > .message").forEach(function (message) {
      if (message.classList.contains("error")) refused = true;
      say(message.textContent, message.className.replace("message", "").trim());
      message.remove();
    });
    if (quiet) return true;
    if (fresh.hasAttribute("data-part")) { showParts(fresh, refused); return true; }

    var state = remember(now);
    var y = window.scrollY;
    // The page's own scripts have run and listen on the document: they stay.
    var scripts = Array.prototype.filter.call(now.children, function (node) { return node.tagName === "SCRIPT"; });
    Array.prototype.slice.call(now.childNodes).forEach(function (node) {
      if (scripts.indexOf(node) < 0) node.remove();
    });
    Array.prototype.slice.call(fresh.childNodes).forEach(function (node) {
      if (node.nodeName !== "SCRIPT") now.insertBefore(node, scripts[0] || null);
    });
    var bar = document.querySelector(".topbar");
    var freshBar = page.querySelector(".topbar");
    if (bar && freshBar) bar.replaceWith(freshBar);
    document.title = page.title;

    var back = putBack(now, state, refused && !drawn);
    submitted = null;
    var detail = { root: now.querySelector("[data-live]") || now };
    document.dispatchEvent(new CustomEvent("page:swapped", { detail: detail }));
    document.dispatchEvent(new CustomEvent("live:refreshed", { detail: detail }));
    tellChanged(back.changed);

    var anchor = state.anchor && back.forms.get(state.anchor.key);
    window.scrollTo(0, y);
    if (anchor && anchor.getClientRects().length) {
      window.scrollBy(0, anchor.getBoundingClientRect().top - state.anchor.top);
    }
    return true;
  }

  function release() {
    document.querySelectorAll("form[data-sending]").forEach(function (form) {
      form.removeAttribute("data-sending");
      form.removeAttribute("aria-busy");
    });
  }

  function owe(page, part) {
    // Two buttons of different panels: the whole page answers both.
    owed = { page: page, part: owed && owed.part !== part ? null : part };
  }

  function load(page, part) {
    var asked = ++latest;
    return fetch(part || page, { credentials: "same-origin" })
      .then(function (response) {
        if (response.redirected) { location.assign(page); return null; }
        if (!response.ok) throw new Error("page unavailable");
        return response.text();
      })
      .then(function (markup) {
        if (markup === null) return;
        // Another button was pressed meanwhile: its answer brings the newer page. The
        // messages are said now, since the server gives each of them once.
        if (sending) owe(page, part);
        if (!show(markup, asked !== latest || sending > 0)) location.assign(page);
      });
  }

  function refresh() {
    if (sending || !owed) return;
    var next = owed;
    owed = null;
    load(next.page, next.part)
      .catch(function () { say("It was done, but the page could not be refreshed. Reload it to see the change.", "error"); })
      .then(function () { if (!sending) release(); });
  }

  // The address to show after a redirect to this page: the redirect's own choice of chapter
  // or filter, or the filters the page has now when it names none.
  function samePage(target) {
    var url = new URL(target.search ? target.href : location.href);
    url.hash = location.hash;
    if (url.href !== location.href) history.replaceState(history.state, "", url.href);
    url.hash = "";
    return url.href;
  }

  function send(form, submitter, action) {
    submitted = form;
    sending += 1;
    var body = new FormData(form, submitter);
    var panel = form.closest("[data-refresh]");
    var part = panel ? panel.dataset.refresh : null;
    form.setAttribute("data-sending", "");
    form.setAttribute("aria-busy", "true");
    fetch(action, {
      method: "POST",
      body: body,
      credentials: "same-origin",
      headers: { "X-Studio-In-Place": "1" },
    })
      .then(function (response) {
        var where = response.headers.get("X-Studio-Location");
        if (where) {
          var target = new URL(where, action);
          if (target.origin === location.origin && target.pathname === location.pathname) owe(samePage(target), part);
          else location.assign(target.href);
          return null;
        }
        if (!response.ok) throw new Error(String(response.status));
        return response.text();
      })
      .then(function (markup) {
        // Drawn by the view itself: a form that came back with its faults marked.
        if (markup !== null && !show(markup, sending > 1, true)) throw new Error("unreadable");
      })
      .catch(function (error) {
        say(
          /^\d+$/.test(error.message)
            ? "Studio answered with an error (" + error.message + "). Reload the page to see whether it was done."
            : "Studio did not answer. Reload the page to see whether it was done.",
          "error"
        );
        form.removeAttribute("data-sending");
        form.removeAttribute("aria-busy");
      })
      .then(function () {
        sending -= 1;
        if (owed) refresh();
        else if (!sending) release();
      });
  }

  function filter(form, submitter, action) {
    var url = new URL(action);
    var chosen = new URLSearchParams();
    new FormData(form, submitter).forEach(function (value, name) { chosen.append(name, value); });
    url.search = chosen.toString();
    submitted = form;
    form.setAttribute("data-sending", "");
    form.setAttribute("aria-busy", "true");
    history.replaceState({ studioPage: true }, "", location.href);
    history.pushState({ studioPage: true }, "", url.href);
    load(url.href, null)
      .catch(function () { location.reload(); })
      .then(function () { if (!sending) release(); });
  }

  document.addEventListener("submit", function (event) {
    if (event.defaultPrevented) return; // refused at a confirmation, or the catalogue's own search
    var form = event.target;
    var submitter = event.submitter;
    if (form.enctype === "multipart/form-data" || form.hasAttribute("target") || !main() || !main().contains(form)) return;
    // Read as attributes: a field named "action" or "target" hides the form's own property.
    var action = new URL(
      (submitter && submitter.getAttribute("formaction")) || form.getAttribute("action") || location.href,
      location.href
    );
    action.hash = "";
    if (action.origin !== location.origin) return;
    if (!isPost(form) && action.pathname !== location.pathname) return;
    event.preventDefault();
    if (form.hasAttribute("data-sending")) return; // pressed twice
    (isPost(form) ? send : filter)(form, submitter, action.href);
  });

  // Back and forward between filters chosen here.
  window.addEventListener("popstate", function (event) {
    if (!event.state || !event.state.studioPage) return;
    load(location.href, null).catch(function () { location.reload(); });
  });
})();
