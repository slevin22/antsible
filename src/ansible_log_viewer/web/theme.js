// Applies the remembered colors before anything is drawn. Loaded in the head, so it must stay
// small and must not wait for anything. Browser storage may be unavailable.

(() => {
  const root = document.documentElement;
  try {
    const { theme, scheme, accent } = JSON.parse(localStorage.getItem("antsible-colors") ?? "{}");
    if (["dark", "light"].includes(theme))                  root.dataset.theme  = theme;
    if (/^[a-z]+$/.test(scheme ?? ""))                      root.dataset.scheme = scheme;
    if (/^[a-z]+$/.test(accent ?? ""))                      root.dataset.accent = accent;
  } catch {
    root.dataset.theme = "dark";
  }
})();
