import { useState } from 'react'
import { AudioLines } from 'lucide-react'
import { api, messageFrom } from './api'
import { ErrorNote, Field } from './ui'

export function Login({ done }: { done: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <main className="slip-page"><form className="slip login" onSubmit={async event => {
    event.preventDefault(); setBusy(true); setError('')
    try { await api('/login', 'POST', { password: new FormData(event.currentTarget).get('password') }); done() }
    catch (cause) { setError(messageFrom(cause)); setBusy(false) }
  }}>
    <span className="brand"><span className="logo-mark"><AudioLines size={19} /></span>BizVoice</span>
    <h1>Sign in</h1>
    <Field label="Owner password"><input name="password" type="password" required autoFocus autoComplete="current-password" /></Field>
    <ErrorNote message={error} /><button className="btn primary" disabled={busy}>Sign in</button>
  </form></main>
}
