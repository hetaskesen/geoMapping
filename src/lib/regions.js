export function normalizeMapBounds(bounds) {
  const west = bounds.getWest(), east = bounds.getEast();
  const wrap = value => ((value + 180) % 360 + 360) % 360 - 180;
  return { west: east - west >= 360 ? -180 : wrap(west), east: east - west >= 360 ? 180 : wrap(east), south: Math.max(-90, bounds.getSouth()), north: Math.min(90, bounds.getNorth()) };
}

export function regionBounds(region) {
  return [[region.west, region.south], [region.east < region.west ? region.east + 360 : region.east, region.north]];
}

export function regionsGeoJSON(regions) {
  return { type: 'FeatureCollection', features: regions.map(region => {
    const [[w, s], [e, n]] = regionBounds(region);
    return { type: 'Feature', properties: { name: region.name, enabled: region.enabled }, geometry: { type: 'Polygon', coordinates: [[[w,s],[e,s],[e,n],[w,n],[w,s]]] } };
  }) };
}
