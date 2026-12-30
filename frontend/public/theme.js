// Runs before first paint, so the page never flashes in the wrong theme. Dark unless the person chose light.
(function () {
  var stored = null;
  try { stored = localStorage.getItem("datax.appearance"); } catch (e) { /* storage blocked */ }
  document.documentElement.dataset.theme = stored === "light" ? "light" : "dark";
})();
