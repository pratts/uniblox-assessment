import { useCallback, useEffect, useState } from 'react'
import { money } from './api.js'
import { useSession } from './session.js'
import UserSelect from './UserSelect.jsx'

const shortId = (id) => (id ? id.slice(0, 8) : '—')

export default function Admin() {
  const { user, request, select } = useSession()
  const [report, setReport] = useState(null)
  const [orders, setOrders] = useState(null)
  const [denied, setDenied] = useState(false)
  const [message, setMessage] = useState('')

  // Access is whatever the API decides: the page never inspects the role itself.
  const refresh = useCallback(async () => {
    try {
      const [summary, orders] = await Promise.all([
        request('GET', '/admin/report'),
        request('GET', '/admin/orders?limit=100'),
      ])
      setReport(summary)
      setOrders(orders)
      setDenied(false)
    } catch (e) {
      if (e.status !== 403) throw e
      setReport(null)
      setOrders(null)
      setDenied(true)
    }
  }, [request])

  const run = useCallback(async (action) => {
    setMessage('')
    try {
      await action()
    } catch (e) {
      setMessage(e.message)
    }
  }, [])

  const generate = async () => {
    const coupon = await request('POST', '/admin/coupons')
    await refresh()
    setMessage(`${coupon.message} ${coupon.code} (${coupon.percent}% off)`)
  }

  useEffect(() => {
    setReport(null)
    setOrders(null)
    setDenied(false)
    run(refresh)
  }, [run, refresh])

  const sold = (productId) =>
    report.purchased_by_product.find((p) => p.product_id === productId)?.quantity ?? 0

  return (
    <main>
      <h1>Store admin</h1>
      <UserSelect user={user} onSelect={select} />
      {report && <p className="notice" role="status">Access granted: administrator</p>}
      {denied && (
        <p className="error" role="alert">
          No access: {user.name} is not an administrator. Choose another user.
        </p>
      )}
      {report && orders && (
        <>
          <p>
            <button onClick={() => run(refresh)}>Refresh</button>{' '}
            <button onClick={() => run(generate)}>Generate coupon</button>
          </p>
          {message && <p role="status">{message}</p>}
          <section>
            <h2>Sales</h2>
            <p>
              Orders: {report.total_orders} · Gross {money(report.gross_revenue_cents)} ·
              Discounts {money(report.total_discount_cents)} ·
              Net {money(report.net_revenue_cents)}
            </p>
          </section>

          <section>
            <h2>Coupons</h2>
            <p>
              {report.coupons.generated} generated, {report.coupons.available} available,
              {' '}{report.coupons.redeemed} redeemed
            </p>
            <table>
              <thead>
                <tr>
                  <th>Code</th><th className="number">Discount</th><th>Source</th>
                  <th>Status</th><th>Used on order</th><th>Used by</th>
                </tr>
              </thead>
              <tbody>
                {report.coupons.items.map((c) => (
                  <tr key={c.code}>
                    <td>{c.code}</td>
                    <td className="number">{c.percent}%</td>
                    <td>{c.milestone ? `Order #${c.milestone} milestone` : '—'}</td>
                    <td>{c.redeemed_order_id ? 'Redeemed' : 'Available'}</td>
                    <td title={c.redeemed_order_id ?? ''}>{shortId(c.redeemed_order_id)}</td>
                    <td>
                      {c.redeemed_user_id
                        ? `${c.redeemed_user_name} (#${c.redeemed_user_id})`
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section>
            <h2>Orders</h2>
            <p>Showing {orders.orders.length} of {orders.total}</p>
            <table>
              <thead>
                <tr>
                  <th>Order</th><th>User</th><th>Items</th><th className="number">Subtotal</th>
                  <th className="number">Discount</th><th className="number">Total</th>
                  <th>Coupon</th>
                </tr>
              </thead>
              <tbody>
                {orders.orders.map((o) => (
                  <tr key={o.id}>
                    <td title={o.id}>{shortId(o.id)}</td>
                    <td>#{o.user_id}</td>
                    <td>{o.items.map((i) => `${i.quantity} × ${i.name}`).join(', ')}</td>
                    <td className="number">{money(o.subtotal_cents)}</td>
                    <td className="number">{money(o.discount_cents)}</td>
                    <td className="number">{money(o.total_cents)}</td>
                    <td>{o.coupon_code ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section>
            <h2>Inventory</h2>
            <table>
              <thead>
                <tr>
                  <th>Product</th><th className="number">Price</th>
                  <th className="number">In stock</th><th className="number">Sold</th>
                </tr>
              </thead>
              <tbody>
                {report.inventory.map((p) => (
                  <tr key={p.product_id}>
                    <td>{p.name}</td>
                    <td className="number">{money(p.unit_price_cents)}</td>
                    <td className="number">{p.available_quantity}</td>
                    <td className="number">{sold(p.product_id)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
      {!report && !denied && message && <p className="error" role="alert">{message}</p>}
    </main>
  )
}
