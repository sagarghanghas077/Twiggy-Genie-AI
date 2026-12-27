import { useEffect, useState } from "react";
import { get, onSignedOut, send, token } from "./api.js";
import { Bowl, Mark } from "./Art.jsx";
import CartPanel from "./CartPanel.jsx";
import Chat from "./Chat.jsx";
import Profile from "./Profile.jsx";
import SignIn from "./SignIn.jsx";
import SpeakerToggle from "./SpeakerToggle.jsx";

export default function App() {
  const [signedIn, setSignedIn] = useState(Boolean(token.get()));
  const [user, setUser] = useState(null);
  const [turns, setTurns] = useState(0); // the cart reloads after each turn
  const [cart, setCart] = useState(null);
  const [cartError, setCartError] = useState("");
  const [sheet, setSheet] = useState(false); // phones: the cart and profile slide up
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
    setCart(null); // a new session never shows the last one's cart
    setCartError("");
    setSheet(false); // nor its open sheet, however it ended
    if (signedIn) get("/api/me").then(setUser, (e) => setError(e.message));
  }, [signedIn, tries]);

  useEffect(() => {
    if (!user) return;
    let live = true; // a reply after sign-out or a newer load is dropped
    get("/api/cart").then(
      (c) => {
        if (!live) return;
        setCart(c);
        setCartError("");
      },
      (e) => live && setCartError(e.message),
    );
    return () => {
      live = false;
    };
  }, [user, turns]);
  useEffect(() => {
    if (!sheet) return;
    const close = (e) => e.key === "Escape" && setSheet(false);
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [sheet]);

  function start(t) {
    token.set(t);
    setError("");
    setNotice("");
    setSignedIn(true);
  }
  function signOut() {
    send("/api/auth/logout", "POST").catch(() => {}); // the server forgets this token too
    token.clear(); // after: the request above has already read it
    setSignedIn(false);
  }

  if (!signedIn) return <SignIn onToken={start} notice={notice} />;
  if (!user) {
    return (
      <div className="center">
        <Bowl color="#cfd7dc" size={120} />
        {error ? (
          <>
            <h2>Your profile did not load</h2>
            <p className="muted">{error}</p>
            <div className="row">
              <button className="btn" onClick={() => setTries((n) => n + 1)}>
                Try again
              </button>
              <button className="btn q" onClick={signOut}>
                Sign out
              </button>
            </div>
          </>
        ) : (
          <h2>Loading your profile…</h2>
        )}
      </div>
    );
  }
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;
  const bar = count > 0 && (
    <button type="button" className="bar mob" onClick={() => setSheet(true)}>
      <span>
        Cart: {count} {count === 1 ? "item" : "items"}
      </span>
      <span className="money">₹{cart.total}</span>
    </button>
  );
  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <Mark size={28} />
          Twiggy Genie
        </div>
        <div className="row">
          <SpeakerToggle on={speakerOn} onChange={setSpeakerOn} />
          <button className="btn q s desk" onClick={signOut}>
            Sign out
          </button>
          <button className="btn q s mob" aria-expanded={sheet} onClick={() => setSheet(!sheet)}>
            {count ? `Cart: ${count}` : "Profile"}
          </button>
        </div>
      </header>
      <div className="main">
        <Chat onTurn={() => setTurns((n) => n + 1)} speak={speakerOn} bar={bar} />
        {sheet && <button className="scrim mob" aria-label="Close cart and profile" onClick={() => setSheet(false)} />}
        <aside className={sheet ? "open" : ""}>
          <CartPanel cart={cart} error={cartError} />
          <Profile user={user} onSaved={setUser} />
          <button className="btn q w mob" onClick={signOut}>
            Sign out
          </button>
        </aside>
      </div>
    </div>
  );
}
