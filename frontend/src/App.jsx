import { useCallback, useEffect, useState } from 'react'
import { money } from './api.js'
import Cart from './Cart.jsx'
import { useSession } from './session.js'
import UserSelect from './UserSelect.jsx'

export default function App() {
  const { user, request, select } = useSession()
  const [products, setProducts] = useState([])
  const [cart, setCart] = useState(null)
  const [order, setOrder] = useState(null)
  const [coupon, setCoupon] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const loadProducts = useCallback(
    async () => setProducts((await request('GET', '/products')).products), [request])

  // Every action goes through here: one at a time, with errors shown in one place.
  const run = useCallback(async (action) => {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }, [])

  // A different user means a fresh shopping session.
  useEffect(() => {
    setCart(null)
    setOrder(null)
    setCoupon('')
    run(loadProducts)
  }, [run, loadProducts])

  const setQuantity = (productId, quantity) => run(async () => {
    const current = cart ?? await request('POST', '/carts')
    setCart(current)
    const path = `/carts/${current.id}/items/${productId}`
    setCart(quantity > 0
      ? await request('PUT', path, { quantity })
      : await request('DELETE', path))
  })

  const checkout = (couponCode) => run(async () => {
    try {
      setOrder(await request('POST', `/carts/${cart.id}/checkout`, {
        expected_subtotal_cents: cart.subtotal_cents,
        coupon_code: couponCode || null,
      }))
      setCart(null)
      setCoupon('')
      await loadProducts()
    } catch (e) {
      // Show current prices and stock so the shopper can decide what to do.
      setCart(await request('GET', `/carts/${cart.id}`))
      await loadProducts()
      throw e
    }
  })

  const quantityInCart = (productId) =>
    cart?.items.find((item) => item.product_id === productId)?.quantity ?? 0

  return (
    <main>
      <h1>Store checkout demo</h1>
      <UserSelect user={user} onSelect={select} disabled={busy} />
      {error && <p className="error" role="alert">{error}</p>}

      <section>
        <h2>Products</h2>
        <table>
          <thead><tr><th>Name</th><th>Price</th><th>In stock</th><th></th></tr></thead>
          <tbody>
            {products.map((p) => (
              <tr key={p.product_id}>
                <td>{p.name}</td>
                <td>{money(p.unit_price_cents)}</td>
                <td>{p.available_quantity}</td>
                <td>
                  <button disabled={busy || p.available_quantity === 0}
                    onClick={() => setQuantity(p.product_id, quantityInCart(p.product_id) + 1)}>
                    Add
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <Cart cart={cart} request={request} coupon={coupon} onCoupon={setCoupon}
        busy={busy} onQuantity={setQuantity} onCheckout={checkout} />

      {order && (
        <p className="notice">
          Order {order.id} placed: {money(order.subtotal_cents)}
          {order.coupon_code && ` − ${money(order.discount_cents)} (${order.coupon_code})`}
          {' '}= <strong>{money(order.total_cents)}</strong>
        </p>
      )}
    </main>
  )
}
