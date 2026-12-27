// The browser's own speech support (Spec 006): no library, no server, no key. Some browsers
// send recorded speech to their own speech service; the app adds none of its own.
import { useEffect, useRef, useState } from "react";

const Recognition = () => window.SpeechRecognition || window.webkitSpeechRecognition;
export const canListen = () => Boolean(Recognition());

export function useSpeech() {
  const [listening, setListening] = useState(false);
  const current = useRef(null); // the recognition running now, if any
  useEffect(() => () => current.current?.abort(), []); // leaving the page stops listening

  // One phrase per call, given to onText once when listening ends. Each event carries the full
  // list of results so far, and a better guess replaces its own entry (on the live page Chrome
  // re-sent "Some", "Something", "Something sp", ... as one entry), so the phrase is the latest
  // list joined. Appending every event, as the first version did, repeated each guess.
  function listen(lang, onText, onError) {
    const Speech = Recognition();
    const r = new Speech();
    let phrase = "";
    r.lang = lang;
    r.interimResults = false;
    r.continuous = false;
    r.onresult = (e) => {
      phrase = Array.from(e.results, (result) => result[0].transcript.trim())
        .filter(Boolean)
        .join(" ");
    };
    r.onerror = (e) => onError(e.error);
    r.onend = () => {
      current.current = null;
      setListening(false);
      if (phrase) onText(phrase);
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
// What a person would say aloud: no emoji, markdown marks, dish codes or order ids (the card
// and the page show those); rupees and ratings as words. Seen on the live page: the voice read
// "D1815 times 1" and named the party-popper emoji.
export function speakable(text) {
  return text
    .replace(/\p{Extended_Pictographic}|[\u{1F3FB}-\u{1F3FF}\uFE0F\u200D]/gu, "") // emoji, skin tones, joiners
    .replace(/[*_`#]/g, "") // markdown
    .replace(/\s*\bD\d{4}\s*[×x]\s*\d+[;,]?/g, "") // preview items "D1815 ×1;", with their separator
    .replace(/\s*\(?\bD\d{4}\b\)?/g, "") // other dish codes, "(D1815)": the list's commas stay
    // order ids, whole or cut to 8 characters ("37b791c6…"), bare, "#…" or "(…)"; 8 characters
    // count only with a digit and a letter, so words like "facade" and numbers stay
    .replace(/\s*[#(]?\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b\)?/gi, "")
    .replace(/\s*[#(]?\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8}\b-?…?\)?/gi, "")
    .replace(/₹\s?(\d+(?:,\d+)*)/g, "$1 rupees")
    .replace(/(?<![\d.])(\d(?:\.\d)?)\/5\b/g, "$1 out of 5") // ratings only; "26/12", "15/5" stay
    .replace(/\s+/g, " ")
    .trim();
}

// The voice follows the reply's own script: Hindi (India) when at least a quarter of the letters
// are Devanagari, English (India) otherwise, which also reads Hinglish written in Latin letters.
// Not "most": a Hindi reply still carries Latin dish and restaurant names and the English preview
// line code adds (seen live: 37% Devanagari, read by the English voice).
export function voiceFor(text) {
  const devanagari = (text.match(/\p{Script=Devanagari}/gu) || []).length;
  const latin = (text.match(/\p{Script=Latin}/gu) || []).length;
  return devanagari > 0 && devanagari * 4 >= devanagari + latin ? "hi-IN" : "en-IN";
}

export function say(text) {
  stopSpeaking();
  const words = speakable(text);
  if (!words) return;
  const u = new window.SpeechSynthesisUtterance(words);
  u.lang = voiceFor(words);
  window.speechSynthesis.speak(u);
}
