/**
 * Royal Midnight default theme with optional Ivory contrast toggle.
 */
(function () {
  const STORAGE_KEY = "rosy_diary_royal_theme";
  const root = document.documentElement;

  function applyTheme(theme) {
    const resolved = theme === "ivory" ? "ivory" : "royal";
    root.setAttribute("data-theme", resolved);
    document.querySelectorAll(".theme-toggle-btn i").forEach((icon) => {
      icon.className = resolved === "royal" ? "bi bi-sun" : "bi bi-moon-stars";
    });
    document.querySelectorAll(".theme-label").forEach((label) => {
      label.textContent = resolved === "royal" ? "Ivory Mode" : "Royal Midnight";
    });
  }

  const saved = window.localStorage.getItem(STORAGE_KEY) || "royal";
  applyTheme(saved);

  document.querySelectorAll(".theme-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = root.getAttribute("data-theme") === "royal" ? "ivory" : "royal";
      applyTheme(next);
      window.localStorage.setItem(STORAGE_KEY, next);
    });
  });
})();
