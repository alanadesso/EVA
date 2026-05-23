import { MapView } from "./MapView";

// Server component for the `/[locale]/map` route. The actual map is client-only
// (Leaflet touches `window` at import time) and is loaded with `ssr: false`
// inside MapView, so nothing Leaflet-related runs during static prerender.
export default function MapPage() {
  return <MapView />;
}
