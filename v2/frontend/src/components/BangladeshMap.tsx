import React, { useEffect, useMemo, useState } from "react";

interface Outbreak {
  id: string;
  district: string;
  division: string;
  disease: string;
  icd10_code: string;
  case_count: number;
  severity: "low" | "moderate" | "high" | "critical";
  lat: number;
  lon: number;
}

interface Props {
  outbreaks: Outbreak[];
}

const SEV_COLOR: Record<string, string> = {
  critical: "#f43f5e",
  high: "#f97316",
  moderate: "#eab308",
  low: "#10b981",
};

/**
 * Pure SVG Bangladesh GIS Epidemic Map powered by the real local /data/bangladesh.geojson
 * (Zero external tile CDN dependencies; crisp retina vector rendering).
 */
export const BangladeshMap: React.FC<Props> = ({ outbreaks }) => {
  const [geo, setGeo] = useState<any>(null);
  const [hovered, setHovered] = useState<Outbreak | null>(null);

  useEffect(() => {
    fetch("/data/bangladesh.geojson")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setGeo(d))
      .catch(() => setGeo(null));
  }, []);

  // Bangladesh bounding box projection
  const minLon = 87.9;
  const maxLon = 92.8;
  const minLat = 20.6;
  const maxLat = 26.7;
  const W = 420;
  const H = 520;

  const project = (lon: number, lat: number): [number, number] => {
    const x = ((lon - minLon) / (maxLon - minLon)) * W;
    const y = H - ((lat - minLat) / (maxLat - minLat)) * H;
    return [x, y];
  };

  const paths = useMemo(() => {
    if (!geo?.features) return [];
    const list: string[] = [];
    for (const feat of geo.features) {
      const geom = feat.geometry;
      if (!geom) continue;
      const polys = geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : [];
      for (const poly of polys) {
        const ring = poly[0];
        if (!ring || ring.length < 3) continue;
        const d = ring
          .map((pt: [number, number], idx: number) => {
            const [x, y] = project(pt[0], pt[1]);
            return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
          })
          .join(" ");
        list.push(d + " Z");
      }
    }
    return list;
  }, [geo]);

  return (
    <div className="relative flex flex-col items-center justify-center rounded-2xl bg-[#030712]/80 border border-cyan-500/20 p-4 overflow-hidden">
      <div className="w-full flex items-center justify-between mb-2">
        <span className="text-xs font-medium text-cyan-300 tracking-wider uppercase">
          Bangladesh GIS Syndromic Surveillance
        </span>
        <div className="flex gap-3 text-[11px] text-slate-400">
          {(["critical", "high", "moderate", "low"] as const).map((s) => (
            <span key={s} className="flex items-center gap-1 capitalize">
              <span className="w-2 h-2 rounded-full" style={{ background: SEV_COLOR[s] }} />
              {s}
            </span>
          ))}
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-[380px] h-auto drop-shadow-[0_0_24px_rgba(34,211,238,0.12)]">
        <g>
          {paths.map((d, i) => (
            <path
              key={i}
              d={d}
              fill="rgba(15, 39, 68, 0.72)"
              stroke="rgba(56, 189, 248, 0.35)"
              strokeWidth="0.7"
            />
          ))}
        </g>

        {outbreaks.map((ob) => {
          const [cx, cy] = project(ob.lon, ob.lat);
          const color = SEV_COLOR[ob.severity] || "#22d3ee";
          const r = Math.min(22, Math.max(7, Math.sqrt(ob.case_count) * 0.9));
          return (
            <g
              key={ob.id}
              onMouseEnter={() => setHovered(ob)}
              onMouseLeave={() => setHovered(null)}
              className="cursor-pointer"
            >
              <circle cx={cx} cy={cy} r={r + 6} fill={color} opacity={0.18}>
                <animate attributeName="r" values={`${r + 2};${r + 12};${r + 2}`} dur="2.6s" repeatCount="indefinite" />
                <animate attributeName="opacity" values="0.28;0.04;0.28" dur="2.6s" repeatCount="indefinite" />
              </circle>
              <circle cx={cx} cy={cy} r={r} fill={color} opacity={0.85} stroke="#ffffff" strokeWidth="1" />
              <text x={cx} y={cy + 3.5} textAnchor="middle" fill="#fff" fontSize="9" fontWeight="700">
                {ob.case_count}
              </text>
            </g>
          );
        })}
      </svg>

      {hovered && (
        <div className="mt-2 w-full rounded-xl bg-slate-900/90 border border-cyan-500/30 px-4 py-2.5 flex items-center justify-between text-xs">
          <div>
            <p className="font-semibold text-white">
              {hovered.district} ({hovered.division})
            </p>
            <p className="text-slate-300">
              {hovered.disease} • ICD-10: <span className="font-mono text-cyan-300">{hovered.icd10_code}</span>
            </p>
          </div>
          <span
            className="px-2.5 py-1 rounded-full font-semibold uppercase text-[10px]"
            style={{ background: `${SEV_COLOR[hovered.severity]}28`, color: SEV_COLOR[hovered.severity] }}
          >
            {hovered.case_count} cases ({hovered.severity})
          </span>
        </div>
      )}
    </div>
  );
};
