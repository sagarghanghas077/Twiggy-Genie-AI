import { useEffect, useState } from "react";
import { get } from "./api.js";

// The cart as the server has it; reloaded after every turn (`version` changes).
export default function CartPanel({ version }) {
  const [cart, setCart] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    get("/api/cart")
      .then((c) => {
        setCart(c);
        setError("");
      })
      .catch((e) => setError(e.message));
  }, [version]);

  return (
    <section className="panel" aria-live="polite">
      <h2>Cart</h2>
      {error && <p className="error">{error}</p>}
      {cart && !cart.items.length && <p className="faded">Empty. Ask Genie for something.</p>}
      {cart?.items.length > 0 && (
        <>
          <p>{cart.restaurant.name}</p>
          <ul className="lines">
            {cart.items.map((i) => (
              <li key={i.dish_id}>
                <span>
                  {i.name} × {i.quantity}
                </span>
                <span className="money">₹{i.line_total}</span>
              </li>
            ))}
          </ul>
          <p className="total">
            <span>Total</span>
            <span className="money">₹{cart.total}</span>
          </p>
          {cart.message && <p className={cart.over_budget ? "warn" : ""}>{cart.message}</p>}
        </>
      )}
    </section>
  );
}
