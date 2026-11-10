export async function withTimeout(operation, milliseconds = 25000) {
  let timer;
  try {
    return await Promise.race([
      operation,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('The connection is taking too long. Please try again.')), milliseconds);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

export function fetchWithTimeout(input, options = {}) {
  const timeout = AbortSignal.timeout(20000);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;
  return fetch(input, { ...options, signal });
}
