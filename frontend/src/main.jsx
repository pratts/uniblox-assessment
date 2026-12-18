import { createRoot } from 'react-dom/client'
import Admin from './Admin.jsx'
import App from './App.jsx'
import './styles.css'

// Two separate pages, so a router would be more than is needed.
const isAdmin = window.location.pathname.replace(/\/+$/, '') === '/admin'
document.title = isAdmin ? 'Store admin' : 'Store checkout demo'

createRoot(document.getElementById('root')).render(isAdmin ? <Admin /> : <App />)
