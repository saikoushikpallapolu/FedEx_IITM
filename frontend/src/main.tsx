import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import ConnectDatabase from './ConnectDatabase'
import Workspace from './Workspace'
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {import.meta.env.VITE_RELAY_API &&
    !(
      (import.meta.env.VITE_RELAY_API === 'same-origin' || ['localhost', '127.0.0.1'].includes(location.hostname)) &&
      location.search === '?simulator'
    ) ? (
      <ConnectDatabase />
    ) : (
      <Workspace />
    )}
  </StrictMode>,
)
