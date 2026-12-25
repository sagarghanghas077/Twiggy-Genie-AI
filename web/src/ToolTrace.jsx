// What Genie did on the server for one reply, in call order.
const NAMES = {
  search_restaurants: "Searched restaurants",
  get_menu: "Read a menu",
  add_to_cart: "Added to cart",
  update_cart_item: "Changed the cart",
  view_cart: "Looked at the cart",
  preview_order: "Priced the order",
  place_order: "Placed the order",
  track_order: "Checked an order",
  cancel_order: "Cancelled an order",
  list_orders: "Listed your orders",
};

export default function ToolTrace({ calls }) {
  if (!calls.length) return null;
  return (
    <details className="trace">
      <summary>
        {calls.length} {calls.length === 1 ? "step" : "steps"} on the server
      </summary>
      <ol>
        {calls.map((c, n) => (
          <li key={n} className={c.ok ? "" : "refused"}>
            {NAMES[c.name] ?? c.name}
            {!c.ok && <> (refused: {c.code})</>}
            {Object.keys(c.args).length > 0 && <code>{JSON.stringify(c.args)}</code>}
          </li>
        ))}
      </ol>
    </details>
  );
}
