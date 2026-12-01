// Shared by toRgb/getContrastColor: parses "#rgb"/"#rrggbb" and applies the
// same white-blend `fade` (0 = color unchanged, 1 = white) both use, so the
// two stay in sync -- getContrastColor needs the *displayed* (post-fade)
// pixel, not the raw swatch color, to judge readability correctly.
function fadedRgb(color, fade = 0) {
  let c = color.startsWith("#") ? color.slice(1) : color;

  if (c.length === 3) {
    c = c
      .split("")
      .map((ch) => ch + ch)
      .join("");
  }

  const num = parseInt(c, 16);

  let r = (num >> 16) & 0xff;
  let g = (num >> 8) & 0xff;
  let b = num & 0xff;

  r = r + (255 - r) * fade;
  g = g + (255 - g) * fade;
  b = b + (255 - b) * fade;

  return [r, g, b];
}

export function toRgb(color, fade = 0) {
  const [r, g, b] = fadedRgb(color, fade);
  return `rgb(${Math.round(r)}, ${Math.round(g)}, ${Math.round(b)})`;
}

// Black or white, whichever reads better on `color` (WCAG luminance); team colours are user-editable.
export function getContrastColor(color, fade = 0) {
  const [r, g, b] = fadedRgb(color, fade);

  // sRGB -> linear, per WCAG.
  const lin = (v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  const luminance = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);

  // Contrast ratio formula is (L1 + 0.05) / (L2 + 0.05) with L1 the lighter
  // of the two. White has L=1, black has L=0, so this compares both without
  // needing an extra branch per color.
  const contrastWithWhite = 1.05 / (luminance + 0.05);
  const contrastWithBlack = (luminance + 0.05) / 0.05;
  return contrastWithBlack >= contrastWithWhite ? "#000000" : "#FFFFFF";
}
