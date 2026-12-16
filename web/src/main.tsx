import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'
import './roles.css'
import App from './App'
import Boundary from './Boundary'
import { registerPwa } from './PwaRegister'

// A browser's page translator (Chrome, Edge) swaps text nodes for its own <font> elements. React then asks the
// page to remove or move a node that is no longer where it left it, and the whole screen stops updating. With these
// two guards the stale node is skipped, so the app keeps working while the page is shown in another language.
if (typeof Node === 'function' && Node.prototype) {
  const remove = Node.prototype.removeChild
  Node.prototype.removeChild = function <T extends Node>(this: Node, child: T): T {
    if (child.parentNode !== this) { child.parentNode?.removeChild(child); return child }
    return remove.call(this, child) as T
  }
  const insert = Node.prototype.insertBefore
  Node.prototype.insertBefore = function <T extends Node>(this: Node, node: T, ref: Node | null): T {
    if (ref && ref.parentNode !== this) return insert.call(this, node, null) as T
    return insert.call(this, node, ref) as T
  }
}

createRoot(document.getElementById('root')!).render(<StrictMode><Boundary><App /></Boundary></StrictMode>)
registerPwa()
