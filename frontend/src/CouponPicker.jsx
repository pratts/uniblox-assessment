import { useRef, useState } from 'react'

export default function CouponPicker({ request, disabled, onApply }) {
  const dialog = useRef(null)
  const [coupons, setCoupons] = useState(null)
  const [error, setError] = useState('')

  // Fetched on every open, so that new and used coupons are up to date.
  const open = async () => {
    setCoupons(null)
    setError('')
    dialog.current.showModal()
    try {
      setCoupons((await request('GET', '/coupons')).coupons)
    } catch (e) {
      setError(e.message)
    }
  }

  const apply = (code) => {
    onApply(code)
    dialog.current.close()
  }

  return (
    <>
      <button type="button" disabled={disabled} onClick={open}>View coupons</button>
      <dialog ref={dialog} aria-labelledby="coupons-title">
        <h3 id="coupons-title">Available coupons</h3>
        {error && <p className="error" role="alert">{error}</p>}
        {!coupons && !error && <p>Loading…</p>}
        {coupons?.length === 0 && <p>No coupons available.</p>}
        {coupons?.length > 0 && (
          <table>
            <tbody>
              {coupons.map((c) => (
                <tr key={c.code}>
                  <td>{c.code}</td>
                  <td>{c.percent}% off</td>
                  <td><button type="button" onClick={() => apply(c.code)}>Apply</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <form method="dialog"><button>Close</button></form>
      </dialog>
    </>
  )
}
