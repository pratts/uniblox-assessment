import { useMemo, useState } from 'react'
import { makeApi } from './api.js'
import { USERS } from './tokens.js'

const STORAGE_KEY = 'demo-user-id'

// The selected demo user is remembered, so the shop and /admin pages agree on who is acting.
export function useSession() {
  const [userId, setUserId] = useState(
    () => Number(localStorage.getItem(STORAGE_KEY)) || USERS[0].id)
  const user = USERS.find((u) => u.id === userId) ?? USERS[0]
  const request = useMemo(() => makeApi(user), [user])

  const select = (id) => {
    localStorage.setItem(STORAGE_KEY, id)
    setUserId(id)
  }
  return { user, request, select }
}
