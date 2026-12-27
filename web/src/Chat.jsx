import { useEffect, useRef, useState } from "react";
import { CHAT, events, token } from "./api.js";
import { ArrowIcon, Bowl, Mark } from "./Art.jsx";
import MicButton, { VoiceLanguage } from "./MicButton.jsx";
import OrderCard from "./OrderCard.jsx";
import { say, stopSpeaking } from "./speech.js";
import PreviewCard from "./PreviewCard.jsx";
import ToolTrace from "./ToolTrace.jsx";

const EXAMPLES = ["something spicy under 300 that arrives in 30 minutes", "a light lunch, no dairy", "where is my last order?"];
const clock = () => new Date().toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

let nextId = 0;

// Which account saved the chat: a one-way tag (32-bit FNV-1a), so no second copy of the
// token sits in sessionStorage.
const owner = () => {
  let h = 0x811c9dc5;
  for (const c of token.get() ?? "") h = Math.imul(h ^ c.charCodeAt(0), 0x01000193) >>> 0;
  return h.toString(36);
};

// The chat saved in this tab before a refresh, if it belongs to the account signed in now.
// A reply still streaming at the refresh is not resumed: it may even have placed an order,
// so it says so, and its preview can no longer be confirmed from here.
const CUT =
  "The page was refreshed before this reply finished, so it may be incomplete and an order may already be placed. Ask \"where is my last order?\" before ordering again.";
function saved() {
  try {
    const s = JSON.parse(sessionStorage.getItem(CHAT));
    if (s?.owner !== owner()) return null;
    nextId = Math.max(nextId, ...s.messages.map((m) => m.id + 1));
    if (s.messages.some((m) => m.pending)) s.openId = null;
    s.messages = s.messages.map((m) =>
      m.pending ? { ...m, pending: false, text: m.text ? `${m.text}\n\n${CUT}` : CUT } : m,
    );
    return s;
  } catch {
    return null; // nothing saved, or storage is blocked
  }
}

// `bar`, when given, sits between the log and the box (the phone's cart bar).
// The money line code adds to a reply ("Preview: D0018 ×1; total ₹343; about 39 minutes. ...")
// repeats the card shown under it, with dish ids instead of names, so the page hides it while
// a first-stage card shows; the card carries the same facts (total, ETA, over budget, the
// second yes). MCP and eval clients still get it in the reply, and read-aloud still says it.
const MONEY_LINE = /\n\nPreview: [^\n]*$/;
const shown = (m) => (m.preview?.stage === "first" ? m.text.replace(MONEY_LINE, "") : m.text);

export default function Chat({ onTurn, speak = false, bar = null }) {
  const [restored] = useState(saved);
  const [messages, setMessages] = useState(restored?.messages ?? []);
  const [conversation, setConversation] = useState(restored?.conversation ?? null);
  const [openId, setOpenId] = useState(restored?.openId ?? null); // the preview a Confirm press may place
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [voiceLang, setVoiceLang] = useState("en-IN");
  const [voiceNote, setVoiceNote] = useState(""); // why listening stopped, if it failed
  const end = useRef(null);
  const streams = useRef(new Set()); // open order-status streams, closed on new chat or leaving

  const stopStreams = () => {
    streams.current.forEach((c) => c.abort());
    streams.current.clear();
  };
  useEffect(() => stopStreams, []);
  const onScreen = useRef(true); // false once the chat is gone (sign out): a late reply is not read
  useEffect(() => {
    onScreen.current = true;
    return () => {
      onScreen.current = false;
      stopSpeaking(); // leaving the page stops reading aloud
    };
  }, []);
  const speakNow = useRef(speak); // read when the turn ends, so a toggle mid-turn counts
  speakNow.current = speak;

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" }); // braces: newer browsers return a promise
  }, [messages]);
  useEffect(() => {
    try {
      sessionStorage.setItem(CHAT, JSON.stringify({ owner: owner(), messages, conversation, openId }));
    } catch {
      // full or blocked: the chat still works, it just won't survive a refresh
    }
  }, [messages, conversation, openId]);

  const add = (m) => {
    const id = nextId++;
    setMessages((all) => [...all, { id, tools: [], ...m }]);
    return id;
  };
  const change = (id, f) => setMessages((all) => all.map((m) => (m.id === id ? f(m) : m)));

  // Order status pushed by the server until delivered or cancelled (FR-017a); it moves the
  // order card in message `id` along its steps.
  async function follow(id, orderId) {
    const order = (f) => change(id, (m) => ({ ...m, order: f(m.order) }));
    const stop = new AbortController();
    streams.current.add(stop);
    let final = false; // DELIVERED or CANCELLED arrived
    try {
      for await (const { event, data } of events(`/api/orders/${orderId}/events`, null, stop.signal)) {
        if (event !== "status") break; // an error event: the order went away
        order((o) => ({ ...o, status: data.status, times: { ...o.times, [data.status]: clock() } }));
        final = ["DELIVERED", "CANCELLED"].includes(data.status);
      }
    } catch {
      // reported below
    } finally {
      if (!final && !stop.signal.aborted) {
        order((o) => ({ ...o, stopped: true }));
      }
      streams.current.delete(stop);
    }
  }
  useEffect(() => {
    // orders still on their way when the page was refreshed: follow them again
    for (const m of restored?.messages ?? []) {
      const o = m.order;
      if (o && !o.stopped && !["DELIVERED", "CANCELLED"].includes(o.status)) follow(m.id, o.id);
    }
  }, []); // once, on load

  async function turn(body, shown) {
    setBusy(true);
    stopSpeaking(); // a new message: stop reading the last reply
    sent.current += 1; // and stop the mic (Send or Confirm); late words are dropped
    setRound((n) => n + 1);
    let said = ""; // the final text of this turn, read aloud when the speaker is on
    add({ who: "you", text: shown });
    const reply = add({ who: "genie", text: "", pending: true });
    let ended = false; // a done or error event arrived
    try {
      for await (const { event, data } of events("/api/genie/chat", {
        ...body,
        conversation_id: conversation ?? undefined,
      })) {
        if (event === "ready") setConversation(data.conversation_id); // kept even if it fails
        else if (event === "token") change(reply, (m) => ({ ...m, text: m.text + data.text }));
        else if (event === "tool") change(reply, (m) => ({ ...m, tools: [...m.tools, data] }));
        else if (event === "error") {
          ended = true;
          said = data.error.message;
          change(reply, (m) => ({ ...m, text: data.error.message, pending: false }));
        } else if (event === "done") {
          ended = true;
          // done.reply replaces the draft: it is the reply, with the money line code adds
          said = data.reply;
          change(reply, (m) => ({ ...m, text: data.reply, tools: data.tool_calls, preview: data.preview, pending: false }));
          setConversation(data.conversation_id);
          setOpenId(data.open_preview_id); // the server says which preview a yes would place
          if (data.order) {
            change(reply, (m) => ({ ...m, order: { ...data.order, times: {} } }));
            follow(reply, data.order.id);
          }
        }
      }
      if (!ended) throw new Error("The connection dropped before Genie finished. Check the cart.");
    } catch (err) {
      // a chat quiet for a day is gone on the server: start a new one
      const gone = err.status === 404 && conversation;
      if (gone) {
        setConversation(null);
        setOpenId(null);
      }
      const text = gone ? "That chat expired, so I started a new one. Send your message again." : err.message;
      said = text;
      change(reply, (m) => ({ ...m, text, pending: false }));
    } finally {
      setBusy(false);
      onTurn();
      if (speakNow.current && said && onScreen.current) {
        try {
          say(said); // once, never the streamed draft; the voice follows the reply's script
        } catch {
          // a browser that cannot speak after all: the chat goes on without voice
        }
      }
    }
  }

  function ask(message) {
    if (!busy) turn({ message }, message); // an example: whatever is typed stays in the box
  }
  function submit(e) {
    e.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    setText("");
    turn({ message }, message);
  }

  // Spoken words join what is already typed; the box limit applies as it does to typing. Words
  // that arrive after a Send or New chat (the mic can take a moment to close) are dropped.
  const sent = useRef(0); // counts Sends and New chats
  const [round, setRound] = useState(0); // the same count, as the mic's key: a new one stops it
  const listenedAt = useRef(0); // the count when listening started
  function listening() {
    stopSpeaking();
    listenedAt.current = sent.current;
  }
  function heard(words) {
    if (listenedAt.current !== sent.current) return;
    setText((t) => (t.trim() ? `${t.trimEnd()} ${words}` : words).slice(0, 1000));
  }

  function restart() {
    stopSpeaking();
    sent.current += 1;
    setRound((n) => n + 1);
    stopStreams();
    setMessages([]);
    setConversation(null);
    setOpenId(null);
  }

  return (
    <section className="chat">
      <div className="log" aria-live="polite">
        <div className="lane">
          {!messages.length && (
            <div className="hello">
              <Bowl color="#e2a400" kind="swirl" size={88} />
              <h2>What are you hungry for?</h2>
              <p className="muted">Ask for food the way you would ask a friend. For example:</p>
              <div className="ex">
                {EXAMPLES.map((t) => (
                  <button key={t} type="button" disabled={busy} onClick={() => ask(t)}>
                    {t}
                    <ArrowIcon />
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) =>
            m.who === "you" ? (
              <p key={m.id} className="you">
                {m.text}
              </p>
            ) : (
              <div key={m.id} className="gen">
                <div className="av">
                  <Mark size={20} />
                </div>
                <div>
                  {m.text && <p className="said">{shown(m)}</p>}
                  {m.pending && !m.text && (
                    <p>
                      <b>Genie is working…</b>
                      <span className="dots" aria-hidden="true">
                        <i />
                        <i />
                        <i />
                      </span>
                    </p>
                  )}
                  {m.preview && (
                    <PreviewCard
                      preview={m.preview}
                      canConfirm={!busy && m.preview.confirmation_id === openId}
                      onConfirm={(id) => turn({ confirm: id }, "Confirm")}
                    />
                  )}
                  {m.order && <OrderCard order={m.order} />}
                  <ToolTrace calls={m.tools} />
                </div>
              </div>
            ),
          )}
          <div ref={end} />
        </div>
      </div>
      {bar}
      <form className="comp" onSubmit={submit}>
        {voiceNote && (
          <p role="status" className="voice-note">
            {voiceNote}
          </p>
        )}
        <div className="say">
          <MicButton key={round} lang={voiceLang} onText={heard} onNote={setVoiceNote} onStart={listening} />
          <label className="sr" htmlFor="say">
            Message Genie
          </label>
          <input
            id="say"
            autoComplete="off"
            maxLength={1000}
            placeholder="What would you like to eat?"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button type="submit" className="btn" disabled={busy || !text.trim()}>
            Send
          </button>
        </div>
        <div className="under">
          <VoiceLanguage lang={voiceLang} onLang={setVoiceLang} />
          <button type="button" className="new" onClick={restart} disabled={busy}>
            New chat
          </button>
        </div>
      </form>
    </section>
  );
}
