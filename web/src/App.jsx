import { useEffect, useState } from "react";
import { get, onSignedOut, token } from "./api.js";
import CartPanel from "./CartPanel.jsx";
import Chat from "./Chat.jsx";
import Profile from "./Profile.jsx";
import SignIn from "./SignIn.jsx";
import SpeakerToggle from "./SpeakerToggle.jsx";

export default function App() {
  const [signedIn, setSignedIn] = useState(Boolean(token.get()));
  const [user, setUser] = useState(null);
  const [turns, setTurns] = useState(0); // the cart reloads after each turn
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [speakerOn, setSpeakerOn] = useState(false); // read replies aloud; off by default

  useEffect(() => {
    onSignedOut(() => {
      setSignedIn(false);
      setNotice("That token is no longer valid. Sign in again.");
    });
  }, []);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    setUser(null);
    setError("");
    if (signedIn) get("/api/me").then(setUser, (e) => setError(e.message));
  }, [signedIn, tries]);

  function start(t) {
    token.set(t);
    setError("");
    setNotice("");
    setSignedIn(true);
  }
  function signOut() {
    token.clear();
    setSignedIn(false);
  }

  if (!signedIn) return <SignIn onToken={start} notice={notice} />;
  if (!user) {
    return (
      <div className="loading">
        <p>{error || "Loading your profile…"}</p>
        {error && (
          <div className="row">
            <button onClick={() => setTries((n) => n + 1)}>Try again</button>
            <button className="quiet" onClick={signOut}>
              Sign out
            </button>
          </div>
        )}
      </div>
    );
  }
  return (
    <div className="app">
      <header className="top">
        <h1>Twiggy Genie</h1>
        <SpeakerToggle on={speakerOn} onChange={setSpeakerOn} />
        <span>{user.name || user.email}</span>
        <button className="quiet" onClick={signOut}>
          Sign out
        </button>
      </header>
      <Chat onTurn={() => setTurns((n) => n + 1)} speak={speakerOn} />
      <aside>
        <Profile user={user} onSaved={setUser} />
        <CartPanel version={turns} />
      </aside>
    </div>
  );
}
