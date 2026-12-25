// The order Genie wants to place, as the server priced it. Dish and restaurant names are
// dataset text: shown as plain text, never as markup. `preview.message` is not shown: it is
// written for the model, and its facts (over budget, the second yes) come from fields below.
export default function PreviewCard({ preview, canConfirm, onConfirm }) {
  const second = preview.stage === "second";
  return (
    <article className="receipt" aria-label="Order preview">
      {second ? (
        <p>Orders above ₹2,000 need a second confirmation.</p>
      ) : (
        <>
          <h3>{preview.restaurant.name}</h3>
          <ul>
            {preview.items.map((i) => (
              <li key={i.dish_id}>
                <span>
                  {i.name} × {i.quantity}
                </span>
                <span className="money">₹{i.line_total}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="total">
        <span>Total</span>
        <span className="money">₹{preview.total}</span>
      </p>
      {!second && <p>Arrives in about {preview.eta_minutes} minutes.</p>}
      {preview.over_budget && (
        <p className="warn">
          ₹{preview.over_by} over your budget of ₹{preview.budget}.
        </p>
      )}
      {!second && preview.requires_second_confirmation && (
        <p>Above ₹2,000, Genie asks you to confirm twice.</p>
      )}
      {canConfirm ? (
        <button className="confirm" onClick={() => onConfirm(preview.confirmation_id)}>
          {second ? "Confirm again and place" : "Confirm and place order"}
        </button>
      ) : (
        <p className="faded">This preview is closed.</p>
      )}
    </article>
  );
}
