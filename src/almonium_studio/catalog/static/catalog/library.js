// The field holds every matching original, including those beyond the visible rows.
document.addEventListener("click", async function (event) {
  if (!event.target.closest("#copy-backlog")) return;
  const slugs = document.getElementById("library-slugs");
  const result = document.getElementById("copy-result");
  try {
    await navigator.clipboard.writeText(slugs.value);
    result.textContent = "Copied";
  } catch {
    slugs.hidden = false;
    slugs.select();
    result.textContent = "Select Copy to save the list";
  }
});

// A local forecast. Changing the quantity never submits work.
document.addEventListener("input", function (event) {
  const input = event.target;
  if (input.id !== "quota-requests") return;
  const amount = input.valueAsNumber;
  const valid = Number.isFinite(amount) && input.validity.valid;
  for (const cell of input.closest("details").querySelectorAll("[data-cost], [data-points]")) {
    const unit = cell.dataset.cost ?? cell.dataset.points;
    const prefix = cell.hasAttribute("data-cost") ? "~$" : "~";
    cell.textContent = valid ? prefix + (amount * Number(unit) / 100).toFixed(2) : "–";
  }
});
