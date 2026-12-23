/** The square food mark used on Indian menus: green dot for veg, brown triangle for non-veg, yellow dot for egg. */
export function VegMark({ vegType, size = 14 }: { vegType: string; size?: number }) {
  const t = vegType.toLowerCase();
  const nonveg = t === "nonveg" || t === "non-veg" || t === "non_veg";
  const egg = t === "egg" || t === "eggetarian" || t === "contains_egg";
  const color = nonveg ? "var(--nonveg)" : egg ? "var(--turmeric)" : "var(--leaf)";
  const label = nonveg ? "Non-veg" : egg ? "Contains egg" : "Veg";
  return (
    <svg width={size} height={size} viewBox="0 0 14 14" role="img" aria-label={label} className="shrink-0">
      <rect x="0.75" y="0.75" width="12.5" height="12.5" rx="1.5" fill="white" stroke={color} strokeWidth="1.5" />
      {nonveg ? <path d="M7 3.5 L10.5 10 H3.5 Z" fill={color} /> : <circle cx="7" cy="7" r="3.2" fill={color} />}
    </svg>
  );
}
