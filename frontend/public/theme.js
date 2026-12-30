// Runs before first paint, so the page never flashes in the wrong theme. Dark unless the person chose light.
// Motion plays for everyone, unless the person turned it off in Settings.
(function () {
  var stored = null, still = null;
  try { stored = localStorage.getItem("datax.appearance"); still = localStorage.getItem("datax.still"); } catch (e) { /* storage blocked */ }
  document.documentElement.dataset.theme = stored === "light" ? "light" : "dark";
  document.documentElement.dataset.motion = still ? "off" : "on";
})();
