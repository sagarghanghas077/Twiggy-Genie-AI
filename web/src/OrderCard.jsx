// A placed order and its live status (FR-017a), as one card that moves along the steps.
// Names are dataset text: shown as plain text, never as markup.
const STEPS = [
  ["PLACED", "Order placed."],
  ["ACCEPTED", "The restaurant accepted your order."],
  ["PREPARING", "Your food is being prepared."],
  ["OUT_FOR_DELIVERY", "Your food is on its way."],
  ["DELIVERED", "Delivered. Enjoy your meal."],
];

export default function OrderCard({ order }) {
  const now = STEPS.findIndex(([s]) => s === order.status);
  const done = order.status === "DELIVERED";
  const what = order.items.map((i) => `${i.quantity} × ${i.name}`).join(", ");
  const cancelled = order.status === "CANCELLED";
  // The steps change only their look, so the current one is also said in words (screen readers).
  const said = order.stopped
    ? "Live status stopped; ask Genie where your order is."
    : cancelled
      ? "This order was cancelled."
      : (STEPS[now]?.[1] ?? "");
  return (
    <div className="sh">
      <article className="rec" aria-label="Your order">
        <h3>Your order</h3>
        <p className="muted">
          {order.restaurant.name}, {what}, <span className="money">₹{order.total}</span>
        </p>
        <div className="dash" />
        <p className="sr" role="status">
          {said}
        </p>
        {cancelled ? (
          <p className="note err">This order was cancelled.</p>
        ) : (
          <ol className="steps">
            {STEPS.map(([s, text], i) => (
              <li key={s} className={i < now || done ? "d" : i === now ? "n" : ""} aria-current={i === now ? "step" : undefined}>
                <span>{text}</span>
                <span>{order.times?.[s] ?? ""}</span>
              </li>
            ))}
          </ol>
        )}
        {order.stopped && <p className="muted">Live status stopped; ask Genie where your order is.</p>}
      </article>
    </div>
  );
}
