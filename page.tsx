'use client'
import { useEffect, useRef, useState, useCallback } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import clsx from 'clsx'

// ── Types ─────────────────────────────────────────────────────────────────────
interface SonarData   { ts:number; nearest_m:number|null; material:string; confidence:number; echoes:{distance_m:number;amplitude:number;confidence:number;material:string}[]; clear_path:boolean; room:{estimated_axis_m?:number} }
interface SeismicData { ts:number; rms_mg:number; peak_mg:number; heartbeat:{detected:boolean;bpm:number;confidence:number}; footstep:{detected:boolean;count:number;cadence_hz:number;approaching:boolean}; structural:{event_type:string;dominant_hz:number;kurtosis:number}; machine:{detected:boolean;machine_type:string}; activity:string }
interface EMData       { ts:number; ap_count:number; rf_density:number; motion:{detected:boolean;confidence:number;intensity:string}; location:{label:string;confidence:number}; topology:{zones:Record<string,number>}; strongest_ap:{ssid:string;rssi:number}|null; ap_stats:{bssid:string;ssid:string;mean_rssi:number;std_rssi:number;motion_indicator:boolean}[] }
interface KineData     { ts:number; location:{label:string;confidence:number;known_locations:number}; features:number[]; learning:string|null }
interface TemporalData { ts:number; aliveness:number; aliveness_desc:string; space_type:string; space_confidence:number; trend:string; footstep_rate_hz:number; em_motion_rate:number }
interface KineLocation { label:string; signature_count:number }

type Tab = 'sonar'|'seismic'|'emvision'|'kinesthetic'|'temporal'|'unified'

const TABS: {id:Tab;icon:string;name:string}[] = [
  {id:'unified',     icon:'👁',  name:'UNIFIED'},
  {id:'sonar',       icon:'🔊', name:'SONAR'},
  {id:'seismic',     icon:'🌊', name:'SEISMIC'},
  {id:'emvision',    icon:'📡', name:'EM VISION'},
  {id:'kinesthetic', icon:'🧭', name:'KINE'},
  {id:'temporal',    icon:'🕐', name:'TEXTURE'},
]

const MAT_COLOR: Record<string,string> = {
  hard_wall:'#00f0c8', glass_wood:'#0074ff', soft_furnishing:'#ff6b1a',
  open_space:'#a855f7', unknown:'#5a7aaa', mixed:'#ffc840',
}

// ── Sonar Radar Canvas ───────────────────────────────────────────────────────
function SonarRadar({echoes, nearest_m}: {echoes:SonarData['echoes'],nearest_m:number|null}) {
  const ref = useRef<HTMLCanvasElement>(null)
  const MAX = 8.0
  useEffect(() => {
    const c = ref.current; if(!c) return
    const ctx = c.getContext('2d')!
    const W=c.offsetWidth*devicePixelRatio; const H=c.offsetHeight*devicePixelRatio
    c.width=W; c.height=H; ctx.scale(devicePixelRatio,devicePixelRatio)
    const w=c.offsetWidth; const h=c.offsetHeight
    const cx=w/2; const cy=h/2; const r=Math.min(w,h)*0.44
    ctx.clearRect(0,0,w,h)
    // Rings
    for(let i=1;i<=4;i++){
      ctx.beginPath(); ctx.arc(cx,cy,r*i/4,0,Math.PI*2)
      ctx.strokeStyle=`rgba(0,240,200,${0.06+i*0.03})`; ctx.lineWidth=1; ctx.stroke()
      ctx.fillStyle='rgba(0,240,200,.35)'; ctx.font=`${9/devicePixelRatio*devicePixelRatio}px monospace`; ctx.textAlign='center'
      ctx.fillText(`${(MAX*i/4).toFixed(1)}m`, cx, cy-r*i/4-3)
    }
    // Cross-hairs
    ctx.strokeStyle='rgba(0,240,200,.08)'; ctx.lineWidth=1
    ctx.beginPath(); ctx.moveTo(cx-r,cy); ctx.lineTo(cx+r,cy); ctx.stroke()
    ctx.beginPath(); ctx.moveTo(cx,cy-r); ctx.lineTo(cx,cy+r); ctx.stroke()
    // Phone icon center
    ctx.fillStyle='rgba(0,240,200,.9)'
    ctx.beginPath(); ctx.arc(cx,cy,6,0,Math.PI*2); ctx.fill()
    ctx.fillStyle='rgba(0,240,200,.15)'
    ctx.beginPath(); ctx.arc(cx,cy,14,0,Math.PI*2); ctx.fill()
    // Echo blips
    echoes.forEach((echo,i) => {
      const dist  = echo.distance_m
      const angle = (i / Math.max(echoes.length,1)) * Math.PI * 2 - Math.PI/2
      const pr    = (dist/MAX)*r
      const ex    = cx + Math.cos(angle)*pr
      const ey    = cy + Math.sin(angle)*pr
      const col   = MAT_COLOR[echo.material] || '#5a7aaa'
      // Glow
      const grd = ctx.createRadialGradient(ex,ey,0,ex,ey,14*echo.confidence)
      grd.addColorStop(0, col+'cc'); grd.addColorStop(1,'transparent')
      ctx.beginPath(); ctx.arc(ex,ey,14*echo.confidence,0,Math.PI*2)
      ctx.fillStyle=grd; ctx.fill()
      // Dot
      ctx.beginPath(); ctx.arc(ex,ey,5,0,Math.PI*2)
      ctx.fillStyle=col; ctx.fill()
      // Label
      ctx.fillStyle='rgba(212,228,255,.7)'; ctx.font='8px monospace'; ctx.textAlign='center'
      ctx.fillText(`${dist.toFixed(1)}m`, ex, ey-12)
    })
    // Nearest line
    if(nearest_m){
      const pr = (nearest_m/MAX)*r
      ctx.beginPath(); ctx.moveTo(cx,cy); ctx.lineTo(cx,cy-pr)
      ctx.strokeStyle='rgba(0,240,200,.5)'; ctx.lineWidth=1.5; ctx.setLineDash([4,4]); ctx.stroke(); ctx.setLineDash([])
    }
  }, [echoes, nearest_m])
  return <canvas ref={ref} className="w-full" style={{height:'240px'}} />
}

// ── Seismic Waveform Canvas ───────────────────────────────────────────────────
function SeismicWave({history}: {history:number[]}) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = ref.current; if(!c) return
    const ctx = c.getContext('2d')!
    const W=c.offsetWidth*devicePixelRatio; const H=c.offsetHeight*devicePixelRatio
    c.width=W; c.height=H; ctx.scale(devicePixelRatio,devicePixelRatio)
    const w=c.offsetWidth; const h=c.offsetHeight
    if(history.length < 2) return
    const mx = Math.max(...history.map(Math.abs), 1)
    ctx.clearRect(0,0,w,h)
    // Grid line
    ctx.strokeStyle='rgba(0,240,200,.06)'; ctx.lineWidth=1
    ctx.beginPath(); ctx.moveTo(0,h/2); ctx.lineTo(w,h/2); ctx.stroke()
    // Waveform
    const grad = ctx.createLinearGradient(0,0,w,0)
    grad.addColorStop(0,'rgba(0,240,200,.1)')
    grad.addColorStop(0.7,'rgba(0,240,200,.8)')
    grad.addColorStop(1,'#00f0c8')
    ctx.strokeStyle=grad; ctx.lineWidth=1.5; ctx.beginPath()
    history.forEach((v,i) => {
      const x = (i/history.length)*w
      const y = h/2 - (v/mx)*(h/2-8)
      i===0 ? ctx.moveTo(x,y) : ctx.lineTo(x,y)
    })
    ctx.stroke()
  },[history])
  return <canvas ref={ref} className="w-full rounded-lg" style={{height:'80px'}} />
}

// ── EM Field Grid ─────────────────────────────────────────────────────────────
function EMFieldGrid({ap_stats}: {ap_stats:EMData['ap_stats']}) {
  const sorted = [...ap_stats].sort((a,b)=>b.mean_rssi-a.mean_rssi).slice(0,12)
  return (
    <div className="grid grid-cols-3 gap-1.5">
      {sorted.map(ap => {
        const strength = Math.max(0, Math.min(1, (ap.mean_rssi+100)/60))
        const color    = ap.motion_indicator ? '#ff6b1a' : '#00f0c8'
        return (
          <div key={ap.bssid} className="rounded-xl p-2 border text-center relative overflow-hidden"
            style={{borderColor: color+'30', background: color+'08'}}>
            <div className="absolute bottom-0 left-0 right-0"
              style={{height:`${strength*100}%`, background:color+'10', transition:'height .5s'}}/>
            <p className="font-mono text-[8px] relative z-10 truncate"
              style={{color}}>{ap.ssid || ap.bssid.slice(-8)}</p>
            <p className="font-mono text-[10px] font-bold relative z-10"
              style={{color}}>{ap.mean_rssi}dB</p>
            {ap.motion_indicator && <span className="absolute top-1 right-1 text-[7px]">🏃</span>}
          </div>
        )
      })}
    </div>
  )
}

// ── Main App ──────────────────────────────────────────────────────────────────
export default function PhantomSense() {
  const [tab,        setTab]        = useState<Tab>('unified')
  const [sonar,      setSonar]      = useState<SonarData|null>(null)
  const [seismic,    setSeismic]    = useState<SeismicData|null>(null)
  const [em,         setEM]         = useState<EMData|null>(null)
  const [kine,       setKine]       = useState<KineData|null>(null)
  const [temporal,   setTemporal]   = useState<TemporalData|null>(null)
  const [wsState,    setWsState]    = useState<'off'|'on'|'connecting'>('off')
  const [seisBuf,    setSeisBuf]    = useState<number[]>([])
  const [locations,  setLocations]  = useState<KineLocation[]>([])
  const [learning,   setLearning]   = useState<string|null>(null)
  const [learnLabel, setLearnLabel] = useState('')
  const wsRef = useRef<WebSocket|null>(null)

  const WS_URL = process.env.NEXT_PUBLIC_PHANTOM_WS ?? 'ws://localhost:8766'

  // WS
  useEffect(() => {
    let ws: WebSocket; let retryT: ReturnType<typeof setTimeout>
    const connect = () => {
      setWsState('connecting')
      ws = new WebSocket(WS_URL)
      wsRef.current = ws
      ws.onopen  = () => setWsState('on')
      ws.onclose = () => { setWsState('off'); retryT=setTimeout(connect,3000) }
      ws.onerror = () => setWsState('off')
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data)
        switch(msg.type) {
          case 'sonar':       setSonar(msg.data); break
          case 'seismic':     setSeismic(msg.data)
            setSeisBuf(b=>[...b.slice(-120), msg.data.rms_mg||0]); break
          case 'em_vision':   setEM(msg.data); break
          case 'kinesthetic': setKine(msg.data); break
          case 'temporal':    setTemporal(msg.data); break
          case 'kine_locations': setLocations(msg.locations ?? []); break
          case 'kine_learning':  setLearning(msg.learning); break
          case 'kine_learned':
            setLearning(null)
            setLocations(msg.locations ?? [])
            break
        }
      }
    }
    connect()
    return () => { clearTimeout(retryT); ws?.close() }
  }, [WS_URL])

  const send = useCallback((msg:object) => {
    wsRef.current?.readyState===WebSocket.OPEN && wsRef.current.send(JSON.stringify(msg))
  },[])

  const startLearn = () => { if(learnLabel.trim()){ send({type:'kine_learn_start',label:learnLabel.trim()}); setLearning(learnLabel.trim()) }}
  const stopLearn  = () => send({type:'kine_learn_stop'})
  const learnEM    = () => { if(learnLabel.trim()) send({type:'em_learn',label:learnLabel.trim()}) }

  const aliveness = temporal?.aliveness ?? 0
  const aliColor  = aliveness>75?'#00e87a':aliveness>40?'#ffc840':aliveness>15?'#ff6b1a':'#5a7aaa'

  return (
    <div className="min-h-screen bg-bg flex flex-col font-sans overflow-hidden">

      {/* Ambient background */}
      <div className="fixed inset-0 pointer-events-none z-0"
        style={{background:`radial-gradient(ellipse 80% 50% at 50% -10%, rgba(168,85,247,.1) 0%, transparent 60%)`}}/>

      {/* Header */}
      <header className="relative z-10 flex items-center gap-3 px-4 py-3 border-b border-line">
        <div className="w-9 h-9 rounded-xl flex items-center justify-center text-lg"
          style={{background:'linear-gradient(135deg,#a855f7,#0074ff)',boxShadow:'0 0 20px rgba(168,85,247,.4)'}}>
          👁
        </div>
        <div>
          <h1 className="font-sans font-extrabold text-white text-base tracking-tight leading-none">PHANTOM SENSE</h1>
          <p className="font-mono text-[9px] text-dim">5 new senses · never done before</p>
        </div>
        <div className={clsx('ml-auto flex items-center gap-1.5 font-mono text-[10px]',
          wsState==='on'?'text-green':wsState==='connecting'?'text-yellow':'text-red')}>
          <span className={clsx('w-2 h-2 rounded-full',
            wsState==='on'?'bg-green animate-pulse':wsState==='connecting'?'bg-yellow animate-blink':'bg-red')}/>
          {wsState==='on'?'SENSING':wsState==='connecting'?'INIT…':'OFFLINE'}
        </div>
      </header>

      {/* Aliveness strip */}
      {temporal && (
        <div className="relative z-10 px-4 py-1.5 flex items-center gap-2">
          <span className="font-mono text-[9px] text-dim uppercase tracking-wider flex-shrink-0">Space</span>
          <div className="flex-1 h-2 bg-bg3 rounded-full overflow-hidden">
            <motion.div className="h-full rounded-full"
              style={{background:aliColor}} animate={{width:`${aliveness}%`}} transition={{duration:.8}}/>
          </div>
          <span className="font-mono text-[10px] font-bold flex-shrink-0" style={{color:aliColor}}>
            {temporal.aliveness_desc}
          </span>
          <span className="font-mono text-[9px] text-dim flex-shrink-0">
            {temporal.space_type?.replace(/_/g,' ')}
          </span>
        </div>
      )}

      {/* Content */}
      <main className="relative z-10 flex-1 overflow-y-auto px-4 py-3">
        <AnimatePresence mode="wait">
          <motion.div key={tab}
            initial={{opacity:0,y:8}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-8}}
            transition={{duration:.15}}>

            {/* ── UNIFIED VIEW ── */}
            {tab==='unified' && (
              <div className="space-y-3">
                {/* Sonar mini */}
                {sonar && (
                  <div className="glass rounded-2xl p-4">
                    <div className="flex items-center gap-2 mb-3">
                      <span className="text-sm">🔊</span>
                      <span className="font-mono text-[10px] text-dim uppercase tracking-wider">Acoustic Sonar</span>
                      <span className="ml-auto font-mono text-xs" style={{color:MAT_COLOR[sonar.material]||'#5a7aaa'}}>
                        {sonar.nearest_m ? `${sonar.nearest_m.toFixed(2)}m · ${sonar.material?.replace(/_/g,' ')}` : 'clear'}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      {[0.3,1,2,3,5,8].map(d=>(
                        <div key={d} className="flex-1 h-8 rounded-lg flex items-end justify-center pb-1 text-[7px] font-mono text-dim relative overflow-hidden"
                          style={{background:'rgba(0,240,200,.04)',border:'1px solid rgba(0,240,200,.08)'}}>
                          {sonar.nearest_m && Math.abs(sonar.nearest_m-d)<0.5 && (
                            <div className="absolute inset-0 rounded-lg animate-pulse"
                              style={{background:(MAT_COLOR[sonar.material]||'#00f0c8')+'20'}}/>
                          )}
                          {d}m
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Seismic mini */}
                {seismic && (
                  <div className="glass rounded-2xl p-4">
                    <div className="flex items-center gap-2 mb-2">
                      <span className="text-sm">🌊</span>
                      <span className="font-mono text-[10px] text-dim uppercase tracking-wider">Seismic</span>
                      <span className="ml-auto font-mono text-xs text-text">{seismic.activity?.replace(/_/g,' ')}</span>
                    </div>
                    <SeismicWave history={seisBuf.slice(-60)}/>
                    <div className="flex gap-3 mt-2">
                      {seismic.heartbeat?.detected && (
                        <div className="flex items-center gap-1.5">
                          <span className="text-red animate-pulse">❤️</span>
                          <span className="font-mono text-xs text-red font-bold">{seismic.heartbeat.bpm} BPM</span>
                        </div>
                      )}
                      {seismic.footstep?.detected && (
                        <div className="flex items-center gap-1.5">
                          <span className="text-orange">{seismic.footstep.approaching?'→':'←'}</span>
                          <span className="font-mono text-xs text-orange">{seismic.footstep.count} steps</span>
                        </div>
                      )}
                      <span className="font-mono text-[10px] text-dim ml-auto">{seismic.rms_mg?.toFixed(1)}mg</span>
                    </div>
                  </div>
                )}

                {/* EM + Kine row */}
                <div className="grid grid-cols-2 gap-3">
                  {em && (
                    <div className="glass rounded-2xl p-3">
                      <p className="font-mono text-[9px] text-dim mb-1.5">📡 EM VISION</p>
                      <p className="font-mono text-xs font-bold" style={{color:em.motion?.detected?'#ff6b1a':'#00f0c8'}}>
                        {em.motion?.detected ? `Motion ${em.motion.intensity}` : 'Still'}
                      </p>
                      <p className="font-mono text-[9px] text-dim mt-1">{em.ap_count} APs · {em.rf_density} RF</p>
                      {em.location?.label!=='unknown' && (
                        <p className="font-mono text-[9px] text-violet mt-0.5">
                          📍 {em.location.label} ({Math.round(em.location.confidence*100)}%)
                        </p>
                      )}
                    </div>
                  )}
                  {kine && (
                    <div className="glass rounded-2xl p-3">
                      <p className="font-mono text-[9px] text-dim mb-1.5">🧭 KINE MEMORY</p>
                      <p className="font-mono text-xs font-bold text-cyan truncate">
                        {kine.location?.label || 'learning…'}
                      </p>
                      <p className="font-mono text-[9px] text-dim mt-1">
                        {kine.location?.confidence ? `${Math.round(kine.location.confidence*100)}% conf` : '—'}
                      </p>
                      <p className="font-mono text-[9px] text-dim">{kine.location?.known_locations||0} places</p>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* ── SONAR ── */}
            {tab==='sonar' && (
              <div className="space-y-4">
                <div className="glass rounded-2xl p-4">
                  <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-3">Acoustic Sonar Map</p>
                  {sonar ? <SonarRadar echoes={sonar.echoes??[]} nearest_m={sonar.nearest_m??null}/> :
                    <div className="h-60 flex items-center justify-center text-dim font-mono text-sm">Waiting for sonar data…</div>}
                </div>
                {sonar && (
                  <div className="glass rounded-2xl p-4 space-y-2">
                    {[
                      {label:'Nearest Surface', value: sonar.nearest_m ? `${sonar.nearest_m.toFixed(2)}m` : 'none', color:MAT_COLOR[sonar.material]||'#5a7aaa'},
                      {label:'Material',        value: sonar.material?.replace(/_/g,' ')||'?', color:'#d4e4ff'},
                      {label:'Confidence',      value: `${Math.round(sonar.confidence*100)}%`, color:'#00f0c8'},
                      {label:'Echo Count',      value: String(sonar.echoes?.length||0), color:'#d4e4ff'},
                      {label:'Clear Path',      value: sonar.clear_path?'Yes':'No', color:sonar.clear_path?'#00e87a':'#ff2d55'},
                      {label:'Room Axis Est.',  value: sonar.room?.estimated_axis_m ? `${sonar.room.estimated_axis_m}m` : '?', color:'#a855f7'},
                    ].map(r=>(
                      <div key={r.label} className="flex justify-between items-center py-1.5 border-b border-line/20 last:border-0">
                        <span className="font-mono text-[10px] text-dim">{r.label}</span>
                        <span className="font-mono text-xs font-bold" style={{color:r.color}}>{r.value}</span>
                      </div>
                    ))}
                  </div>
                )}
                <button onClick={()=>send({type:'sonar_ping'})}
                  className="w-full py-3 rounded-2xl font-mono text-sm bg-cyan/10 border border-cyan/30 text-cyan hover:bg-cyan/20 touch">
                  🔊 Single Ping
                </button>
              </div>
            )}

            {/* ── SEISMIC ── */}
            {tab==='seismic' && seismic && (
              <div className="space-y-4">
                <div className="glass rounded-2xl p-4">
                  <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">Live Waveform</p>
                  <SeismicWave history={seisBuf.slice(-120)}/>
                  <div className="flex justify-between mt-1">
                    <span className="font-mono text-[9px] text-dim">120 samples</span>
                    <span className="font-mono text-[9px] text-dim">{seismic.rms_mg?.toFixed(2)}mg RMS</span>
                  </div>
                </div>
                <div className="space-y-2">
                  {[
                    {title:'❤️ Heartbeat', icon:'❤️', data: seismic.heartbeat, fields:[
                      {k:'BPM',   v:seismic.heartbeat?.detected ? String(seismic.heartbeat.bpm) : '—', c:'#ff2d55'},
                      {k:'Conf',  v:seismic.heartbeat?.detected ? `${Math.round((seismic.heartbeat.confidence||0)*100)}%`:'—', c:'#d4e4ff'},
                    ]},
                    {title:'👣 Footsteps', icon:'👣', data:seismic.footstep, fields:[
                      {k:'Count',    v:String(seismic.footstep?.count||0),   c:'#ffc840'},
                      {k:'Cadence',  v:seismic.footstep?.cadence_hz ? `${(seismic.footstep.cadence_hz*60).toFixed(0)} steps/min`:'—', c:'#ffc840'},
                      {k:'Direction',v:seismic.footstep?.approaching?'→ Approaching':'← Departing', c:seismic.footstep?.approaching?'#ff2d55':'#00e87a'},
                    ]},
                    {title:'🏗️ Structural', icon:'🏗️', data:seismic.structural, fields:[
                      {k:'Event',    v:seismic.structural?.event_type?.replace(/_/g,' ')||'quiet', c:'#a855f7'},
                      {k:'Dom. Hz',  v:`${seismic.structural?.dominant_hz||0}Hz`, c:'#d4e4ff'},
                      {k:'Kurtosis', v:String(seismic.structural?.kurtosis?.toFixed(1)||0), c:'#d4e4ff'},
                    ]},
                    {title:'⚙️ Machine', icon:'⚙️', data:seismic.machine, fields:[
                      {k:'Type',     v:seismic.machine?.machine_type?.replace(/_/g,' ')||'none', c:'#0074ff'},
                      {k:'Detected', v:seismic.machine?.detected?'Yes':'No', c:seismic.machine?.detected?'#00e87a':'#5a7aaa'},
                    ]},
                  ].map(s=>(
                    <div key={s.title} className="glass rounded-2xl p-3">
                      <p className="font-mono text-[9px] text-dim uppercase mb-2">{s.title}</p>
                      <div className="grid grid-cols-2 gap-1.5">
                        {s.fields.map(f=>(
                          <div key={f.k} className="text-center">
                            <p className="font-mono text-[8px] text-dim">{f.k}</p>
                            <p className="font-mono text-xs font-bold" style={{color:f.c}}>{f.v}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* ── EM VISION ── */}
            {tab==='emvision' && (
              <div className="space-y-4">
                {em && <>
                  <div className="glass rounded-2xl p-4">
                    <div className="flex items-center justify-between mb-3">
                      <p className="font-mono text-[9px] text-dim uppercase tracking-wider">RF Field Map</p>
                      <span className={clsx('font-mono text-[10px] font-bold', em.motion?.detected?'text-orange animate-blink':'text-cyan')}>
                        {em.motion?.detected ? `🏃 ${em.motion.intensity} motion` : '● still'}
                      </span>
                    </div>
                    <EMFieldGrid ap_stats={em.ap_stats??[]}/>
                  </div>
                  <div className="grid grid-cols-3 gap-2">
                    {[
                      {l:'APs',       v:em.ap_count,    c:'#00f0c8'},
                      {l:'RF Density',v:em.rf_density,  c:'#0074ff'},
                      {l:'Motion APs',v:em.motion?.affected_aps||0, c:'#ff6b1a'},
                    ].map(s=>(
                      <div key={s.l} className="glass rounded-xl p-2.5 text-center">
                        <p className="font-mono text-xl font-bold" style={{color:s.c}}>{s.v}</p>
                        <p className="font-mono text-[8px] text-dim mt-0.5">{s.l}</p>
                      </div>
                    ))}
                  </div>
                  <div className="glass rounded-2xl p-4">
                    <p className="font-mono text-[9px] text-dim uppercase mb-2">RF Location</p>
                    <p className="font-mono text-sm font-bold text-cyan">{em.location?.label||'unknown'}</p>
                    <p className="font-mono text-[10px] text-dim">{Math.round((em.location?.confidence||0)*100)}% confidence</p>
                  </div>
                  <div className="flex gap-2">
                    <input value={learnLabel} onChange={e=>setLearnLabel(e.target.value)}
                      placeholder="Label this location…"
                      className="flex-1 bg-bg3 border border-line rounded-xl px-3 py-2.5 font-mono text-xs text-text placeholder-dim focus:outline-none focus:border-violet touch"/>
                    <button onClick={learnEM} disabled={!learnLabel.trim()}
                      className="px-3 py-2.5 bg-violet/10 border border-violet/30 text-violet rounded-xl font-mono text-xs disabled:opacity-40 touch">
                      Learn RF
                    </button>
                  </div>
                </>}
              </div>
            )}

            {/* ── KINESTHETIC ── */}
            {tab==='kinesthetic' && (
              <div className="space-y-4">
                {kine && (
                  <div className="glass rounded-2xl p-4">
                    <p className="font-mono text-[9px] text-dim uppercase mb-2">Current Location (Motion Only)</p>
                    <p className="font-mono text-2xl font-bold text-cyan">{kine.location?.label||'?'}</p>
                    <p className="font-mono text-xs text-dim">{Math.round((kine.location?.confidence||0)*100)}% confidence · {kine.location?.known_locations} learned places</p>
                    {kine.learning && (
                      <div className="mt-2 flex items-center gap-2 text-yellow">
                        <span className="animate-blink">●</span>
                        <span className="font-mono text-xs">Learning: {kine.learning}</span>
                      </div>
                    )}
                  </div>
                )}
                <div className="glass rounded-2xl p-4">
                  <p className="font-mono text-[9px] text-dim uppercase mb-3">Teach a Location</p>
                  <div className="flex gap-2 mb-3">
                    <input value={learnLabel} onChange={e=>setLearnLabel(e.target.value)}
                      placeholder="Name (e.g. my desk, bus seat…)"
                      className="flex-1 bg-bg3 border border-line rounded-xl px-3 py-2.5 font-mono text-xs text-text placeholder-dim focus:outline-none focus:border-cyan touch"/>
                  </div>
                  <div className="flex gap-2">
                    {!learning ? (
                      <button onClick={startLearn} disabled={!learnLabel.trim()}
                        className="flex-1 py-3 rounded-xl font-mono text-xs bg-cyan/10 border border-cyan/30 text-cyan disabled:opacity-40 touch">
                        ● Start Learning
                      </button>
                    ) : (
                      <button onClick={stopLearn}
                        className="flex-1 py-3 rounded-xl font-mono text-xs bg-red/10 border border-red/30 text-red animate-blink touch">
                        ⏹ Stop Learning
                      </button>
                    )}
                  </div>
                </div>
                <div>
                  <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">Known Locations</p>
                  {locations.length===0 ? (
                    <p className="font-mono text-xs text-dim text-center py-4">No locations learned yet</p>
                  ) : (
                    <div className="space-y-1.5">
                      {locations.map(l=>(
                        <div key={l.label} className="glass rounded-xl px-3 py-2.5 flex items-center gap-2">
                          <span className="text-base">📍</span>
                          <div className="flex-1">
                            <p className="font-mono text-xs font-bold text-text">{l.label}</p>
                            <p className="font-mono text-[9px] text-dim">{l.signature_count} motion signatures</p>
                          </div>
                          <button onClick={()=>send({type:'kine_forget',label:l.label})}
                            className="text-dim hover:text-red touch px-1 text-xs">✕</button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* ── TEMPORAL TEXTURE ── */}
            {tab==='temporal' && temporal && (
              <div className="space-y-4">
                <div className="glass rounded-2xl p-6 text-center">
                  <p className="font-mono text-[9px] text-dim uppercase tracking-wider mb-2">Space Aliveness</p>
                  <div className="relative w-32 h-32 mx-auto">
                    <svg viewBox="0 0 100 100" className="w-full h-full -rotate-90">
                      <circle cx="50" cy="50" r="40" fill="none" stroke="rgba(255,255,255,.06)" strokeWidth="8"/>
                      <circle cx="50" cy="50" r="40" fill="none" stroke={aliColor} strokeWidth="8"
                        strokeDasharray={`${aliveness*2.51} 251`} strokeLinecap="round"
                        style={{transition:'stroke-dasharray .8s ease'}}/>
                    </svg>
                    <div className="absolute inset-0 flex flex-col items-center justify-center">
                      <p className="font-sans text-3xl font-black" style={{color:aliColor}}>{aliveness}</p>
                      <p className="font-mono text-[8px] text-dim">/100</p>
                    </div>
                  </div>
                  <p className="font-mono text-sm font-bold mt-2" style={{color:aliColor}}>{temporal.aliveness_desc}</p>
                  <p className="font-mono text-[10px] text-dim mt-1">{temporal.space_type?.replace(/_/g,' ')} · {temporal.trend}</p>
                </div>
                <div className="glass rounded-2xl p-4 space-y-3">
                  {[
                    {label:'Space Type',    v: temporal.space_type?.replace(/_/g,' ')||'?',         color:'#a855f7'},
                    {label:'Type Conf.',    v: `${Math.round((temporal.space_confidence||0)*100)}%`, color:'#d4e4ff'},
                    {label:'Trend',         v: temporal.trend||'?',                                   color:'#ffc840'},
                    {label:'Footstep Rate', v: `${((temporal.footstep_rate_hz||0)*60).toFixed(1)}/min`, color:'#ff6b1a'},
                    {label:'RF Motion Rate',v: `${Math.round((temporal.em_motion_rate||0)*100)}%`,   color:'#0074ff'},
                  ].map(r=>(
                    <div key={r.label} className="flex justify-between items-center py-1 border-b border-line/20 last:border-0">
                      <span className="font-mono text-[10px] text-dim">{r.label}</span>
                      <span className="font-mono text-xs font-bold" style={{color:r.color}}>{r.v}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

          </motion.div>
        </AnimatePresence>
      </main>

      {/* Bottom nav */}
      <nav className="relative z-10 flex border-t border-line bg-bg2">
        {TABS.map(t=>(
          <button key={t.id} onClick={()=>setTab(t.id)}
            className={clsx('flex-1 flex flex-col items-center justify-center gap-0.5 py-2.5 touch transition-colors',
              tab===t.id?'text-violet border-t-2 border-violet -mt-px bg-violet/5':'text-dim border-t-2 border-transparent')}>
            <span className="text-base leading-none">{t.icon}</span>
            <span className="font-mono text-[7px] tracking-wider uppercase">{t.name}</span>
          </button>
        ))}
      </nav>
    </div>
  )
}
