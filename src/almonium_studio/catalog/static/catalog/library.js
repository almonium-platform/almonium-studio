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
