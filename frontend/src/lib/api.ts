export const API = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'

export type Track = {
  id: string; title: string; artist: string; category: string; collection: string; source_id?: string | null
  source_url: string; source_page: string; license_name: string; license_url: string
  attribution: string; duration_seconds: number; fingerprint_count: number
}
export type Candidate = {
  track: Track; votes: number; coverage: number; offset_seconds: number
  offset_alternatives: {offset_seconds: number; votes: number}[]; timestamp_ambiguous: boolean
}
export type Recognition = {
  matched: boolean; reason?: string; match?: Candidate | null; candidates?: Candidate[]
  latency_ms: number; fingerprint_count: number; runner_up_votes?: number; margin?: number; query_fingerprints?: number
}

export async function getLibrary(search = '', collection?: string) {
  const query = new URLSearchParams({search})
  if (collection) query.set('collection', collection)
  const response = await fetch(`${API}/api/library?${query}`)
  if (!response.ok) throw new Error(await response.text())
  return response.json() as Promise<{tracks: Track[]; stats: {track_count: number; fingerprint_count: number; audio_bytes: number; index_bytes: number; collections: Record<string, {track_count: number; fingerprint_count: number}>}}>
}
export async function postFile(path: string, file: File) {
  const body = new FormData(); body.append('file', file)
  const response = await fetch(`${API}${path}`, {method: 'POST', body})
  const data = await response.json()
  if (!response.ok) throw new Error(data.detail ?? 'Request failed')
  return data as Recognition
}
export function audioUrl(trackId: string) { return `${API}/api/tracks/${encodeURIComponent(trackId)}/audio` }
export function timeLabel(seconds: number) {
  if (!Number.isFinite(seconds) || seconds < 0) return '—'
  const whole = Math.floor(seconds)
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
export function bytesLabel(bytes: number) {
  return bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(0)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
}
