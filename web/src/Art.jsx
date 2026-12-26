// Drawings and icons from the design mock: the tiffin mark and thali bowls, as plain SVG.

export const Mark = ({ size = 28 }) => (
  <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
    <path d="M8 12V8a8 5.5 0 0 1 16 0v4" stroke="#17242e" strokeWidth="2.4" />
    <rect x="5" y="10" width="22" height="6" rx="2" fill="#17242e" />
    <rect x="5" y="17" width="22" height="6" rx="1.5" fill="#e2a400" />
    <rect x="5" y="24" width="22" height="6" rx="2" fill="#17242e" />
  </svg>
);

const Icon = ({ size = 20, children }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {children}
  </svg>
);
export const MicIcon = () => (
  <Icon><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></Icon>
);
export const SpeakerIcon = () => (
  <Icon size={18}><path d="M4 9v6h4l5 4V5L8 9z" /><path d="M16.5 9a4 4 0 0 1 0 6" /></Icon>
);
export const ArrowIcon = () => <Icon size={18}><path d="M5 12h14M13 6l6 6-6 6" /></Icon>;

// A bowl at (x, y) with radius r: rim, food colour, and pieces scattered by a fixed seed.
function Food({ x, y, r, color, kind, seed }) {
  const spots = (n) =>
    Array.from({ length: n }, (_, i) => {
      const a = i * 2.4 + seed;
      const d = r * 0.62 * Math.sqrt((i + 0.5) / n);
      return [x + d * Math.cos(a), y + d * Math.sin(a), (i * 53 + seed * 17) % 90];
    });
  const ring = (k, fill) => <circle cx={x} cy={y} r={r * k} fill={fill} />;
  const s = r * 0.3;
  return (
    <g>
      {ring(1, "#aab6bd")}
      {ring(0.95, "#f1f4f5")}
      {ring(0.83, "#93a1a9")}
      {ring(0.79, color)}
      {kind === "cube" &&
        spots(7).map(([a, b, t], i) => (
          <rect key={`c${i}`} x={a - s / 2} y={b - s / 2} width={s} height={s} rx={s * 0.18} fill="#f8e6bd"
            transform={`rotate(${t} ${a} ${b})`} />
        ))}
      {kind === "rice" &&
        spots(46).map(([a, b, t], i) => (
          <ellipse key={`r${i}`} cx={a} cy={b} rx={r * 0.085} ry={r * 0.03} fill="#fff" stroke="#cfc6a6"
            strokeWidth={r * 0.008} transform={`rotate(${t * 2} ${a} ${b})`} />
        ))}
      {kind === "swirl" && (
        <path d={`M${x - r * 0.4} ${y}a${r * 0.4} ${r * 0.4} 0 1 1 ${r * 0.4} ${r * 0.4}a${r * 0.22} ${r * 0.22} 0 1 1 ${r * 0.1} ${-r * 0.4}`}
          fill="none" stroke="#fff4d2" strokeWidth={r * 0.06} strokeLinecap="round" />
      )}
      {kind && kind !== "rice" &&
        spots(9)
          .filter((_, i) => i % 2 === 0)
          .map(([a, b, t], i) => (
            <ellipse key={`l${i}`} cx={a + r * 0.08} cy={b} rx={r * 0.1} ry={r * 0.045} fill="#3f7d4f"
              transform={`rotate(${t * 3} ${a} ${b})`} />
          ))}
    </g>
  );
}

export const Bowl = ({ color, kind, size, seed = 2 }) => (
  <svg width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
    <Food x={50} y={50} r={48} color={color} kind={kind} seed={seed} />
  </svg>
);

// The sign-in thali: four bowls around a heap of rice.
const AROUND = [[-158, "#8f2f17", "cube"], [-113, "#e2a400", "swirl"], [-67, "#2e6b4e", "cube"], [-22, "#c8541f", "leaf"]];
export const Plate = () => (
  <svg className="plate" viewBox="0 0 700 700" aria-hidden="true">
    <circle cx="350" cy="350" r="346" fill="#b3bec5" />
    <circle cx="350" cy="350" r="338" fill="#f4f6f7" />
    <circle cx="350" cy="350" r="312" fill="#a9b5bc" />
    <circle cx="350" cy="352" r="308" fill="#cfd7dc" />
    {AROUND.map(([deg, color, kind]) => (
      <Food key={deg} x={350 + 212 * Math.cos((deg * Math.PI) / 180)} y={350 + 212 * Math.sin((deg * Math.PI) / 180)}
        r={78} color={color} kind={kind} seed={deg + 200} />
    ))}
    <Food x={350} y={392} r={122} color="#efe8d0" kind="rice" seed={3} />
  </svg>
);
