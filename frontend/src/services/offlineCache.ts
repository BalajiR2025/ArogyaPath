import type { FacilityRecommendation } from "../types/api";

const LOCATION_KEY = "arogyapath_last_location";
const FACILITIES_KEY = "arogyapath_last_facilities";
const CONTACT_KEY = "arogyapath_emergency_contact";
const AUTH_KEY = "arogyapath_auth_state";
const ASHA_AUTH_KEY = "arogyapath_asha_auth";
const STAFF_AUTH_KEY = "arogyapath_admin_auth";

export interface StaffStoredAuth {
  token: string;
  userId?: string;
  username: string;
  email?: string | null;
  role: "patient" | "asha" | "clinician" | "admin";
  displayLabel?: string | null;
  council?: string | null;
  registrationNumber?: string | null;
  verifiedByAdmin?: boolean;
}

export interface AshaStoredAuth {
  token: string;
  userId: string;
  username: string;
  role: string;
}

export interface CachedLocation {
  lat: number;
  lon: number;
  savedAt: string;
  isDefault: boolean;
}

export interface CachedFacilities {
  facilities: FacilityRecommendation[];
  savedAt: string;
}

export interface AuthState {
  token: string;
  anonId: string;
  consented: boolean;
}

/** Pilot district default coordinate (Tiruchirappalli) used if GPS is unavailable. */
export const DEFAULT_DISTRICT_COORDS = {
  lat: 11.1271,
  lon: 78.6569,
};

export function saveLastLocation(lat: number, lon: number, isDefault = false): CachedLocation {
  const payload: CachedLocation = { lat, lon, savedAt: new Date().toISOString(), isDefault };
  window.localStorage.setItem(LOCATION_KEY, JSON.stringify(payload));
  return payload;
}

export function getLastLocation(): CachedLocation {
  try {
    const raw = window.localStorage.getItem(LOCATION_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as CachedLocation;
      if (typeof parsed.lat === "number" && typeof parsed.lon === "number") {
        return parsed;
      }
    }
  } catch {
    // Fall through to default coordinates
  }
  return {
    lat: DEFAULT_DISTRICT_COORDS.lat,
    lon: DEFAULT_DISTRICT_COORDS.lon,
    savedAt: new Date().toISOString(),
    isDefault: true,
  };
}

export function saveLastFacilities(facilities: FacilityRecommendation[]): CachedFacilities {
  const payload: CachedFacilities = {
    facilities,
    savedAt: new Date().toISOString(),
  };
  window.localStorage.setItem(FACILITIES_KEY, JSON.stringify(payload));
  return payload;
}

export function getLastFacilities(): CachedFacilities | null {
  try {
    const raw = window.localStorage.getItem(FACILITIES_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as CachedFacilities;
    if (Array.isArray(parsed.facilities)) {
      return parsed;
    }
  } catch {
    return null;
  }
  return null;
}

export function saveEmergencyContact(phone: string): void {
  window.localStorage.setItem(CONTACT_KEY, phone.trim());
}

export function getEmergencyContact(): string {
  return window.localStorage.getItem(CONTACT_KEY) || "";
}

export function saveAuthState(state: AuthState | null): void {
  if (!state) {
    window.localStorage.removeItem(AUTH_KEY);
    return;
  }
  window.localStorage.setItem(AUTH_KEY, JSON.stringify(state));
}

export function getAuthState(): AuthState | null {
  try {
    const raw = window.localStorage.getItem(AUTH_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthState;
    if (parsed.token && parsed.anonId) {
      return parsed;
    }
  } catch {
    return null;
  }
  return null;
}

export function saveAshaAuth(auth: AshaStoredAuth | null): void {
  if (!auth) {
    window.localStorage.removeItem(ASHA_AUTH_KEY);
    return;
  }
  window.localStorage.setItem(ASHA_AUTH_KEY, JSON.stringify(auth));
}

export function getAshaAuth(): AshaStoredAuth | null {
  try {
    const raw = window.localStorage.getItem(ASHA_AUTH_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AshaStoredAuth;
    if (parsed.token && parsed.username) return parsed;
  } catch {
    return null;
  }
  return null;
}

export function saveStaffAuth(auth: StaffStoredAuth | null): void {
  if (!auth) {
    window.localStorage.removeItem(STAFF_AUTH_KEY);
    window.localStorage.removeItem(ASHA_AUTH_KEY);
    return;
  }
  window.localStorage.setItem(STAFF_AUTH_KEY, JSON.stringify(auth));
  if (auth.role === "asha") {
    saveAshaAuth({
      token: auth.token,
      userId: auth.userId || auth.username,
      username: auth.username,
      role: auth.role,
    });
  }
}

export function getStaffAuth(): StaffStoredAuth | null {
  try {
    const raw = window.localStorage.getItem(STAFF_AUTH_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as StaffStoredAuth;
      if (parsed.token && parsed.role) return parsed;
    }
    const asha = getAshaAuth();
    if (asha) {
      return {
        token: asha.token,
        userId: asha.userId,
        username: asha.username,
        role: (asha.role as StaffStoredAuth["role"]) || "asha",
      };
    }
  } catch {
    return null;
  }
  return null;
}
