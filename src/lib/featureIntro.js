// Map existence, not an analytics claim or old browser flag, controls onboarding.
export function shouldShowFeatureIntro({ loading, mapCount, requestedMapId, dismissed }) {
  return !loading && mapCount === 0 && !requestedMapId && !dismissed;
}
