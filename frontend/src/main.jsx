import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import './styles.css'

document.title = 'Store checkout demo'

createRoot(document.getElementById('root')).render(<App />)
