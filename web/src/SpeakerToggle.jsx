// Speech out (Spec 006 story 2): off by default; hidden where the browser cannot speak.
import { SpeakerIcon } from "./Art.jsx";
import { canSpeak, stopSpeaking } from "./speech.js";

export default function SpeakerToggle({ on, onChange }) {
  if (!canSpeak()) return null;
  function flip() {
    if (on) stopSpeaking();
    onChange(!on);
  }
  return (
    <button
      type="button"
      className={`btn q s speaker${on ? " on" : ""}`}
      aria-label="Read replies aloud"
      aria-pressed={on}
      onClick={flip}
    >
      <SpeakerIcon />
      <span className="desk">Read replies aloud</span>
    </button>
  );
}
