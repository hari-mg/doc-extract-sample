/* The page's side of live reading (SPEC sections 7 and 9): asks the server, and says what happened in words the screens
   are drawn from. No looks here. Every request ends in an answer, whatever the network or the server does:
   "offline" and "unreachable" mean no answer came from the server (for a reading it may still have got the request);
   "dropped" means a reading's answer was lost on the way, so whether the try was counted is not known. */
const STATES = new Set(["ready", "used", "paused", "busy", "off", "elsewhere"]); // elsewhere: a country not served
const OUTCOMES = new Set(["read", "used", "paused", "busy", "off", "failed", "bot", "refused", "elsewhere"]);
export const ASK_MS = 90000; // a sleeping server can take up to a minute to wake
const READ_MS = 75000; // longer than the 60 seconds the server is given for one request

const defaults = () => ({ fetch: (...a) => fetch(...a), online: () => navigator.onLine !== false });
const unreached = (online) => (online() ? "unreachable" : "offline");

export async function status(base, how = {}) {
  const { fetch: ask, online, ms } = { ...defaults(), ms: ASK_MS, ...how };
  try {
    const reply = await ask(`${base}/live`, { signal: AbortSignal.timeout(ms) });
    if (reply.status === 429) return { state: "busy" }; // Google's own answer when every place is taken
    const said = reply.status === 200 ? await reply.json() : null;
    return STATES.has(said?.state) ? said : { state: "unreachable" };
  } catch {
    return { state: unreached(online) }; // no reply, or one that is not ours
  }
}

/* one JSON value a line, however the bytes arrive */
async function* lines(body) {
  const words = new TextDecoder(), parts = body.getReader(); // not "for await": Safari could not, until lately
  let held = "";
  for (;;) {
    const { value: part, done } = await parts.read();
    if (done) return;
    held += words.decode(part, { stream: true });
    const whole = held.split("\n");
    held = whole.pop();
    for (const line of whole) yield JSON.parse(line);
  }
}

export async function read(base, asked, how) {
  const { fetch: ask, online, ms, token, done } = { ...defaults(), ms: READ_MS, done: () => {}, ...how };
  const signal = AbortSignal.timeout(ms);
  let reply;
  try {
    reply = await ask(`${base}/live`, {
      method: "POST", headers: { "content-type": "application/json", "x-bot-token": token },
      body: JSON.stringify(asked), signal,
    });
  } catch {
    return { outcome: signal.aborted ? "dropped" : unreached(online) }; // out of time: it may have been taken
  }
  let started = false;
  try {
    for await (const event of lines(reply.body)) {
      if (event.done) { started = true; done(event.done); continue; }
      if (OUTCOMES.has(event.outcome) && (event.outcome !== "read" || event.result)) return event;
      break;
    }
  } catch { /* cut off, or not our lines */ }
  if (started || reply.status === 200) return { outcome: "dropped" };
  return { outcome: reply.status === 429 ? "busy" : unreached(online) };
}
