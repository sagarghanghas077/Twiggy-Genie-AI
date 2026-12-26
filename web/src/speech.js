// The browser's own speech support (Spec 006): no library, no server, no key. Some browsers
// send recorded speech to their own speech service; the app adds none of its own.
import { useEffect, useRef, useState } from "react";

const Recognition = () => window.SpeechRecognition || window.webkitSpeechRecognition;

export function useSpeech() {
  const [listening, setListening] = useState(false);
  const current = useRef(null); // the recognition running now, if any
  useEffect(() => () => current.current?.abort(), []); // leaving the page stops listening

  // One phrase per call: final text only, so the box never changes while the user reads it.
  function listen(lang, onText, onError) {
    const Speech = Recognition();
    const r = new Speech();
    r.lang = lang;
    r.interimResults = false;
    r.continuous = false;
    r.onresult = (e) => onText(e.results[0][0].transcript);
    r.onerror = (e) => onError(e.error);
    r.onend = () => {
      current.current = null;
      setListening(false);
    };
    current.current = r;
    setListening(true);
    try {
      r.start();
    } catch {
      // it never started, so onend will not come: reset here, or the mic stays stuck
      current.current = null;
      setListening(false);
      onError("start-failed");
    }
  }

  return {
    canListen: Boolean(Recognition()),
    listening,
    listen,
    stopListening: () => current.current?.stop(),
  };
}

// Speech out (story 2). One reply at a time: a new one stops whatever is still being read.
export const canSpeak = () => "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
export const stopSpeaking = () => window.speechSynthesis?.cancel();
export function say(text, lang) {
  stopSpeaking();
  const u = new window.SpeechSynthesisUtterance(text);
  u.lang = lang;
  window.speechSynthesis.speak(u);
}
