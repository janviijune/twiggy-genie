export async function api(path, { token, body, method } = {}) {
  const headers = body === undefined ? {} : { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, {
    method: method || (body === undefined ? "GET" : "POST"),
    body: body === undefined ? undefined : JSON.stringify(body),
    headers,
  });
  const payload = await response.json();
  if (!response.ok) {
    const detail = payload.detail;
    throw new Error(typeof detail === "string" ? detail : "Check the form and try again.");
  }
  return payload;
}

export async function stream(path, { token, body, onEvent, signal }) {
  const headers = { Authorization: `Bearer ${token}`, Accept: "text/event-stream" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    headers,
    method: body === undefined ? "GET" : "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) throw new Error("Couldn’t connect. Please try again.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const name = block.split("\n").find((line) => line.startsWith("event: "));
        const data = block.split("\n").find((line) => line.startsWith("data: "));
        if (name && data) onEvent(name.slice(7), JSON.parse(data.slice(6)));
      }
    }
  } finally {
    reader.releaseLock();
  }
}
