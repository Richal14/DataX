// Runs before first paint, so the page never flashes in the wrong theme. Dark unless the person chose light.
// Motion follows the device's reduced-motion setting until the person chooses for this site.
(function () {
  var stored = null, motion = null;
  try { stored = localStorage.getItem("datax.appearance"); motion = localStorage.getItem("datax.motion"); } catch (e) { /* storage blocked */ }
  document.documentElement.dataset.theme = stored === "light" ? "light" : "dark";
  if (motion !== "on" && motion !== "off") motion = matchMedia("(prefers-reduced-motion: reduce)").matches ? "off" : "on";
  document.documentElement.dataset.motion = motion;
})();
