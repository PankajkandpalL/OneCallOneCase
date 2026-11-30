import type { Location } from "./complaint";

const addressKeys = ["city", "ward", "locality", "street", "pin"] as const;
export type LocationHints = Partial<Pick<Location, typeof addressKeys[number]>>;
export type LocationLookup = {
  fields: LocationHints;
  attribution: string;
  address_unavailable: boolean;
};
const noLookup: LocationLookup = { fields: {}, attribution: "", address_unavailable: false };

export function currentPosition(): Promise<GeolocationCoordinates> {
  return new Promise((resolve, reject) => {
    if (!window.isSecureContext || !navigator.geolocation) {
      reject(new Error("Device location requires HTTPS or localhost. You can still enter the address manually."));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve(coords),
      (error) => reject(new Error(error.code === 1
        ? "Location access was declined. Enter the issue location manually."
        : "Couldn’t get a location fix. Try again or enter the issue location manually.")),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  });
}

export function mergeLocationHints(current: Location, previous: LocationHints, lookup = noLookup) {
  const location = { ...current };
  const applied: LocationHints = {};
  for (const key of addressKeys) {
    if (current[key].trim() && current[key] !== previous[key]) continue;
    location[key] = lookup.fields[key] ?? "";
    if (location[key]) applied[key] = location[key];
  }
  location.address_from_lookup = Object.keys(applied).some((key) => key !== "ward");
  location.address_attribution = location.address_from_lookup ? lookup.attribution : "";
  return { location, applied };
}
