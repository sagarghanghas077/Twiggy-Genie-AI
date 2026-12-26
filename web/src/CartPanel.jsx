// The cart as the server has it; App loads it after every turn.
export default function CartPanel({ cart, error }) {
  return (
    <section className="panel" aria-live="polite">
      <h2>Cart</h2>
      {error && <p className="note err">{error}</p>}
      {cart && !cart.items.length && <p className="muted">Empty. Ask Genie for something.</p>}
      {cart?.items.length > 0 && (
        <>
          <p className="muted">{cart.restaurant.name}</p>
          {cart.items.map((i) => (
            <p className="ln" key={i.dish_id}>
              <span>
                {i.quantity} × {i.name}
              </span>
              <span className="money">₹{i.line_total}</span>
            </p>
          ))}
          <p className="ln tot">
            <span>Total</span>
            <span className="money">₹{cart.total}</span>
          </p>
          {cart.message && <p className={cart.over_budget ? "note err" : "note"}>{cart.message}</p>}
        </>
      )}
    </section>
  );
}
