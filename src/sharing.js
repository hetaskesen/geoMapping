export function canShareMap(plan) {
  return plan === 'Individual Premium' || plan === 'Business Premium';
}

export function sharedMapToken(page) {
  const match = /^share\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i.exec(page);
  return match?.[1] || null;
}
