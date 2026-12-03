// Applies the remembered colors before anything is drawn. Loaded in the head, so it must stay
// small and must not wait for anything. Browser storage may be unavailable.
//
// It also applies an organization's accent (its own, or the one a person chose for it), in
// every scheme: the accent's hue and chroma are kept, and its lightness moved (in OKLCH) until
// it reads at 4.5:1 or better on every surface of the scheme, so a custom color never costs
// contrast. The scheme's surfaces, lines and text turn with it: each by the angle from the
// scheme's own accent to this one, its lightness kept (so contrast holds), so the scheme keeps
// its harmony around the new accent. Status colors keep their meaning and do not turn.
// ``window.antsibleAccent.apply(hex)`` does the same later, as choices change.

(() => {
  const root = document.documentElement;
  try {
    const { theme, scheme } = JSON.parse(localStorage.getItem("antsible-colors") ?? "{}");
    // Light unless dark was chosen: Professional, the default scheme, was designed light first.
    root.dataset.theme = theme === "dark" ? "dark" : "light";
    if (/^[a-z]+$/.test(scheme ?? ""))                      root.dataset.scheme = scheme;
  } catch {
    root.dataset.theme = "light";
  }
  // The page bar's layout (navbar.js): slim, a side bar, or across the top.
  try {
    const nav = localStorage.getItem("antsible-nav");
    if (nav === "side" || nav === "top") root.dataset.nav = nav;
  } catch {
    // Slim, as it is by default.
  }

  const SURFACES = ["--page", "--panel", "--raised"];
  // The colors that turn with the accent: everything but the status colors.
  const TURNING  = [...SURFACES, "--line", "--edge", "--text", "--muted"];
  const HEX = /^#[0-9a-f]{6}$/i;
  const toLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  const toGamma  = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
  const rgbOf = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255);
  const luminance = (rgb) => rgb.map(toLinear).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);

  function toOklch([r, g, b]) {
    const [lr, lg, lb] = [r, g, b].map(toLinear);
    const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
    const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
    const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
    const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
    const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
    const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
    return [L, Math.hypot(A, B), Math.atan2(B, A)];
  }

  // OKLCH to sRGB, reducing chroma until the color fits.
  function fromOklch(L, C, h) {
    for (let c = C; c >= 0; c -= 0.005) {
      const A = c * Math.cos(h), B = c * Math.sin(h);
      const l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3;
      const m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3;
      const s = (L - 0.0894841775 * A - 1.291485548 * B) ** 3;
      const rgb = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                   -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                   -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
      if (rgb.every((v) => v >= -0.0005 && v <= 1.0005)) return rgb.map((v) => toGamma(Math.min(1, Math.max(0, v))));
    }
    return [L, L, L];
  }

  const hexOf = (rgb) => `#${rgb.map((c) => Math.round(c * 255).toString(16).padStart(2, "0")).join("")}`;

  // The accent as this scheme should show it: its own lightness if it already reads well on
  // every surface, else the nearest lightness that does, lighter on dark surfaces.
  function brandFor(hex) {
    const style = getComputedStyle(root);
    const surfaces = SURFACES.map((name) => style.getPropertyValue(name).trim()).filter((value) => /^#[0-9a-f]{6}$/i.test(value)).map((value) => luminance(rgbOf(value)));
    if (!surfaces.length) return hex;
    const [L, C, h] = toOklch(rgbOf(hex));
    const dark = surfaces[0] < 0.18;
    const reads = (rgb) => surfaces.every((surface) => contrast(luminance(rgb), surface) >= 4.5);
    for (let step = 0; step <= 100; step += 1) {
      const lightness = dark ? L + (1 - L) * (step / 100) : L * (1 - step / 100);
      const rgb = fromOklch(lightness, C, h);
      if (reads(rgb)) return hexOf(rgb);
    }
    return dark ? "#ffffff" : "#000000";
  }

  // The scheme's own colors turned by the angle from its accent's hue to ``hex``'s.
  function turned(hex) {
    const style = getComputedStyle(root);
    const own = style.getPropertyValue("--brand").trim();
    if (!HEX.test(own)) return {};
    const [, ownChroma, from] = toOklch(rgbOf(own));
    const [, chroma, to] = toOklch(rgbOf(hex));
    // A grey accent, or a grey scheme accent, has no hue to turn by.
    if (chroma < 0.02 || ownChroma < 0.02) return {};
    const angle = to - from;
    const colors = {};
    for (const name of TURNING) {
      const value = style.getPropertyValue(name).trim();
      if (!HEX.test(value)) continue;
      const [L, C, h] = toOklch(rgbOf(value));
      if (C >= 0.004) colors[name] = hexOf(fromOklch(L, C, h + angle));
    }
    return colors;
  }

  function apply(hex) {
    // The scheme's own colors first, to turn and to measure against.
    for (const name of ["--brand", ...TURNING]) root.style.removeProperty(name);
    if (hex && HEX.test(hex)) {
      for (const [name, value] of Object.entries(turned(hex))) root.style.setProperty(name, value);
      root.style.setProperty("--brand", brandFor(hex));
      root.dataset.orgAccent = hex;
    } else {
      delete root.dataset.orgAccent;
    }
  }

  window.antsibleAccent = { apply, brandFor };
  try {
    const org = new URLSearchParams(location.search).get("org") ?? localStorage.getItem("antsible-org");
    const accents = JSON.parse(localStorage.getItem("antsible-accents") ?? "{}");
    if (org && accents[org]) apply(accents[org]);
  } catch {
    // Without storage the accent arrives once the page has read the organization.
  }
})();
