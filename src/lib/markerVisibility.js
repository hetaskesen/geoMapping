// A point behind the globe projects onto the front surface. Unprojecting that
// screen position returns a different location, so hide it before DOM painting.
export function isMarkerOnVisibleSurface(map, coordinates) {
  if (map.getProjection().name !== 'globe') return true;
  const [lng, lat] = coordinates;
  const surface = map.unproject(map.project(coordinates));
  const longitudeDifference = ((surface.lng - lng + 540) % 360 + 360) % 360 - 180;
  return Math.abs(surface.lat - lat) < 0.0001
    && (Math.abs(lat) > 89.9999 || Math.abs(longitudeDifference) < 0.0001);
}
