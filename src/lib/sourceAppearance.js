export const sourceCategories = {
  telegram: { label: 'Telegram reports', color: '#183e49' },
  usgs: { label: 'Earthquakes · USGS', color: '#b45309' },
  nasa: { label: 'Natural events · NASA EONET', color: '#007d83' },
  government: { label: 'U.S. public updates', color: '#7954a1' },
};

export function sourceCategory(source, event = {}) {
  if (source?.kind === 'public_updates') return 'government';
  const urls = [source?.url, event.source_url, event.messages?.url];
  for (const url of urls) {
    try {
      const host = new URL(url).hostname.toLowerCase();
      if (host === 'usgs.gov' || host.endsWith('.usgs.gov')) return 'usgs';
      if (host === 'eonet.gsfc.nasa.gov') return 'nasa';
      if (host === 'federalregister.gov' || host.endsWith('.federalregister.gov')) return 'government';
    } catch { /* Missing URLs default to the existing report color. */ }
  }
  return 'telegram';
}

export function reportMarkerAppearance(reports) {
  const categories = [...new Set(reports.map(report => report.sourceCategory || 'telegram'))];
  const colors = categories.map(category => sourceCategories[category]?.color || sourceCategories.telegram.color);
  return { categories, background: colors.length === 1 ? colors[0]
    : `conic-gradient(${colors.map((color, index) => `${color} ${index * 100 / colors.length}% ${(index + 1) * 100 / colors.length}%`).join(', ')})` };
}
