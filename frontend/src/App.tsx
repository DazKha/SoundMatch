import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, AudioLines, Check, ChevronDown, CircleHelp, Disc3, Download,
  FileAudio, FlaskConical, Headphones, Library, LoaderCircle, Mic, Music2, Pause,
  Play, Search, Signal, Sparkles, Square, Trash2, Upload, Waves, X,
} from 'lucide-react'
import { API, audioUrl, bytesLabel, getLibrary, postFile, timeLabel } from './lib/api'
import type { Recognition, Track } from './lib/api'

type Page = 'recognize' | 'library' | 'inspector' | 'evaluation'
type Inspection = {
  duration_seconds: number; waveform: number[]; spectrogram: number[][]; spectrogram_times: number[]
  spectrogram_min_hz: number; spectrogram_max_hz: number
  peaks: {time: number; frequency: number}[]
  fingerprints: {time: number; delta_seconds: number; low_frequency_bin: number; high_frequency_bin: number}[]
  fingerprint_count: number; votes: OffsetCluster[]; match: Recognition
}
type Summary = Record<string, any>
type LibraryStats = {
  track_count: number; fingerprint_count: number; audio_bytes: number; index_bytes: number
  collections: Record<string, {track_count: number; fingerprint_count: number}>
}

const navItems: {id: Page; label: string; icon: typeof AudioLines}[] = [
  {id: 'recognize', label: 'Recognize', icon: AudioLines},
  {id: 'library', label: 'Music library', icon: Library},
  {id: 'inspector', label: 'Signal inspector', icon: Signal},
  {id: 'evaluation', label: 'Evaluation lab', icon: FlaskConical},
]

export default function App() {
  const [page, setPage] = useState<Page>('recognize')
  const [tracks, setTracks] = useState<Track[]>([])
  const [stats, setStats] = useState<LibraryStats>({track_count: 0, fingerprint_count: 0, audio_bytes: 0, index_bytes: 0, collections: {}})
  const [notice, setNotice] = useState('')
  const [engineReady, setEngineReady] = useState(false)
  const refresh = async (search = '') => {
    try { const data = await getLibrary(search); setTracks(data.tracks); setStats(data.stats) }
    catch (error) { setNotice(error instanceof Error ? error.message : 'The API did not respond') }
  }
  useEffect(() => {
    void refresh()
    let live = true
    const ping = async () => {
      try { const response = await fetch(`${API}/api/health`); if (live) setEngineReady(response.ok) }
      catch { if (live) setEngineReady(false) }
    }
    void ping()
    const interval = window.setInterval(() => void ping(), 5000)
    return () => { live = false; window.clearInterval(interval) }
  }, [])
  const current = navItems.find((item) => item.id === page)!
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => {event.preventDefault(); setPage('recognize')}}>
          <span className="brand-mark"><AudioLines size={21} strokeWidth={2.2}/></span>
          <span><strong>soundmatch</strong><small>CS232 · MULTIMEDIA LAB</small></span>
        </a>
        <div className="nav-heading">WORKSPACE</div>
        <nav className="nav-list">
          {navItems.map(({id, label, icon: NavIcon}) => <button key={id} className={`nav-item ${page === id ? 'active' : ''}`} onClick={() => setPage(id)}>
            <NavIcon size={18}/><span>{label}</span>{id === 'recognize' && <span className="nav-dot"/>}
          </button>)}
        </nav>
        <div className="sidebar-spacer"/>
        <div className="side-library-card">
          <span className="side-card-icon"><Disc3 size={17}/></span>
          <div><b>{stats.track_count} tracks indexed</b><small>{stats.fingerprint_count.toLocaleString()} fingerprints</small></div>
          <span className="status-pip"/>
        </div>
        <div className="sidebar-footer"><span className="uit-mark">UIT</span><span>Multimedia Computing<br/><b>Course project · 2026</b></span></div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><span className="slash">/</span><b>{current.label}</b></div>
          <div className="topbar-right"><span className={`local-badge ${engineReady ? '' : 'offline'}`}><span className="status-pip"/> {engineReady ? 'LOCAL ENGINE' : 'API OFFLINE'}</span><span className="avatar">SM</span></div>
        </header>
        <div className="content-wrap">
          {page === 'recognize' && <Recognize tracks={tracks} engineReady={engineReady} refresh={() => refresh()}/>}
          {page === 'library' && <MusicLibrary tracks={tracks} stats={stats} refresh={refresh}/>}
          {page === 'inspector' && <SignalInspector tracks={tracks}/>}
          {page === 'evaluation' && <EvaluationLab trackCount={stats.track_count}/>}
          {notice && <div className="notice error-notice"><CircleHelp size={16}/>{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={16}/></button></div>}
        </div>
      </main>
    </div>
  )
}

function SectionTitle({eyebrow, title, description, right}: {eyebrow: string; title: string; description: string; right?: React.ReactNode}) {
  return <div className="section-title"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{right}</div>
}

function Recognize({tracks, engineReady}: {tracks: Track[]; engineReady: boolean; refresh: () => void}) {
  const [result, setResult] = useState<Recognition | null>(null)
  const [loading, setLoading] = useState(false)
  const [recording, setRecording] = useState(false)
  const [error, setError] = useState('')
  const [review, setReview] = useState('')
  const [captureDownload, setCaptureDownload] = useState<{url: string; filename: string} | null>(null)
  const [sourceLabel, setSourceLabel] = useState('')
  const [sampleTrack, setSampleTrack] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const analyserRef = useRef<AnalyserNode | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const frameRef = useRef<number>(0)
  const timerRef = useRef<number>(0)
  const chunksRef = useRef<Blob[]>([])

  const drawLive = () => {
    const canvas = canvasRef.current; const analyser = analyserRef.current
    if (!canvas || !analyser) return
    const ctx = canvas.getContext('2d'); if (!ctx) return
    const data = new Uint8Array(analyser.fftSize); analyser.getByteTimeDomainData(data)
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    ctx.beginPath(); ctx.strokeStyle = '#43d4db'; ctx.lineWidth = 2
    data.forEach((value, index) => { const x = index / data.length * canvas.width; const y = value / 255 * canvas.height; index ? ctx.lineTo(x, y) : ctx.moveTo(x, y) })
    ctx.stroke(); frameRef.current = requestAnimationFrame(drawLive)
  }
  const stopRecording = () => {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
    window.clearInterval(timerRef.current)
    setRecording(false)
  }
  const startRecording = async () => {
    setError(''); setResult(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({audio: {
        echoCancellation: false, noiseSuppression: false, autoGainControl: false,
      }})
      streamRef.current = stream
      const context = new AudioContext(); audioContextRef.current = context
      const analyser = context.createAnalyser(); analyser.fftSize = 1024; analyserRef.current = analyser
      context.createMediaStreamSource(stream).connect(analyser)
      const mime = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm'].find((type) => MediaRecorder.isTypeSupported(type))
      const recorder = new MediaRecorder(stream, mime ? {mimeType: mime} : undefined)
      recorderRef.current = recorder; chunksRef.current = []
      recorder.ondataavailable = (event) => { if (event.data.size) chunksRef.current.push(event.data) }
      recorder.onstop = async () => {
        cancelAnimationFrame(frameRef.current); stream.getTracks().forEach((track) => track.stop())
        await context.close(); streamRef.current = null; audioContextRef.current = null
        const blob = new Blob(chunksRef.current, {type: recorder.mimeType || 'audio/webm'})
        const extension = blob.type.includes('webm') ? 'webm' : blob.type.includes('mp4') ? 'm4a'
          : blob.type.includes('ogg') ? 'ogg' : blob.type.includes('wav') ? 'wav' : 'audio'
        const filename = `microphone-capture.${extension}`
        const file = new File([blob], filename, {type: blob.type})
        const url = URL.createObjectURL(blob)
        setReview(url); setCaptureDownload({url, filename}); setSourceLabel('Microphone recording')
        await identifyFile(file)
      }
      recorder.start(); setRecording(true); setElapsed(0); frameRef.current = requestAnimationFrame(drawLive)
      timerRef.current = window.setInterval(() => setElapsed((value) => value + 1), 1000)
      window.setTimeout(() => {if (recorder.state === 'recording') stopRecording()}, 12_000)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Microphone access was unavailable') }
  }
  const identifyFile = async (file: File) => {
    setLoading(true); setError('')
    try { setResult(await postFile('/api/recognize', file)) }
    catch (caught) { setError(caught instanceof Error ? caught.message : 'Recognition failed') }
    finally { setLoading(false) }
  }
  const upload = async (file?: File) => {
    if (!file) return
    if (review) URL.revokeObjectURL(review)
    setCaptureDownload(null)
    setReview(URL.createObjectURL(file)); setSourceLabel(file.name)
    await identifyFile(file)
  }
  const trySample = async () => {
    setLoading(true); setError(''); setResult(null); setSourceLabel('Library demonstration excerpt')
    try {
      const response = await fetch(`${API}/api/sample${sampleTrack ? `?track_id=${encodeURIComponent(sampleTrack)}` : ''}`, {method: 'POST'})
      const data = await response.json(); if (!response.ok) throw new Error(data.detail ?? 'Sample recognition failed')
      setResult(data)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Sample recognition failed') }
    finally { setLoading(false) }
  }
  useEffect(() => () => {
    cancelAnimationFrame(frameRef.current); window.clearInterval(timerRef.current)
    streamRef.current?.getTracks().forEach((track) => track.stop())
    void audioContextRef.current?.close()
    if (review) URL.revokeObjectURL(review)
  }, [review])

  return <>
    <SectionTitle eyebrow="MUSIC RECOGNITION" title="What’s that sound?" description="Let the fingerprint engine listen. It finds a match from a short clip." right={<span className={`engine-chip ${engineReady ? '' : 'offline'}`}><span/> {engineReady ? 'Fingerprint engine ready' : 'API connection unavailable'}</span>}/>
    <div className="recognize-grid">
      <section className="panel listen-panel">
        <div className="panel-top"><div><span className="panel-label">LISTENING ROOM</span><h2>Find your track</h2></div><span className="small-tag"><Waves size={14}/> 5–12 SEC CLIP</span></div>
        <div className={`record-stage ${recording ? 'is-recording' : ''}`}>
          <canvas ref={canvasRef} width="720" height="126" className={`live-wave ${recording ? 'visible' : ''}`}/>
          {!recording && <div className="stage-wave"><WaveDecoration/></div>}
          <div className="record-orbit"><div className="orbit-ring ring-one"/><div className="orbit-ring ring-two"/><button className={`record-button ${recording ? 'recording' : ''}`} onClick={recording ? stopRecording : startRecording} disabled={loading} aria-label={recording ? 'Stop recording' : 'Start microphone recording'}>
            {recording ? <Square size={21} fill="currentColor"/> : <Mic size={27}/>}</button></div>
          <div className="record-copy"><b>{recording ? 'Listening to the room…' : loading ? 'Matching fingerprints…' : 'Tap to identify a song'}</b><span>{recording ? `Recording · ${elapsed}s / 12s · tap to stop` : 'Use your microphone for a live recording'}</span></div>
        </div>
        <div className="capture-actions">
          <button className="button button-primary" onClick={recording ? stopRecording : startRecording} disabled={loading}>{recording ? <><Square size={16}/> Stop recording</> : <><Mic size={17}/> Start listening</>}</button>
          <label className="button button-secondary"><Upload size={16}/> Upload audio<input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac" hidden onChange={(event) => void upload(event.target.files?.[0])}/></label>
        </div>
        <div className="sample-divider"><span/> OR TRY THE ENGINE <span/></div>
        <div className="try-sample-row"><div className="sample-icon"><Sparkles size={17}/></div><div className="sample-description"><b>Try a sample</b><span>Defaults to a song from this playlist</span></div>
          <div className="sample-select-wrap"><select aria-label="Choose a sample track" value={sampleTrack} onChange={(e) => setSampleTrack(e.target.value)}><option value="">Automatic playlist sample</option>{tracks.map((track) => <option key={track.id} value={track.id}>{track.title} · {collectionLabel(track.collection)}</option>)}</select><ChevronDown size={15}/></div>
          <button className="button button-quiet" disabled={loading || !tracks.length} onClick={() => void trySample()}><Play size={15} fill="currentColor"/> Try sample</button>
        </div>
        {error && <div className="notice error-notice"><CircleHelp size={16}/>{error}</div>}
        {review && <div className="audio-review"><div><span className="review-label"><FileAudio size={16}/><span>REVIEW · {sourceLabel}</span></span>{captureDownload && <a className="button button-quiet" href={captureDownload.url} download={captureDownload.filename}><Download size={14}/> Download recording</a>}</div><audio src={review} controls/></div>}
      </section>
      <aside className="panel listen-notes">
        <div className="panel-label">HOW TO GET A GOOD MATCH</div>
        <div className="tip-list"><Tip icon={<Headphones size={17}/>} title="Play a clear section" text="A few seconds of melody or instrumentation gives the matcher more fingerprints."/><Tip icon={<Signal size={17}/>} title="Keep the phone nearby" text="For microphone matching, reduce other music and room noise where possible."/><Tip icon={<Activity size={17}/>} title="Try another clip" text="Repeated sections can have more than one plausible timestamp; SoundMatch shows those alternatives."/></div>
        <div className="mini-rule"/><div className="recognizer-fact"><span className="fact-icon"><Music2 size={17}/></span><div><b>Local fingerprint matching</b><span>Your clip is processed on this computer’s FastAPI engine.</span></div></div>
      </aside>
    </div>
    {result && <RecognitionResult result={result} sourceLabel={sourceLabel}/>}
    <div className="page-footnote"><span className="status-pip"/> Local library · {statsSummary(tracks.length)} indexed &nbsp;·&nbsp; YouTube links open a title and artist search</div>
  </>
}

function WaveDecoration() {
  const heights = [18, 34, 24, 48, 30, 61, 28, 72, 40, 87, 54, 98, 38, 70, 43, 84, 30, 66, 42, 90, 35, 74, 50, 60, 33, 82, 48, 70, 36, 56, 27, 42, 19]
  return <div className="wave-decoration">{heights.map((height, i) => <i key={i} style={{height: `${height}%`}}/>)}</div>
}
function Tip({icon, title, text}: {icon: React.ReactNode; title: string; text: string}) { return <div className="tip"><span className="tip-icon">{icon}</span><div><b>{title}</b><p>{text}</p></div></div> }
function statsSummary(count: number) { return `${count} track${count === 1 ? '' : 's'}` }

function RecognitionResult({result, sourceLabel}: {result: Recognition; sourceLabel: string}) {
  const match = result.match
  if (!result.matched || !match) return <section className="panel result-panel unknown-result"><div className="result-symbol"><Search size={22}/></div><div className="result-main"><span className="panel-label">NO MATCH FOUND</span><h2>We couldn’t identify this clip</h2><p>{result.reason || 'This audio did not produce a confident fingerprint match.'} Try a longer or clearer clip, or use the sample picker to hear how matching works.</p><div className="result-stats"><Metric label="Fingerprint pairs" value={result.fingerprint_count.toLocaleString()}/><Metric label="Recognition time" value={`${result.latency_ms} ms`}/><Metric label="Audio source" value={sourceLabel}/></div></div></section>
  return <section className="panel result-panel"><div className="result-cover"><Music2 size={29}/><span>SM</span></div><div className="result-main"><div className="match-eyebrow"><span className="match-check"><Check size={13}/></span> MATCH FOUND <span className="match-source">· {sourceLabel}</span></div><h2>{match.track.title}</h2><p className="artist-line">{match.track.artist} <span className="category-pill">{collectionLabel(match.track.collection)}</span></p>
      <div className="result-stats"><Metric label="Estimated track position" value={timeLabel(match.offset_seconds)}/><Metric label="Recognition time" value={`${result.latency_ms} ms`}/><Metric label="Offset votes" value={match.votes.toLocaleString()}/><Metric label="Clip coverage" value={`${(match.coverage * 100).toFixed(1)}%`}/></div>
      {match.timestamp_ambiguous && <div className="timestamp-note"><Signal size={15}/><span>This excerpt also appears at {match.offset_alternatives.slice(1, 4).map((item) => timeLabel(item.offset_seconds)).join(', ')}. Repeated sections can create several plausible positions.</span></div>}
      {match.track.attribution && <div className="attribution-line">{match.track.attribution} {match.track.source_page && <a href={match.track.source_page} target="_blank" rel="noreferrer">Source ↗</a>}</div>}
    </div><a className="youtube-button" href={`https://www.youtube.com/results?search_query=${encodeURIComponent(`${match.track.title} ${match.track.artist}`)}`} target="_blank" rel="noreferrer"><Play size={15} fill="currentColor"/> Find on YouTube</a></section>
}
function Metric({label, value}: {label: string; value: string}) { return <div className="metric"><span>{label}</span><b>{value}</b></div> }

function MusicLibrary({tracks, stats, refresh}: {tracks: Track[]; stats: LibraryStats; refresh: (search?: string) => void}) {
  const [search, setSearch] = useState('')
  const [collectionFilter, setCollectionFilter] = useState('all')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [artist, setArtist] = useState('')
  const [licenseName, setLicenseName] = useState('')
  const [licenseUrl, setLicenseUrl] = useState('')
  const [sourcePage, setSourcePage] = useState('')
  const [attribution, setAttribution] = useState('')
  const [showImport, setShowImport] = useState(false)
  const visibleTracks = collectionFilter === 'all' ? tracks : tracks.filter((track) => track.collection === collectionFilter)
  useEffect(() => { const id = window.setTimeout(() => refresh(search), 180); return () => window.clearTimeout(id) }, [search])
  const importTrack = async (event: React.FormEvent) => {
    event.preventDefault(); if (!file) return
    setBusy(true); setMessage('Indexing audio…')
    const body = new FormData(); body.append('file', file); body.append('title', title); body.append('artist', artist)
    body.append('license_name', licenseName || 'User supplied'); body.append('license_url', licenseUrl)
    body.append('source_page', sourcePage); body.append('attribution', attribution); body.append('collection', 'local')
    try { const response = await fetch(`${API}/api/import`, {method: 'POST', body}); const data = await response.json(); if (!response.ok) throw new Error(data.detail)
      setMessage(data.track.duplicate ? 'This audio is already indexed.' : `Indexed ${data.track.fingerprint_count.toLocaleString()} fingerprints.`)
      setShowImport(false); setFile(null); setTitle(''); setArtist(''); refresh(search)
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Import failed') }
    finally { setBusy(false) }
  }
  const remove = async (track: Track) => {
    if (!window.confirm(`Delete “${track.title}” from the local library?`)) return
    try { const response = await fetch(`${API}/api/tracks/${encodeURIComponent(track.id)}`, {method: 'DELETE'}); if (!response.ok) throw new Error('Delete failed'); refresh(search); setMessage('Track deleted from the library.') }
    catch (error) { setMessage(error instanceof Error ? error.message : 'Delete failed') }
  }
  return <>
    <SectionTitle eyebrow="YOUR COLLECTION" title="Music library" description="Browse indexed audio, check its license, and manage fingerprint records." right={<button className="button button-primary" onClick={() => setShowImport((value) => !value)}><Upload size={16}/> Import a track</button>}/>
    <div className="stats-grid"><StatCard icon={<Disc3 size={17}/>} label="INDEXED TRACKS" value={stats.track_count}/><StatCard icon={<AudioLines size={17}/>} label="FINGERPRINTS" value={stats.fingerprint_count.toLocaleString()}/><StatCard icon={<FileAudio size={17}/>} label="AUDIO ON DISK" value={bytesLabel(stats.audio_bytes)}/><StatCard icon={<Library size={17}/>} label="SQLITE INDEX" value={bytesLabel(stats.index_bytes)}/></div>
    {showImport && <form className="panel import-form" onSubmit={(e) => void importTrack(e)}><div className="import-head"><div><span className="panel-label">ADD AUDIO</span><h2>Import a local track</h2></div><button type="button" className="icon-button" onClick={() => setShowImport(false)} aria-label="Close"><X size={17}/></button></div>
      <div className="form-grid"><label>Track title<input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Track name"/></label><label>Artist<input required value={artist} onChange={(e) => setArtist(e.target.value)} placeholder="Artist name"/></label><label>License (optional)<input value={licenseName} onChange={(e) => setLicenseName(e.target.value)} placeholder="e.g. CC BY 4.0"/></label><label>License URL (optional)<input value={licenseUrl} onChange={(e) => setLicenseUrl(e.target.value)} placeholder="https://creativecommons.org/..."/></label><label>Source page (optional)<input value={sourcePage} onChange={(e) => setSourcePage(e.target.value)} placeholder="Where this file came from"/></label><label>Attribution (optional)<input value={attribution} onChange={(e) => setAttribution(e.target.value)} placeholder="Creator credit required by the license"/></label></div>
      <label className="file-drop"><FileAudio size={18}/><span>{file ? file.name : 'Choose an audio file · MP3, WAV, M4A, OGG or FLAC'}</span><input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac" required onChange={(e) => setFile(e.target.files?.[0] || null)}/></label>
      <div className="form-actions"><span>Audio is decoded and fingerprinted locally. Only import audio you have permission to use.</span><button className="button button-primary" disabled={busy || !file}>{busy ? <><LoaderCircle className="spin" size={16}/> Indexing</> : 'Index track'}</button></div>
    </form>}
    {message && <div className="notice info-notice"><Check size={15}/>{message}<button onClick={() => setMessage('')} aria-label="Dismiss"><X size={15}/></button></div>}
    <section className="panel library-panel"><div className="library-toolbar"><div><span className="panel-label">LIBRARY CONTENTS</span><h2>{visibleTracks.length} {visibleTracks.length === 1 ? 'track' : 'tracks'}</h2></div><div className="library-filters"><label className="collection-filter">Collection<select value={collectionFilter} onChange={(e) => setCollectionFilter(e.target.value)}><option value="all">All collections</option>{Object.keys(stats.collections).map((key) => <option key={key} value={key}>{collectionLabel(key)} · {stats.collections[key].track_count}</option>)}</select></label><label className="search-field"><Search size={16}/><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search title or artist"/><kbd>⌘ K</kbd></label></div></div>
      {visibleTracks.length ? <div className="track-list">{visibleTracks.map((track, index) => <TrackRow key={track.id} track={track} index={index} onDelete={() => void remove(track)}/>)}</div> : <div className="empty-state"><Disc3 size={24}/><b>No tracks found</b><span>Import a file or clear the search.</span></div>}
    </section>
  </>
}
function StatCard({icon, label, value}: {icon: React.ReactNode; label: string; value: string | number}) { return <div className="panel stat-card"><span className="stat-icon">{icon}</span><span className="panel-label">{label}</span><b>{value}</b></div> }
function TrackRow({track, index, onDelete}: {track: Track; index: number; onDelete: () => void}) {
  const [playing, setPlaying] = useState(false); const audioRef = useRef<HTMLAudioElement>(null)
  const colors = ['art-cyan', 'art-violet', 'art-amber', 'art-slate']
  return <div className="track-row"><span className="track-index">{String(index + 1).padStart(2, '0')}</span><div className={`track-art ${colors[index % colors.length]}`}><Music2 size={17}/></div>
    <div className="track-info"><b>{track.title}</b><span>{track.artist} <i>·</i> {track.category || 'Music track'} <i>·</i> <em className="collection-pill">{collectionLabel(track.collection)}</em></span></div>
    <div className="track-license"><span className="license-dot"/>{track.license_name || 'User supplied'}{track.license_url && <a href={track.license_url} target="_blank" rel="noreferrer" aria-label="Open license">↗</a>}</div>
    <span className="track-fps">{track.fingerprint_count.toLocaleString()} pairs</span><span className="track-duration">{timeLabel(track.duration_seconds)}</span>
    <button className="icon-button play-track" aria-label={playing ? 'Pause preview' : 'Play preview'} onClick={() => {const audio = audioRef.current;if (!audio) return;if (playing) {audio.pause(); setPlaying(false)} else {void audio.play();setPlaying(true)}}}>{playing ? <Pause size={16}/> : <Play size={16}/>}</button>
    <audio ref={audioRef} src={audioUrl(track.id)} preload="none" onEnded={() => setPlaying(false)} hidden/>
    <button className="icon-button delete-track" aria-label={`Delete ${track.title}`} onClick={onDelete}><Trash2 size={16}/></button>
  </div>
}
function collectionLabel(collection: string) {
  return collection === 'local' ? 'User playlist' : collection
}

function SignalInspector({tracks}: {tracks: Track[]}) {
  const [trackId, setTrackId] = useState('')
  const [start, setStart] = useState(0)
  const [inspection, setInspection] = useState<Inspection | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { if (tracks.length && !trackId) setTrackId(tracks[0].id) }, [tracks, trackId])
  const track = tracks.find((item) => item.id === trackId)
  const analyze = async () => {
    if (!track) return
    setBusy(true); setError('')
    try { const response = await fetch(`${API}/api/inspect/${encodeURIComponent(track.id)}?start_seconds=${start}&duration_seconds=8`)
      const data = await response.json(); if (!response.ok) throw new Error(data.detail ?? 'Inspection failed'); setInspection(data)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Inspection failed') }
    finally { setBusy(false) }
  }
  const maxStart = Math.max(0, Math.floor((track?.duration_seconds ?? 8) - 8))
  return <>
    <SectionTitle eyebrow="SIGNAL PROCESSING" title="Signal inspector" description="Explore the actual audio features produced by the fingerprint pipeline." right={<span className="small-tag"><Activity size={14}/> REAL SIGNAL DATA</span>}/>
    <section className="panel inspector-control"><div className="control-copy"><span className="panel-label">CHOOSE AN EXCERPT</span><h2>Inspect the signal path</h2><p>Plots below come from this track after FFmpeg decoding and mono resampling.</p></div>
      <div className="inspector-form"><label>Indexed track<select value={trackId} onChange={(e) => {setTrackId(e.target.value);setInspection(null)}}>{tracks.map((item) => <option key={item.id} value={item.id}>{item.title} · {item.artist}</option>)}</select></label>
        <label>Excerpt start <div className="range-line"><input type="range" min="0" max={maxStart} value={Math.min(start,maxStart)} onChange={(e) => setStart(Number(e.target.value))}/><span>{timeLabel(start)}</span></div></label>
        <button className="button button-primary" onClick={() => void analyze()} disabled={!track || busy}>{busy ? <><LoaderCircle size={16} className="spin"/> Processing</> : <><Activity size={16}/> Analyze excerpt</>}</button>
      </div>
      {error && <div className="notice error-notice">{error}</div>}
    </section>
    {!inspection && <div className="panel inspector-placeholder"><div className="placeholder-mark"><Signal size={23}/></div><b>Choose an excerpt to begin</b><span>The inspector will show waveform, spectrogram, local peaks and matching votes.</span></div>}
    {inspection && <div className="inspector-results">
      <div className="inspector-meta"><div><span className="panel-label">ANALYZED EXCERPT</span><b>{track?.title}</b><span>{inspection.duration_seconds}s · {inspection.fingerprint_count.toLocaleString()} fingerprint pairs</span></div><div className="mini-result"><b>{inspection.match.matched ? 'Match found' : 'Unknown result'}</b><span>{inspection.match.latency_ms} ms</span></div></div>
      <section className="panel chart-panel"><ChartTitle number="01" title="Waveform" description="RMS amplitude envelope from decoded samples"/><WaveformChart values={inspection.waveform}/><div className="axis-caption"><span>Time · 0 s</span><span>{inspection.duration_seconds.toFixed(1)} s</span><span>Amplitude</span></div></section>
      <section className="panel chart-panel"><ChartTitle number="02" title="Spectrogram & local peaks" description="Log magnitude from the STFT. Dots mark detected local spectral maxima."/><SpectrogramChart inspection={inspection}/><div className="chart-legend"><span><i className="legend-peak"/> Detected peak</span><span>Frequency · {inspection.spectrogram_min_hz}–{inspection.spectrogram_max_hz} Hz</span><span>{inspection.duration_seconds.toFixed(1)} seconds</span></div></section>
      <div className="inspector-two-col"><section className="panel chart-panel"><ChartTitle number="03" title="Constellation map" description="Anchors connect to future peaks used to build hashes."/><ConstellationChart inspection={inspection}/><div className="chart-legend"><span><i className="legend-line"/> Fingerprint pair</span><span>{inspection.fingerprints.length} displayed</span></div></section>
        <section className="panel chart-panel vote-panel"><ChartTitle number="04" title="Time-offset voting" description="The strongest windows are ordered by estimated track position."/>{inspection.votes.length ? <VoteChart values={inspection.votes}/> : <div className="empty-inline">No matching hash offsets were found.</div>}<div className="axis-caption"><span>Candidate track time</span><span>Distinct fingerprint support</span></div></section></div>
      <section className="panel pairs-panel"><ChartTitle number="05" title="Example fingerprint pairs" description="A compact sample of the actual anchor, target interval and frequency bins."/><div className="table-wrap"><table><thead><tr><th>Anchor time</th><th>Δ time</th><th>Anchor bin</th><th>Target bin</th><th>Hash input</th></tr></thead><tbody>{inspection.fingerprints.slice(0,12).map((pair, index) => <tr key={index}><td>{pair.time.toFixed(2)} s</td><td>{pair.delta_seconds.toFixed(2)} s</td><td>{pair.low_frequency_bin}</td><td>{pair.high_frequency_bin}</td><td><span className="hash-chip">{pair.low_frequency_bin} · {pair.high_frequency_bin} · {Math.round(pair.delta_seconds * 11025 / 256)}</span></td></tr>)}</tbody></table></div></section>
    </div>}
  </>
}
function ChartTitle({number, title, description}: {number: string; title: string; description: string}) { return <div className="chart-title"><span>{number}</span><div><h3>{title}</h3><p>{description}</p></div></div> }
function WaveformChart({values}: {values: number[]}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  useEffect(() => { const canvas = canvasRef.current; const ctx = canvas?.getContext('2d'); if (!canvas || !ctx) return
    const w = canvas.width, h = canvas.height; ctx.clearRect(0,0,w,h)
    ctx.strokeStyle = '#21303c'; ctx.lineWidth = 1
    for (let row = 1; row < 4; row++) {ctx.beginPath();ctx.moveTo(0,row*h/4);ctx.lineTo(w,row*h/4);ctx.stroke()}
    const max = Math.max(...values, 0.001); ctx.fillStyle = '#43d4db'
    values.forEach((value,index)=>{const x=index/(values.length-1)*w;const height=Math.max(1,value/max*(h*.7));ctx.fillRect(x,h/2-height/2,Math.max(1,w/values.length),height)})
  }, [values])
  return <canvas ref={canvasRef} width="1200" height="150" className="chart-canvas" aria-label="Waveform visualization"/>
}
function SpectrogramChart({inspection}: {inspection: Inspection}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const {spectrogram, peaks, duration_seconds, spectrogram_min_hz, spectrogram_max_hz} = inspection
  useEffect(() => { const canvas=canvasRef.current;const ctx=canvas?.getContext('2d');if(!canvas||!ctx||!spectrogram.length)return
    const w=canvas.width,h=canvas.height;ctx.clearRect(0,0,w,h);const rows=spectrogram.length,cols=spectrogram[0]?.length||1
    for(let y=0;y<h;y+=2){const row=Math.min(rows-1,Math.floor((1-y/h)*rows));for(let x=0;x<w;x+=2){const value=spectrogram[row][Math.min(cols-1,Math.floor(x/w*cols))]/255;ctx.fillStyle=`rgb(${Math.round(8+value*25)},${Math.round(15+value*150)},${Math.round(27+value*195)})`;ctx.fillRect(x,y,2,2)}}
    ctx.fillStyle='#f3d36a'; for(const peak of peaks){const x=peak.time/duration_seconds*w;const y=h-(peak.frequency-spectrogram_min_hz)/(spectrogram_max_hz-spectrogram_min_hz)*h;if(y>0&&y<h&&x<w)ctx.fillRect(x,y,2,2)}
  }, [spectrogram, peaks, duration_seconds, spectrogram_min_hz, spectrogram_max_hz])
  return <canvas ref={canvasRef} width="1200" height="310" className="chart-canvas" aria-label="Spectrogram with detected spectral peaks"/>
}
function ConstellationChart({inspection}: {inspection: Inspection}) {
  const maxTime=inspection.duration_seconds
  return <svg className="constellation" viewBox="0 0 1000 300" role="img" aria-label="Spectral peak constellation map">
    {[0,1,2,3,4].map((i)=><line key={`g${i}`} x1="0" x2="1000" y1={i*75} y2={i*75} stroke="#202b36"/>)}
    {inspection.fingerprints.slice(0,120).map((pair,index)=>{const x=pair.time/maxTime*1000,x2=Math.min(1000,(pair.time+pair.delta_seconds)/maxTime*1000);const y=300-pair.low_frequency_bin/1024*300,y2=300-pair.high_frequency_bin/1024*300;return <g key={index}><line x1={x} y1={y} x2={x2} y2={y2} stroke="#42cbd3" strokeOpacity=".42"/><circle cx={x} cy={y} r="2.5" fill="#e8c967"/><circle cx={x2} cy={y2} r="2" fill="#54cad2"/></g>})}
  </svg>
}
type OffsetCluster = {offset_seconds: number; votes: number; distinct_query_fingerprints: number}

function VoteChart({values}: {values: OffsetCluster[]}) {
  const bars = useMemo(() => values.slice(0, 100).sort((a, b) => a.offset_seconds - b.offset_seconds), [values])
  const max = Math.max(...bars.map((bar) => bar.distinct_query_fingerprints), 1)
  return <div className="vote-chart">{bars.map((bar, index) =>
    <div key={index} className="vote-bar-wrap"
      title={`${bar.offset_seconds.toFixed(3)} s · ${bar.distinct_query_fingerprints} distinct fingerprints · ${bar.votes} votes`}>
      <i className="vote-bar" style={{height: `${Math.max(2, bar.distinct_query_fingerprints / max * 100)}%`}}/>
    </div>
  )}</div>
}

function EvaluationLab({trackCount}: {trackCount: number}) {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [lastRun, setLastRun] = useState('')
  const dataset = 'playlist'
  const load = async () => {setSummary(null);try {const response=await fetch(`${API}/api/evaluation/results?dataset=${encodeURIComponent(dataset)}`);const data=await response.json();if(data.ready){setSummary(data);setLastRun('Saved local benchmark')}} catch {}}
  useEffect(() => { void load() }, [dataset])
  const run = async () => {setBusy(true);setError('');try{const response=await fetch(`${API}/api/evaluation/run?dataset=${encodeURIComponent(dataset)}`,{method:'POST'});const data=await response.json();if(!response.ok)throw new Error(data.detail??'Benchmark failed');setSummary(data);setLastRun('Just completed')}catch(caught){setError(caught instanceof Error?caught.message:'Benchmark failed')}finally{setBusy(false)}}
  const clean=summary?.final_clean;const conditions=summary?.conditions
  return <>
    <SectionTitle eyebrow="REPRODUCIBLE EXPERIMENTS" title="Evaluation lab" description="Calibration and final queries use separate excerpts from your playlist. Ten playlist tracks are held out as unknown songs." right={<div className="evaluation-actions"><span className="small-tag">USER PLAYLIST · {trackCount} TRACKS</span><button className="button button-primary" onClick={() => void run()} disabled={busy}>{busy?<><LoaderCircle size={16} className="spin"/> Running evaluation</>:<><FlaskConical size={16}/> Run evaluation</>}</button></div>}/>
    {error && <div className="notice error-notice">{error}</div>}
    {!summary && <div className="panel inspector-placeholder"><div className="placeholder-mark"><FlaskConical size={23}/></div><b>No benchmark results yet</b><span>Run the seeded evaluation to measure actual matches, false accepts and latency.</span></div>}
    {summary && <>
      <div className="evaluation-banner"><div><span className="panel-label">CURRENT RUN · {collectionLabel(summary.dataset)} · SEED {summary.seed}</span><b>{summary.indexed_tracks} tracks in evaluation index · {summary.holdout_unknown_recordings} playlist holdouts · {summary.full_library_tracks} tracks in app library</b><span>{lastRun} · calibration and final excerpts use different positions</span></div><a className="button button-secondary" href={`${API}/api/evaluation/results.csv?dataset=${encodeURIComponent(dataset)}`} download><Download size={15}/> Export CSV</a></div>
      <div className="stats-grid eval-stats"><StatCard icon={<Check size={17}/>} label="CLEAN ACCURACY" value={percent(clean?.accuracy)}/><StatCard icon={<CircleHelp size={17}/>} label="UNKNOWN FALSE ACCEPTS" value={`${clean?.false_accept_rate === undefined ? '—' : Math.round(clean.false_accept_rate * clean.unknown_count)}/${clean?.unknown_count}`}/><StatCard icon={<Activity size={17}/>} label="MEAN RECOGNITION" value={`${clean?.mean_latency_ms ?? '—'} ms`}/><StatCard icon={<Signal size={17}/>} label="MEAN TOP-1 OFFSET ERROR" value={`${clean?.mean_top1_timestamp_error_seconds?.toFixed(3) ?? '—'} s`}/><StatCard icon={<Signal size={17}/>} label="ALTERNATIVE OFFSET ERROR" value={`${clean?.mean_timestamp_error_seconds?.toFixed(3) ?? '—'} s`}/></div>
      <div className="eval-grid"><section className="panel eval-panel"><div className="panel-header-line"><div><span className="panel-label">CLEAN MATCHES</span><h2>Playlist evaluation</h2></div><span className="big-stat">{clean?.known_correct}/{clean?.known_count}</span></div><div className="metric-lines"><div><span>Known excerpts correct on split index</span><b>{percent(clean?.accuracy)}</b></div><div><span>Unknown playlist excerpts rejected</span><b>{clean?.unknown_rejected}/{clean?.unknown_count}</b></div><div><span>False acceptance rate</span><b>{percent(clean?.false_accept_rate)}</b></div><div><span>Known accuracy on full playlist library</span><b>{percent(summary.full_library_known?.accuracy)} · {summary.full_library_known?.known_correct}/{summary.full_library_known?.known_count}</b></div><div><span>Median alternative timestamp error</span><b>{clean?.median_timestamp_error_seconds?.toFixed(3)} s</b></div><div><span>95th percentile alternative error</span><b>{clean?.p95_timestamp_error_seconds?.toFixed(3)} s</b></div><div><span>Calibration cutoff</span><b>{summary.thresholds.min_votes} votes · {(summary.thresholds.min_coverage*100).toFixed(1)}% coverage · {(summary.thresholds.min_margin*100).toFixed(0)}% lead</b></div></div></section>
        <section className="panel eval-panel"><div className="panel-header-line"><div><span className="panel-label">SCORING COMPARISON</span><h2>Why offset voting?</h2></div><span className="small-tag">SAME QUERY SET</span></div><div className="compare-box"><div><span>Hash overlap baseline</span><b>{percent(summary.overlap_baseline.accuracy)}</b><small>{summary.overlap_baseline.correct} / {summary.overlap_baseline.count} IDs</small></div><div className="compare-divider"><ChevronDown size={15}/></div><div className="compare-best"><span>Offset cluster voting</span><b>{percent(summary.time_offset_voting.accuracy)}</b><small>{summary.time_offset_voting.correct} / {summary.time_offset_voting.count} IDs</small></div></div><p className="eval-explain">Overlap counts shared hashes. Offset voting groups matches that agree on where a clip starts in the song.</p></section></div>
      <section className="panel condition-panel"><div className="panel-header-line"><div><span className="panel-label">ONE CONDITION AT A TIME</span><h2>Experiment results</h2></div><span className="seed-label">Deterministic seed · {summary.seed}</span></div><div className="table-wrap"><table><thead><tr><th>Condition</th><th>Queries</th><th>Correct or rejected</th><th>Accuracy</th><th>False accepts</th></tr></thead><tbody>{Object.entries(conditions ?? {}).map(([name,metric]:[string,any])=><tr key={name}><td>{conditionName(name)}</td><td>{metric.count}</td><td>{Math.round(metric.accuracy*metric.count)} / {metric.count}</td><td><span className={`percent-pill ${metric.accuracy>=.9?'good':''}`}>{percent(metric.accuracy)}</span></td><td>{metric.false_accepts}</td></tr>)}</tbody></table></div></section>
      <div className="panel evaluation-note"><CircleHelp size={16}/><span>{summary.warning} The 0 dB experiment adds noise equal in RMS energy to each clean clip. Ambient noise is synthesized, not a field recording. Small sample counts can swing percentages sharply.</span></div>
    </>}
  </>
}
function percent(value?: number) { return value === undefined || !Number.isFinite(value) ? '—' : `${(value*100).toFixed(0)}%` }
function conditionName(value: string) {
  if (value.startsWith('duration-')) return `${value.slice('duration-'.length).replace('s', ' s')} excerpt`
  if (value.startsWith('noise-')) return `Gaussian noise · ${value.slice('noise-'.length)} SNR`
  if (value.startsWith('mp3-')) return `MP3 · ${value.slice('mp3-'.length)}`
  if (value.startsWith('clean-')) return `Clean excerpt · ${value.slice('clean-'.length).replace('s', ' s')}`
  if (value === 'full-library-known') return 'Full library · known songs'
  return value
}
