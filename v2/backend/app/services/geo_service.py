from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings

GEO_DIR = Path(__file__).resolve().parents[4] / "data" / "geo"

DIVISIONS_MAP = {
    "Barguna": "Barishal", "Barisal": "Barishal", "Barishal": "Barishal", "Bhola": "Barishal",
    "Jhalokati": "Barishal", "Patuakhali": "Barishal", "Pirojpur": "Barishal",
    "Bandarban": "Chattogram", "Brahmanbaria": "Chattogram", "Chandpur": "Chattogram",
    "Chittagong": "Chattogram", "Chattogram": "Chattogram", "Comilla": "Chattogram",
    "Cumilla": "Chattogram", "Cox's Bazar": "Chattogram", "Feni": "Chattogram",
    "Khagrachhari": "Chattogram", "Lakshmipur": "Chattogram", "Noakhali": "Chattogram",
    "Rangamati": "Chattogram",
    "Dhaka": "Dhaka", "Faridpur": "Dhaka", "Gazipur": "Dhaka", "Gopalganj": "Dhaka",
    "Kishoreganj": "Dhaka", "Madaripur": "Dhaka", "Manikganj": "Dhaka", "Munshiganj": "Dhaka",
    "Narayanganj": "Dhaka", "Narsingdi": "Dhaka", "Rajbari": "Dhaka", "Shariatpur": "Dhaka",
    "Tangail": "Dhaka",
    "Bagerhat": "Khulna", "Chuadanga": "Khulna", "Jessore": "Khulna", "Jashore": "Khulna",
    "Jhenaidah": "Khulna", "Khulna": "Khulna", "Kushtia": "Khulna", "Magura": "Khulna",
    "Meherpur": "Khulna", "Narail": "Khulna", "Satkhira": "Khulna",
    "Jamalpur": "Mymensingh", "Mymensingh": "Mymensingh", "Netrakona": "Mymensingh",
    "Netrokona": "Mymensingh", "Sherpur": "Mymensingh",
    "Bogra": "Rajshahi", "Bogura": "Rajshahi", "Joypurhat": "Rajshahi", "Naogaon": "Rajshahi",
    "Natore": "Rajshahi", "Chapai Nawabganj": "Rajshahi", "Nawabganj": "Rajshahi",
    "Pabna": "Rajshahi", "Rajshahi": "Rajshahi", "Sirajganj": "Rajshahi",
    "Dinajpur": "Rangpur", "Gaibandha": "Rangpur", "Kurigram": "Rangpur", "Lalmonirhat": "Rangpur",
    "Nilphamari": "Rangpur", "Panchagarh": "Rangpur", "Rangpur": "Rangpur", "Thakurgaon": "Rangpur",
    "Habiganj": "Sylhet", "Maulvibazar": "Sylhet", "Moulvibazar": "Sylhet",
    "Sunamganj": "Sylhet", "Sylhet": "Sylhet",
}

DISTRICT_ALIASES = {
    "barishal": "Barisal", "chattogram": "Chittagong", "cumilla": "Comilla",
    "bogura": "Bogra", "jashore": "Jessore", "moulvibazar": "Maulvibazar",
    "netrokona": "Netrakona", "chapai nawabganj": "Nawabganj",
}


def init_postgis_boundaries(db: Session) -> Dict[str, int]:
    """Creates PostGIS ADM2 (64 districts) and ADM3 (544 upazilas) tables + GiST spatial indexes."""
    if db.bind.dialect.name != "postgresql":
        return {"districts": 0, "upazilas": 0}

    db.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS bd_districts (
            id SERIAL PRIMARY KEY,
            name VARCHAR(100) UNIQUE NOT NULL,
            division VARCHAR(80) NOT NULL,
            geom geometry(MultiPolygon, 4326) NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_bd_districts_geom ON bd_districts USING GIST (geom);

        CREATE TABLE IF NOT EXISTS bd_upazilas (
            id SERIAL PRIMARY KEY,
            name VARCHAR(120) NOT NULL,
            shape_id VARCHAR(80) UNIQUE NOT NULL,
            geom geometry(MultiPolygon, 4326) NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_bd_upazilas_geom ON bd_upazilas USING GIST (geom);

        ALTER TABLE epidemic_outbreaks ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
        CREATE INDEX IF NOT EXISTS ix_outbreaks_geom ON epidemic_outbreaks USING GIST (geom);

        ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);
        CREATE INDEX IF NOT EXISTS ix_ambulances_geom ON ambulances USING GIST (geom);
    """))
    db.commit()

    d_count = db.execute(text("SELECT COUNT(*) FROM bd_districts")).scalar() or 0
    u_count = db.execute(text("SELECT COUNT(*) FROM bd_upazilas")).scalar() or 0

    adm2_path = GEO_DIR / "bgd_adm2_districts.geojson"
    if d_count == 0 and adm2_path.exists():
        data = json.loads(adm2_path.read_text(encoding="utf-8"))
        for feat in data["features"]:
            name = feat["properties"]["shapeName"]
            div = DIVISIONS_MAP.get(name, "Dhaka")
            gj = json.dumps(feat["geometry"])
            db.execute(
                text("""
                    INSERT INTO bd_districts (name, division, geom)
                    VALUES (:name, :div, ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326))))
                    ON CONFLICT (name) DO NOTHING
                """),
                {"name": name, "div": div, "gj": gj},
            )
        db.commit()
        d_count = db.execute(text("SELECT COUNT(*) FROM bd_districts")).scalar() or 0

    adm3_path = GEO_DIR / "bgd_adm3_upazilas.geojson"
    if u_count == 0 and adm3_path.exists():
        data = json.loads(adm3_path.read_text(encoding="utf-8"))
        for feat in data["features"]:
            name = feat["properties"]["shapeName"]
            sid = feat["properties"].get("shapeID", name)
            gj = json.dumps(feat["geometry"])
            db.execute(
                text("""
                    INSERT INTO bd_upazilas (name, shape_id, geom)
                    VALUES (:name, :sid, ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326))))
                    ON CONFLICT (shape_id) DO NOTHING
                """),
                {"name": name, "sid": sid, "gj": gj},
            )
        db.commit()
        u_count = db.execute(text("SELECT COUNT(*) FROM bd_upazilas")).scalar() or 0

    return {"districts": int(d_count), "upazilas": int(u_count)}


def resolve_point(
    db: Session,
    lat: float,
    lon: float,
    claimed_district: Optional[str] = None,
    snap_if_outside: bool = False,
) -> Dict[str, Any]:
    """PostGIS point-in-polygon resolution against official BBS/OCHA ADM2 (district) and ADM3 (upazila)."""
    if db.bind.dialect.name != "postgresql":
        return {
            "district": claimed_district or "Dhaka",
            "division": DIVISIONS_MAP.get(claimed_district or "Dhaka", "Dhaka"),
            "upazila": "",
            "lat": lat,
            "lon": lon,
            "geo_verified": False,
            "geo_snapped": False,
        }

    row_d = db.execute(
        text("""
            SELECT name, division FROM bd_districts
            WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
            LIMIT 1
        """),
        {"lon": lon, "lat": lat},
    ).first()

    row_u = db.execute(
        text("""
            SELECT name FROM bd_upazilas
            WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
            LIMIT 1
        """),
        {"lon": lon, "lat": lat},
    ).first()

    if row_d:
        return {
            "district": row_d[0],
            "division": row_d[1],
            "upazila": row_u[0] if row_u else "",
            "lat": lat,
            "lon": lon,
            "geo_verified": True,
            "geo_snapped": False,
        }

    # Point fell outside Bangladesh polygons (e.g. noisy GPS)
    if snap_if_outside and claimed_district:
        canon = DISTRICT_ALIASES.get(claimed_district.strip().lower(), claimed_district.strip())
        snapped = db.execute(
            text("""
                SELECT name, division,
                       ST_Y(ST_PointOnSurface(geom)) AS slat,
                       ST_X(ST_PointOnSurface(geom)) AS slon
                FROM bd_districts
                WHERE LOWER(name) = LOWER(:cname)
                LIMIT 1
            """),
            {"cname": canon},
        ).first()
        if snapped:
            u2 = db.execute(
                text("""
                    SELECT name FROM bd_upazilas
                    WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
                    LIMIT 1
                """),
                {"lon": float(snapped[3]), "lat": float(snapped[2])},
            ).first()
            return {
                "district": snapped[0],
                "division": snapped[1],
                "upazila": u2[0] if u2 else "",
                "lat": round(float(snapped[2]), 5),
                "lon": round(float(snapped[3]), 5),
                "geo_verified": True,
                "geo_snapped": True,
            }

    return {
        "district": claimed_district or "Unknown",
        "division": DIVISIONS_MAP.get(claimed_district or "", "Unknown"),
        "upazila": "",
        "lat": lat,
        "lon": lon,
        "geo_verified": False,
        "geo_snapped": False,
    }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_ambulance_eta(lat1: float, lon1: float, lat2: float, lon2: float) -> Tuple[float, float, str]:
    """Returns (distance_km, eta_minutes, routing_method). Uses OSRM if configured, else Haversine road-factor."""
    osrm_url = get_settings().OSRM_BASE_URL.strip()
    if osrm_url:
        try:
            url = f"{osrm_url.rstrip('/')}/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=false"
            resp = httpx.get(url, timeout=1.5)
            if resp.status_code == 200:
                routes = resp.json().get("routes") or []
                if routes:
                    dist_km = round(routes[0]["distance"] / 1000.0, 2)
                    eta_min = round(max(1.0, routes[0]["duration"] / 60.0), 1)
                    return dist_km, eta_min, "osrm"
        except Exception:
            pass

    straight = haversine_km(lat1, lon1, lat2, lon2)
    road_km = round(straight * 1.35, 2)  # Bangladesh urban/highway road tortuosity factor
    avg_speed_kmh = 38.0 if road_km < 15 else 52.0
    eta_min = round(max(2.0, (road_km / avg_speed_kmh) * 60.0), 1)
    return road_km, eta_min, "haversine_road_factor"
