// Speech in (Spec 006 story 1): fills the chat box and never sends; Send stays the only way.
import { useSpeech } from "./speech.js";

const BLOCKED = "Microphone blocked: allow it in the browser, or type instead.";
const NOTES = {
  "not-allowed": BLOCKED,
  "service-not-allowed": BLOCKED,
  "no-speech": "I didn't hear anything. Tap the mic and try again.",
  aborted: "", // stopped on purpose
};

export default function MicButton({ lang, onLang, onText, onNote, onStart }) {
  const { canListen, listening, listen, stopListening } = useSpeech();
  if (!canListen) return null; // no recognition in this browser: typing only, as before

  function tap() {
    if (listening) return stopListening();
    onNote("");
    onStart();
    listen(lang, onText, (error) => onNote(NOTES[error] ?? "Voice input stopped. Type instead, or try the mic again."));
  }

  return (
    <>
      <button type="button" className={`quiet mic${listening ? " on" : ""}`} aria-pressed={listening} onClick={tap}>
        {listening ? "Stop listening" : "Speak"}
      </button>
      <select aria-label="Voice language" value={lang} onChange={(e) => onLang(e.target.value)}>
        <option value="en-IN">English (India)</option>
        <option value="hi-IN">Hindi (India)</option>
      </select>
    </>
  );
}
