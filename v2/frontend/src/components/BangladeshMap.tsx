import React, { useEffect, useMemo, useState } from "react";

export interface Outbreak {
  id: string;
  district: string;
  upazila?: string;
  division: string;
  disease: string;
  icd10_code: string;
  case_count: number;
  severity: "low" | "moderate" | "high" | "critical";
  lat: number;
  lon: number;
  geo_verified?: boolean;
  geo_snapped?: boolean;
}

export interface AmbulanceMarker {
  id: string;
  call_sign: string;
  vehicle_type: string;
  status: string;
  district: string;
  upazila?: string;
  lat: number;
  lon: number;
  speed_kmh?: number;
  assigned_hospital_name?: string;
}

export interface SOSMarker {
  id: string;
  emergency_type: string;
  severity: string;
  status: string;
  lat: number;
  lon: number;
  district: string;
  upazila?: string;
  eta_minutes?: number;
  distance_km?: number;
}

type Position = [number, number];

interface DistrictGeoJson {
  type: "FeatureCollection";
  features: {
    type: "Feature";
    properties?: { shapeName?: string; NAME_2?: string } | null;
    geometry:
      | { type: "Polygon"; coordinates: Position[][] }
      | { type: "MultiPolygon"; coordinates: Position[][][] }
      | { type: string; coordinates?: unknown }
      | null;
  }[];
}

interface Props {
  outbreaks?: Outbreak[];
  ambulances?: AmbulanceMarker[];
  sosEvents?: SOSMarker[];
  mode?: "epidemic" | "ambulance";
}

const SEV_COLOR: Record<string, string> = {
  critical: "#f43f5e",
  high: "#f97316",
  moderate: "#eab308",
  low: "#10b981",
};

const AMB_COLOR: Record<string, string> = {
  available: "#10b981",
  en_route: "#f59e0b",
  busy: "#f43f5e",
  offline: "#64748b",
};

/**
 * PostGIS-backed Official BBS/OCHA ADM2 Bangladesh GIS Map
 * Uses cosine latitude-corrected projection (cos(23.7 deg) = 0.9157) for accurate geometry.
 */
// Cosine latitude-corrected projection for Bangladesh (20.6..26.7 N, 87.9..92.8 E)
const minLon = 87.95;
const maxLon = 92.75;
const minLat = 20.6;
const maxLat = 26.68;
const cosLat = Math.cos((23.7 * Math.PI) / 180);
const lonSpan = (maxLon - minLon) * cosLat;
const latSpan = maxLat - minLat;
const H = 540;
const W = Math.round(H * (lonSpan / latSpan));

const project = (lon: number, lat: number): [number, number] => {
  const x = (((lon - minLon) * cosLat) / lonSpan) * W;
  const y = H - ((lat - minLat) / latSpan) * H;
  return [x, y];
};

export const BangladeshMap: React.FC<Props> = ({
  outbreaks = [],
  ambulances = [],
  sosEvents = [],
  mode = "epidemic",
}) => {
  const [geo, setGeo] = useState<DistrictGeoJson | null>(null);
  const [hoveredOb, setHoveredOb] = useState<Outbreak | null>(null);
  const [hoveredAmb, setHoveredAmb] = useState<AmbulanceMarker | null>(null);

  useEffect(() => {
    fetch("/data/bangladesh.geojson")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setGeo(d))
      .catch(() => setGeo(null));
  }, []);


  // Aggregate district cases for choropleth heatmap
  const districtTotals = useMemo(() => {
    const m: Record<string, number> = {};
    for (const o of outbreaks) {
      const k = (o.district || "").toLowerCase();
      m[k] = (m[k] || 0) + (o.case_count || 0);
    }
    return m;
  }, [outbreaks]);

  const maxDistrictCases = useMemo(() => {
    const vals = Object.values(districtTotals);
    return vals.length ? Math.max(...vals, 1) : 1;
  }, [districtTotals]);

  const features = useMemo(() => {
    if (!geo?.features) return [];
    const list: { name: string; d: string; cases: number }[] = [];
    for (const feat of geo.features) {
      const geom = feat.geometry;
      if (!geom) continue;
      const name = feat.properties?.shapeName || feat.properties?.NAME_2 || "";
      const polys: Position[][][] =
        geom.type === "Polygon"
          ? [(geom as { coordinates: Position[][] }).coordinates]
          : geom.type === "MultiPolygon"
            ? (geom as { coordinates: Position[][][] }).coordinates
            : [];
      const segs: string[] = [];
      for (const poly of polys) {
        for (const ring of poly) {
          if (!ring.length) continue;
          const pts = ring.map(([lon, lat]: Position) => {
            const [x, y] = project(lon, lat);
            return x.toFixed(1) + "," + y.toFixed(1);
          });
          segs.push("M" + pts.join("L") + "Z");
        }
      }
      if (segs.length) {
        list.push({ name, d: segs.join(" "), cases: districtTotals[name.toLowerCase()] || 0 });
      }
    }
    return list;
  }, [geo, districtTotals]);

  const heatFill = (cases: number) => {
    if (mode !== "epidemic" || cases <= 0) return "rgba(15, 23, 42, 0.72)";
    const ratio = Math.min(1, cases / maxDistrictCases);
    if (ratio > 0.65) return "rgba(244, 63, 94, 0.42)";
    if (ratio > 0.35) return "rgba(249, 115, 22, 0.34)";
    if (ratio > 0.12) return "rgba(234, 179, 8, 0.26)";
    return "rgba(16, 185, 129, 0.22)";
  };

  return (
    <div className="relative flex flex-col items-center">
      <div className="text-[11px] text-cyan-300/80 mb-2 flex items-center gap-2">
        <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/30">
          BBS / OCHA Official 64-District Boundaries (PostGIS Verified)
        </span>
        <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30">
          Cosine-Corrected Projection
        </span>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-[440px] h-auto drop-shadow-[0_0_24px_rgba(34,211,238,0.18)]">
        {features.map((f, idx) => (
          <path
            key={idx}
            d={f.d}
            fill={heatFill(f.cases)}
            stroke="rgba(34, 211, 238, 0.45)"
            strokeWidth="0.7"
          >
            <title>{f.name}{f.cases ? ` (${f.cases} cases)` : ""}</title>
          </path>
        ))}

        {/* Epidemic outbreak markers */}
        {mode === "epidemic" && outbreaks.slice(0, 120).map((o) => {
          const [cx, cy] = project(o.lon, o.lat);
          const color = SEV_COLOR[o.severity] || "#22d3ee";
          const r = Math.min(13, Math.max(4, Math.sqrt(o.case_count) * 0.42));
          return (
            <g
              key={o.id}
              onMouseEnter={() => setHoveredOb(o)}
              onMouseLeave={() => setHoveredOb(null)}
              className="cursor-pointer"
            >
              <circle cx={cx} cy={cy} r={r + 4} fill={color} opacity={0.22} />
              <circle cx={cx} cy={cy} r={r} fill={color} stroke="#040812" strokeWidth="1" />
            </g>
          );
        })}

        {/* SOS Emergency pins */}
        {mode === "ambulance" && sosEvents.map((s) => {
          const [cx, cy] = project(s.lon, s.lat);
          return (
            <g key={s.id}>
              <circle cx={cx} cy={cy} r={14} fill="#f43f5e" opacity={0.28} />
              <circle cx={cx} cy={cy} r={7} fill="#f43f5e" stroke="#ffffff" strokeWidth="1.5" />
              <text x={cx + 10} y={cy + 4} fontSize="9" fill="#fda4af" fontWeight="bold">SOS</text>
            </g>
          );
        })}

        {/* Live Ambulance GPS units */}
        {mode === "ambulance" && ambulances.map((a) => {
          const [cx, cy] = project(a.lon, a.lat);
          const color = AMB_COLOR[a.status] || "#22d3ee";
          return (
            <g
              key={a.id}
              onMouseEnter={() => setHoveredAmb(a)}
              onMouseLeave={() => setHoveredAmb(null)}
              className="cursor-pointer"
            >
              <circle cx={cx} cy={cy} r={10} fill={color} opacity={0.25} />
              <circle cx={cx} cy={cy} r={5.5} fill={color} stroke="#040812" strokeWidth="1.2" />
              <text x={cx + 7} y={cy - 4} fontSize="8" fill="#e2e8f0">{a.call_sign}</text>
            </g>
          );
        })}
      </svg>

      {hoveredOb && (
        <div className="mt-2 w-full rounded-xl bg-slate-900/90 border border-cyan-500/30 p-3 text-xs">
          <div className="flex justify-between items-center">
            <span className="font-semibold text-cyan-300">
              {hoveredOb.district}{hoveredOb.upazila ? ` — ${hoveredOb.upazila} Upazila` : ""} ({hoveredOb.division})
            </span>
            {hoveredOb.geo_verified && (
              <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px]">PostGIS Verified</span>
            )}
          </div>
          <div className="text-slate-300 mt-1">
            {hoveredOb.disease} ({hoveredOb.icd10_code}) • <strong>{hoveredOb.case_count}</strong> cases • Severity: {hoveredOb.severity}
          </div>
        </div>
      )}

      {hoveredAmb && (
        <div className="mt-2 w-full rounded-xl bg-slate-900/90 border border-amber-500/30 p-3 text-xs">
          <div className="font-semibold text-amber-300">
            {hoveredAmb.call_sign} ({hoveredAmb.vehicle_type}) — {hoveredAmb.status.toUpperCase()}
          </div>
          <div className="text-slate-300 mt-1">
            {hoveredAmb.district}{hoveredAmb.upazila ? `, ${hoveredAmb.upazila}` : ""} • Speed: {hoveredAmb.speed_kmh ?? 0} km/h
            {hoveredAmb.assigned_hospital_name ? ` • Hospital: ${hoveredAmb.assigned_hospital_name}` : ""}
          </div>
        </div>
      )}
    </div>
  );
};
