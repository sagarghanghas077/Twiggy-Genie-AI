// The order Genie wants to place, as the server priced it. Dish and restaurant names are
// dataset text: shown as plain text, never as markup. `preview.message` is not shown: it is
// written for the model, and its facts (over budget, the second yes) come from fields below.
export default function PreviewCard({ preview, canConfirm, onConfirm }) {
  const second = preview.stage === "second";
  return (
    <div className="sh">
      <article className="rec" aria-label="Order preview">
        <h3>{second ? "Confirm once more" : "Order preview"}</h3>
        {second ? (
          <p className="muted">Orders above ₹2,000 need a second confirmation.</p>
        ) : (
          <>
            <p className="muted">{preview.restaurant.name}</p>
            <div className="dash" />
            {preview.items.map((i) => (
              <p className="ln" key={i.dish_id}>
                <span>
                  {i.quantity} × {i.name}
                </span>
                <span className="money">₹{i.line_total}</span>
              </p>
            ))}
          </>
        )}
        <p className="ln tot">
          <span>Total</span>
          <span className="money">₹{preview.total}</span>
        </p>
        {!second && <p className="eta">Arrives in about {preview.eta_minutes} minutes.</p>}
        {preview.over_budget && (
          <p className="note">
            ₹{preview.over_by} over your budget of ₹{preview.budget}.
          </p>
        )}
        {!second && preview.requires_second_confirmation && (
          <p className="note">Above ₹2,000, Genie asks you to confirm twice.</p>
        )}
        {canConfirm ? (
          <button className={`btn w ${second ? "stop" : "go"}`} onClick={() => onConfirm(preview.confirmation_id)}>
            {second ? "Confirm again and place" : "Confirm and place order"}
          </button>
        ) : (
          <p className="muted">This preview is closed.</p>
        )}
      </article>
    </div>
  );
}
