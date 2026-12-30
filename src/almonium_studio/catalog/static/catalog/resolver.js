(function () {
  function mount() {
    const form = document.getElementById("resolve-form");
    if (!form || form.dataset.ready) return;
    form.dataset.ready = "true";
    const text = form.elements.text;
    const part = form.elements.part;
    const words = document.getElementById("resolve-words");
    function add(label, range) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "target";
      button.textContent = label;
      button.setAttribute("aria-pressed", String(part.value === range));
      button.onclick = () => {
        words.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === button)));
        part.value = range;
      };
      words.append(button);
    }
    function draw() {
      words.replaceChildren();
      add("All words", "");
      for (const match of text.value.matchAll(/[\p{L}\p{M}]+(?:['’-][\p{L}\p{M}]+)*/gu)) {
        const start = Array.from(text.value.slice(0, match.index)).length;
        add(match[0], start + "-" + (start + Array.from(match[0]).length));
      }
    }
    text.oninput = () => { part.value = ""; draw(); };
    draw();
  }
  document.addEventListener("live:refreshed", mount);
  mount();
})();
