import { money } from './api.js'
import CouponPicker from './CouponPicker.jsx'

export default function Cart({ cart, request, coupon, onCoupon, busy, onQuantity, onCheckout }) {
  const hasItems = Boolean(cart?.items.length)

  return (
    <section>
      <h2>Cart</h2>
      {!hasItems && <p>Your cart is empty.</p>}
      {hasItems && (
        <>
          <table>
            <tbody>
              {cart.items.map((item) => (
                <tr key={item.product_id}>
                  <td>
                    {item.name}
                    {!item.sufficient_stock && (
                      <span className="error"> only {item.available_quantity} left</span>
                    )}
                  </td>
                  <td>{money(item.unit_price_cents)}</td>
                  <td>
                    <button disabled={busy}
                      onClick={() => onQuantity(item.product_id, item.quantity - 1)}>−</button>
                    {' '}{item.quantity}{' '}
                    <button disabled={busy}
                      onClick={() => onQuantity(item.product_id, item.quantity + 1)}>+</button>
                  </td>
                  <td>{money(item.line_total_cents)}</td>
                  <td>
                    <button disabled={busy} onClick={() => onQuantity(item.product_id, 0)}>
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>Subtotal: <strong>{money(cart.subtotal_cents)}</strong></p>
        </>
      )}
      <input placeholder="Coupon code" value={coupon}
        onChange={(e) => onCoupon(e.target.value)} />{' '}
      <button disabled={busy || !hasItems} onClick={() => onCheckout(coupon.trim())}>
        Check out
      </button>{' '}
      <CouponPicker request={request} disabled={busy} onApply={onCoupon} />
    </section>
  )
}
