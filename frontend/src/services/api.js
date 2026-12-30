const TOKEN_KEY = "datax.token";
export const SESSION_ENDED = "datax:session-ended";
const OFFLINE = "DataX cannot reach the server. Check that the API is running.";

export const token = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (value) => localStorage.setItem(TOKEN_KEY, value),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

const authHeaders = () => (token.get() ? { Authorization: `Bearer ${token.get()}` } : {});

function fail(status, text) {
  let detail;
  try {
    detail = JSON.parse(text).detail;
  } catch {
    /* not JSON: a proxy or server error page */
  }
  if (status === 401 && token.get()) {
    token.clear();
    window.dispatchEvent(new Event(SESSION_ENDED));
  }
  const fallback = [502, 503, 504].includes(status) ? OFFLINE : status >= 500 ? "The server ran into a problem. Try again, and check the API log if it repeats."
    : `The request failed (${status}).`;
  return new ApiError(typeof detail === "string" ? detail : fallback, status);
}

const offline = () => new ApiError(OFFLINE, 0);

async function send(method, path, body) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: { ...authHeaders(), ...(body !== undefined && { "Content-Type": "application/json" }) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw offline();
  }
  if (!response.ok) throw fail(response.status, await response.text());
  return response;
}

async function json(method, path, body) {
  const response = await send(method, path, body);
  return response.status === 204 ? null : response.json();
}

/** XMLHttpRequest instead of fetch, because only it reports upload progress. */
function sendFile(path, file, fields = {}, onProgress = () => {}) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file);
    Object.entries(fields).forEach(([key, value]) => form.append(key, value));
    const request = new XMLHttpRequest();
    request.open("POST", `/api${path}`);
    Object.entries(authHeaders()).forEach(([key, value]) => request.setRequestHeader(key, value));
    request.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    request.onload = () => (request.status < 300 ? resolve(JSON.parse(request.responseText))
      : reject(fail(request.status, request.responseText)));
    request.onerror = () => reject(offline());
    request.send(form);
  });
}

export const api = {
  get: (path) => json("GET", path),
  post: (path, body = {}) => json("POST", path, body),
  put: (path, body) => json("PUT", path, body),
  patch: (path, body) => json("PATCH", path, body),
  delete: (path) => json("DELETE", path),

  upload: (file, fields, onProgress) => sendFile("/datasets", file, fields, onProgress),
  sheets: (file) => sendFile("/datasets/sheets", file),

  async download(path) {
    const response = await send("GET", path);
    const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") || "")?.[1] || "download";
    const url = URL.createObjectURL(await response.blob());
    const link = Object.assign(document.createElement("a"), { href: url, download: name });
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  },
};
