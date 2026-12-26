// Speech out (Spec 006 story 2): off by default; hidden where the browser cannot speak.
import { canSpeak, stopSpeaking } from "./speech.js";

export default function SpeakerToggle({ on, onChange }) {
  if (!canSpeak()) return null;
  function flip() {
    if (on) stopSpeaking();
    onChange(!on);
  }
  return (
    <button type="button" className={`quiet speaker${on ? " on" : ""}`} aria-pressed={on} onClick={flip}>
      Read replies aloud
    </button>
  );
}
