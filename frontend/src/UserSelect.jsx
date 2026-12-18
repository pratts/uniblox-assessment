import { USERS } from './tokens.js'

export default function UserSelect({ user, onSelect, disabled }) {
  return (
    <label>
      Signed in as{' '}
      <select value={user.id} disabled={disabled}
        onChange={(e) => onSelect(Number(e.target.value))}>
        {USERS.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.role})</option>)}
      </select>
    </label>
  )
}
