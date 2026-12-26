import { useEffect, useRef, useState } from "react";
import { events } from "./api.js";
import MicButton from "./MicButton.jsx";
import { say, stopSpeaking } from "./speech.js";
import PreviewCard from "./PreviewCard.jsx";
import ToolTrace from "./ToolTrace.jsx";

const STATUS = {
  PLACED: "Order placed.",
  ACCEPTED: "The restaurant accepted your order.",
  PREPARING: "Your food is being prepared.",
  OUT_FOR_DELIVERY: "Your food is on its way.",
  DELIVERED: "Delivered. Enjoy your meal.",
  CANCELLED: "This order was cancelled.",
};

let nextId = 0;

export default function Chat({ onTurn, speak = false }) {
  const [messages, setMessages] = useState([]);
  const [conversation, setConversation] = useState(null);
  const [openId, setOpenId] = useState(null); // the preview a Confirm press may place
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

  const add = (m) => {
    const id = nextId++;
    setMessages((all) => [...all, { id, tools: [], ...m }]);
    return id;
  };
  const change = (id, f) => setMessages((all) => all.map((m) => (m.id === id ? f(m) : m)));

  // Order status pushed by the server until delivered or cancelled (FR-017a).
  async function follow(orderId) {
    const stop = new AbortController();
    streams.current.add(stop);
    let final = false; // DELIVERED or CANCELLED arrived
    try {
      for await (const { event, data } of events(`/api/orders/${orderId}/events`, null, stop.signal)) {
        if (event !== "status") break; // an error event: the order went away
        add({ who: "status", text: STATUS[data.status] ?? data.status });
        final = ["DELIVERED", "CANCELLED"].includes(data.status);
      }
    } catch {
      // reported below
    } finally {
      if (!final && !stop.signal.aborted) {
        add({ who: "status", text: "Live status stopped; ask Genie where your order is." });
      }
      streams.current.delete(stop);
    }
  }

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
          if (data.order) follow(data.order.id);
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
        {!messages.length && (
          <div className="hello">
            <p>Ask for food the way you would ask a friend. For example:</p>
            <ul>
              <li>something spicy under 300 that arrives in 30 minutes</li>
              <li>a light lunch, no dairy</li>
              <li>where is my last order?</li>
            </ul>
          </div>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.who}${m.pending ? " pending" : ""}`}>
            {m.text && <p>{m.text}</p>}
            {m.pending && !m.text && <p className="faded">Genie is working…</p>}
            <ToolTrace calls={m.tools} />
            {m.preview && (
              <PreviewCard
                preview={m.preview}
                canConfirm={!busy && m.preview.confirmation_id === openId}
                onConfirm={(id) => turn({ confirm: id }, "Confirm")}
              />
            )}
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="say" onSubmit={submit}>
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
        <MicButton key={round} lang={voiceLang} onLang={setVoiceLang} onText={heard} onNote={setVoiceNote} onStart={listening} />
        <button type="submit" disabled={busy || !text.trim()}>
          Send
        </button>
        <button type="button" className="quiet" onClick={restart} disabled={busy}>
          New chat
        </button>
      </form>
      {voiceNote && (
        <p role="status" className="faded voice-note">
          {voiceNote}
        </p>
      )}
    </section>
  );
}
