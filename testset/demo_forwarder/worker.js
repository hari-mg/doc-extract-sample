// For testset/demo_run.py only, on this machine (wrangler dev): passes one model call to Workers AI through the
// Cloudflare sign-in here. No key is read or sent. It is never deployed.
export default {
  async fetch(request, env) {
    if (request.method !== "POST" || request.headers.get("content-type") !== "application/json") {
      return new Response("no", { status: 404 });
    }
    const { model, input } = await request.json();
    try {
      return Response.json({ success: true, result: await env.AI.run(model, input) });
    } catch (error) {
      const message = String(error?.message ?? error).slice(0, 600);
      const code = Number(message.match(/^(\d{4}):/)?.[1]) || 0;
      return Response.json({ success: false, errors: [{ code, message }] }, { status: code ? 400 : 502 });
    }
  },
};
