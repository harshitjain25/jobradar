// Every browser call to /api/... lands here and is forwarded to the FastAPI server.
// Why a proxy instead of calling FastAPI from the browser:
//   - the API address is read when the server runs (API_URL), so one built image works anywhere
//   - the API token (JOBRADAR_API_TOKEN) is added here, on the server, and never reaches the browser
//   - the browser talks to one origin, so no CORS setup is needed
const API_URL = () => process.env.API_URL ?? "http://localhost:8000";

async function forward(request: Request, ctx: RouteContext<"/api/[...path]">): Promise<Response> {
  const { path } = await ctx.params;
  const target = `${API_URL()}/api/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`;
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType); // keeps the multipart boundary for uploads
  if (process.env.JOBRADAR_API_TOKEN) headers.set("authorization", `Bearer ${process.env.JOBRADAR_API_TOKEN}`);

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
    });
    return new Response(upstream.status === 204 ? null : await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: { "content-type": upstream.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json({ detail: "The JobRadar API is not reachable." }, { status: 502 });
  }
}

export { forward as GET, forward as POST, forward as PUT, forward as PATCH, forward as DELETE };
