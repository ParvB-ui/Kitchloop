export const SESSION_EXPIRED = 'kitchloop:session-expired';

/** fetch, plus a readable message when offline and a signal when the session has ended. */
export async function apiFetch(url: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    throw new Error('Could not reach Kitchloop. Check your connection and try again.');
  }
  if (response.status === 401 && url !== '/api/auth/login') window.dispatchEvent(new Event(SESSION_EXPIRED));
  return response;
}

/** Hosting errors are often plain text or empty, so never let parsing them hide the real problem. */
export async function readJson(response: Response): Promise<any> {
  try {
    return await response.json();
  } catch {
    if (response.ok) throw new Error('Kitchloop sent an unexpected reply. Please try again.');
    return {};
  }
}

/** The API sends a sentence, a list of field problems, or an object with a message. */
export function errorText(detail: any, fallback: string): string {
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = detail[0].loc?.at(-1);
    return typeof field === 'string' && field !== 'body' ? `${field.replace(/_/g, ' ')}: ${detail[0].msg}` : detail[0].msg;
  }
  return detail?.message || fallback;
}
