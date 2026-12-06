import { useEffect, useRef } from "react";
import L from "leaflet";
import type { FacilityConfidenceTier } from "../types/api";

export interface MapFacilityPoint {
  id: string;
  name: string;
  lat: number;
  lon: number;
  confidence_tier?: FacilityConfidenceTier;
  distance_km?: number;
  estimated_minutes?: number;
  district?: string;
}

interface FacilityMapProps {
  userLat?: number;
  userLon?: number;
  facilities: MapFacilityPoint[];
  emergencyTone?: boolean;
}

function markerPalette(tier?: FacilityConfidenceTier, emergencyTone?: boolean) {
  if (emergencyTone && tier !== "mapped") {
    return { stroke: "#991B1B", fill: "#B91C1C" };
  }
  if (tier === "verified") {
    return { stroke: "#065F46", fill: "#10B981" };
  }
  if (tier === "listed") {
    return { stroke: "#0B5D6B", fill: "#0E7490" };
  }
  return { stroke: "#B45309", fill: "#F59E0B" };
}

export function FacilityMap({
  userLat,
  userLon,
  facilities,
  emergencyTone = false,
}: FacilityMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const fallbackLat = facilities[0]?.lat ?? 13.0827;
    const fallbackLon = facilities[0]?.lon ?? 80.2707;
    const centerLat = userLat ?? fallbackLat;
    const centerLon = userLon ?? fallbackLon;

    const map = L.map(el, {
      center: [centerLat, centerLon],
      zoom: 11,
      attributionControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(map);

    const bounds = L.latLngBounds([[centerLat, centerLon]]);

    if (typeof userLat === "number" && typeof userLon === "number") {
      L.circleMarker([userLat, userLon], {
        radius: 8,
        color: "#0B5D6B",
        fillColor: "#0284C7",
        fillOpacity: 0.95,
      })
        .bindPopup("Your location")
        .addTo(map);
    }

    for (const fac of facilities) {
      bounds.extend([fac.lat, fac.lon]);
      const palette = markerPalette(fac.confidence_tier, emergencyTone);
      const distanceLine =
        typeof fac.distance_km === "number"
          ? `<br/>${fac.distance_km} km (~${fac.estimated_minutes ?? "?"} min)`
          : fac.district
            ? `<br/>${fac.district}`
            : "";
      L.circleMarker([fac.lat, fac.lon], {
        radius: 8,
        color: palette.stroke,
        fillColor: palette.fill,
        fillOpacity: 0.9,
      })
        .bindPopup(`<strong>${fac.name}</strong>${distanceLine}`)
        .addTo(map);
    }

    if (facilities.length > 0) {
      map.fitBounds(bounds, { padding: [28, 28], maxZoom: 13 });
    }

    return () => {
      map.remove();
    };
  }, [userLat, userLon, facilities, emergencyTone]);

  return (
    <div className="space-y-1.5">
      <div
        ref={containerRef}
        aria-label="Facility map"
        className="w-full h-64 rounded-2xl border border-slate-300 overflow-hidden bg-slate-100 shadow-sm"
      />
      <p className="text-xs text-slate-600 text-right">
        Map data ©{" "}
        <a
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noreferrer"
          className="underline hover:text-slate-900"
        >
          OpenStreetMap contributors
        </a>
      </p>
    </div>
  );
}
