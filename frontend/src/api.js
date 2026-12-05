// Small helpers for talking to the Python API.
// On an error the server sends {"detail": "message"}; we throw an Error with that message
// so the page can show it.

async function handle(response) {
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null; // not JSON (for example a proxy error page)
  }
  if (!response.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return body;
}

export async function getJSON(url) {
  return handle(await fetch(url));
}

export async function postJSON(url, data) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  return handle(response);
}
