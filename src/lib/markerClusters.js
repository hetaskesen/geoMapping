// Group locations by their screen distance, so zooming in separates them naturally.
export function clusterMapLocations(groups, project, radius = 60) {
  const buckets = new Map();
  const clusters = [];
  for (const group of groups) {
    const { x, y } = project(group.coordinates);
    const bx = Math.floor(x / radius);
    const by = Math.floor(y / radius);
    let match;
    for (let dx = -1; dx <= 1 && !match; dx++) {
      for (let dy = -1; dy <= 1 && !match; dy++) {
        match = buckets.get(`${bx + dx},${by + dy}`)?.find(cluster => Math.hypot(cluster.x - x, cluster.y - y) < radius);
      }
    }
    if (match) match.locations.push(group);
    else {
      const cluster = { x, y, locations: [group] };
      const key = `${bx},${by}`;
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key).push(cluster);
      clusters.push(cluster);
    }
  }
  return clusters.map(({ locations }) => locations.length === 1 ? locations[0] : {
    key: locations.map(group => group.key).sort().join('|'),
    coordinates: locations[0].coordinates,
    locations,
    reports: locations.flatMap(group => group.reports),
    uncertain: locations.some(group => group.uncertain),
  });
}
