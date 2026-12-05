// Runs before the page is drawn, so a saved theme never flashes the other one first.
try {
  const t = JSON.parse(localStorage.getItem("cl:theme"));
  if (t) document.documentElement.dataset.theme = t;
} catch (e) {}
