import { useState } from 'react'
import { FileText, RefreshCw, Search, Trash2, Upload } from 'lucide-react'
import { api, dateTime, messageFrom, type Source } from './api'
import { Badge, Card, Confirm, Empty, ErrorNote, Field, Loading, Modal, PageTitle, useResource } from './ui'

type Document = { id: number; name: string; chunks: number; created_at: string }
type Retrieval = { query: string; chunks: Source[]; mode: string; threshold: number; latency_ms: number; context: string; provider_note?: string }

export function Knowledge({ notify }: { notify: (text: string) => void }) {
  const list = useResource<Document[]>('/documents')
  const [query, setQuery] = useState('')
  const [retrieved, setRetrieved] = useState<Retrieval>()
  const [upload, setUpload] = useState(false)
  const [remove, setRemove] = useState<Document>()
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [uploadError, setUploadError] = useState('')
  return <>
    <PageTitle title="Policy documents">
      <button className="btn" disabled={!!busy} onClick={async () => {
        setBusy('index'); setError('')
        try { const result = await api<{ chunks: number; mode: string }>('/knowledge/reindex', 'POST'); notify(`${result.chunks} chunks ready · ${result.mode} retrieval`) }
        catch (cause) { setError(messageFrom(cause)) } finally { setBusy('') }
      }}><RefreshCw size={16} className={busy === 'index' ? 'spin' : ''} /> Re-index</button>
      <button className="btn primary" onClick={() => { setUpload(true); setUploadError('') }}><Upload size={16} /> Upload document</button>
    </PageTitle>
    <ErrorNote message={error} />
    <div className="overview-grid even">
      <Card title="Documents" description={list.data ? `${list.data.length} ${list.data.length === 1 ? 'file' : 'files'}` : undefined}>
        <ErrorNote message={list.error} />
        {!list.data && !list.error && <Loading />}
        {list.data?.length ? list.data.map(doc => <div className="data-line doc-row" key={doc.id}>
          <span className="item-icon"><FileText size={17} /></span><span><strong>{doc.name}</strong><small>{doc.chunks} chunks · {dateTime(doc.created_at)}</small></span>
          <button className="icon-btn" aria-label={`Delete ${doc.name}`} onClick={() => setRemove(doc)}><Trash2 size={15} /></button>
        </div>) : list.data && <Empty title="No documents uploaded" detail="Upload a PDF, TXT, or Markdown policy." />}
      </Card>
      <Card title="Test document search">
        <form className="chat-entry no-border" onSubmit={async event => {
          event.preventDefault(); setBusy('search'); setError(''); setRetrieved(undefined)
          try { setRetrieved(await api<Retrieval>('/knowledge/search', 'POST', { query, top_k: 4 })) }
          catch (cause) { setError(messageFrom(cause)) } finally { setBusy('') }
        }}>
          <input aria-label="Search policy documents" value={query} onChange={event => setQuery(event.target.value)} placeholder="What is the warranty policy?" maxLength={4000} required />
          <button className="btn primary" disabled={!!busy}><Search size={16} /> {busy === 'search' ? 'Searching…' : 'Search'}</button>
        </form>
        {retrieved && <>
          <p className="muted">{retrieved.query}</p>
          <div className="actions"><Badge tone="accent">{retrieved.mode === 'semantic' ? 'FAISS semantic' : retrieved.mode === 'lexical' ? 'Local keyword' : 'Empty index'}</Badge>
            <Badge>{retrieved.latency_ms} ms</Badge><Badge>Threshold {retrieved.threshold}</Badge></div>
          {retrieved.provider_note && <p className="muted">{retrieved.provider_note}</p>}
          {retrieved.chunks.length ? retrieved.chunks.map(chunk => <details className="chunk" key={chunk.chunk_id} open>
            <summary><strong>{chunk.source}</strong><Badge>{chunk.score?.toFixed(3)}</Badge></summary>
            <small>Chunk #{chunk.chunk_id}{chunk.page ? ` · Page ${chunk.page}` : ''}</small><p>{chunk.text}</p>
          </details>) : <Empty title="No useful document retrieved" />}
          {retrieved.context && <details className="chunk"><summary>Context supplied to the model</summary><pre className="json">{retrieved.context}</pre></details>}
        </>}
      </Card>
    </div>
    {upload && <Modal title="Upload knowledge document" onClose={() => setUpload(false)}>
      <p className="muted">PDF, TXT or Markdown. Maximum 10 MB. Text-based PDFs can be indexed.</p>
      <form onSubmit={async event => {
        event.preventDefault(); const form = new FormData(event.currentTarget); setBusy('upload'); setUploadError('')
        try {
          const result = await api<{ chunks: number }>('/documents', 'POST', form)
          setUpload(false); list.refresh(); notify(`Document stored with ${result.chunks} chunks`)
        } catch (cause) { setUploadError(messageFrom(cause)) } finally { setBusy('') }
      }}><Field label="Document"><input name="file" type="file" accept=".pdf,.txt,.md" required /></Field><ErrorNote message={uploadError} />
        <div className="actions modal-actions"><button className="btn primary" disabled={!!busy}>Upload document</button></div></form>
    </Modal>}
    {remove && <Confirm title="Delete this document?" description={`${remove.name} will be removed from future retrieval results.`} button="Delete document" onClose={() => setRemove(undefined)}
      onConfirm={async () => { await api(`/documents/${remove.id}`, 'DELETE'); list.refresh(); setRetrieved(undefined); notify('Document deleted') }} />}
  </>
}
