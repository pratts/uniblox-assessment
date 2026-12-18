// Five tests for the behaviour that matters in the UI: what a shopper can do with the cart and
// coupons, and that the admin page shows access only when the API grants it.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Admin from './Admin.jsx'
import Cart from './Cart.jsx'
import CouponPicker from './CouponPicker.jsx'

const noop = () => {}
const cart = {
  items: [{ product_id: 2, name: 'Wireless Mouse', unit_price_cents: 2499, quantity: 1,
            line_total_cents: 2499, available_quantity: 5, sufficient_stock: true }],
  subtotal_cents: 2499,
}

describe('cart', () => {
  it('cannot be checked out while empty, but still lets the shopper reach coupons', () => {
    render(<Cart cart={{ items: [], subtotal_cents: 0 }} request={noop} coupon=""
      onCoupon={noop} busy={false} onQuantity={noop} onCheckout={noop} />)

    expect(screen.getByText('Your cart is empty.')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Check out' }).disabled).toBe(true)
    expect(screen.getByPlaceholderText('Coupon code')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'View coupons' }).disabled).toBe(false)
  })

  it('shows the total in dollars and checks out with the trimmed coupon code', () => {
    const onCheckout = vi.fn()
    render(<Cart cart={cart} request={noop} coupon="  SAVE-1  " onCoupon={noop} busy={false}
      onQuantity={noop} onCheckout={onCheckout} />)

    expect(screen.getByText('$24.99', { selector: 'strong' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Check out' }))
    expect(onCheckout).toHaveBeenCalledWith('SAVE-1')
  })
})

describe('coupon picker', () => {
  it('lists the available coupons and pastes the chosen code into the form', async () => {
    const request = vi.fn().mockResolvedValue({ coupons: [{ code: 'SAVE-AAA', percent: 10 }] })
    const onApply = vi.fn()
    render(<CouponPicker request={request} disabled={false} onApply={onApply} />)

    fireEvent.click(screen.getByRole('button', { name: 'View coupons' }))
    const dialog = await screen.findByRole('dialog', { hidden: true })
    await within(dialog).findByText('SAVE-AAA', {}, { timeout: 2000 })
    expect(request).toHaveBeenCalledWith('GET', '/coupons')
    expect(within(dialog).getByText('10% off')).toBeTruthy()

    fireEvent.click(within(dialog).getByRole('button', { name: 'Apply', hidden: true }))
    expect(onApply).toHaveBeenCalledWith('SAVE-AAA')
    expect(dialog.open).toBe(false)
  })
})

describe('admin page', () => {
  afterEach(() => vi.unstubAllGlobals())

  const answer = (routes) => vi.stubGlobal('fetch', vi.fn(async (url) => {
    const reply = routes[url.replace('/api/v1', '').split('?')[0]]
    return { ok: reply.status === 200, status: reply.status, json: async () => reply.body }
  }))

  it('says "No access" and shows no data when the API answers 403', async () => {
    localStorage.setItem('demo-user-id', '1')  // Asha Rao, a customer
    const forbidden = { status: 403, body: { error: { code: 'forbidden', message: 'no' } } }
    answer({ '/admin/report': forbidden, '/admin/orders': forbidden })
    render(<Admin />)

    expect((await screen.findByRole('alert')).textContent).toContain('No access: Asha Rao')
    expect(screen.queryByText('Access granted: administrator')).toBeNull()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('shows access and the order, coupon and inventory tables for an administrator', async () => {
    localStorage.setItem('demo-user-id', '5')  // Elif Kaya, the administrator
    answer({
      '/admin/report': { status: 200, body: {
        total_orders: 1, gross_revenue_cents: 2499, total_discount_cents: 250,
        net_revenue_cents: 2249,
        purchased_by_product: [{ product_id: 2, name: 'Wireless Mouse', quantity: 1 }],
        inventory: [{ product_id: 2, name: 'Wireless Mouse', unit_price_cents: 2499,
                      available_quantity: 99 }],
        coupons: { generated: 1, available: 0, redeemed: 1, items: [{
          code: 'SAVE-AAA', percent: 10, milestone: 5, redeemed_order_id: 'abcdef12-0000',
          redeemed_user_id: 1, redeemed_user_name: 'Asha Rao' }] } } },
      '/admin/orders': { status: 200, body: { total: 1, limit: 100, offset: 0, orders: [{
        id: 'abcdef12-0000', user_id: 1, subtotal_cents: 2499, discount_cents: 250,
        total_cents: 2249, coupon_code: 'SAVE-AAA',
        items: [{ quantity: 1, name: 'Wireless Mouse' }] }] } },
    })
    render(<Admin />)

    expect((await screen.findByRole('status')).textContent).toBe('Access granted: administrator')
    await waitFor(() => expect(screen.getAllByRole('table')).toHaveLength(3))
    expect(screen.getByText('Showing 1 of 1')).toBeTruthy()
    expect(screen.getByText('Asha Rao (#1)')).toBeTruthy()
    expect(screen.getByText('Order #5 milestone')).toBeTruthy()
    expect(screen.getByText('1 × Wireless Mouse')).toBeTruthy()
  })
})
