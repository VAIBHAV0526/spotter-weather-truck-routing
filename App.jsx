import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const API = import.meta.env.VITE_API_BASE || ''
const RISK_COLORS = ['#2e9e5b', '#e6c229', '#e07b24', '#d63a2f', '#5b1a6e']
const RISK_NAMES = ['Low', 'Moderate', 'High', 'Severe', 'No Travel']
const ROUTE_COLORS = ['#1565c0', '#8e24aa', '#00838f']

function PlaceInput({ label, value, onChange }) {
  const [suggestions, setSuggestions] = useState([])
  const timer = useRef()
  const search = (q) => {
    onChange({ label: q })
    clearTimeout(timer.current)
    if (q.length < 3) return setSuggestions([])
    timer.current = setTimeout(async () => {
      const r = await fetch(`${API}/api/geocode?q=${encodeURIComponent(q)}`)
      const d = await r.json(); setSuggestions(d.results || [])
    }, 400)
  }
  return (
    <label className="field">{label}
      <input value={value.label || ''} onChange={e => search(e.target.value)}
             placeholder="City or address" autoComplete="off" />
      {suggestions.length > 0 && (
        <ul className="suggestions">{suggestions.map((s, i) => (
          <li key={i} onClick={() => { onChange(s); setSuggestions([]) }}>{s.label}</li>))}
        </ul>)}
    </label>)
}

export default function App() {
  const [origin, setOrigin] = useState({ label: 'Chicago, IL' })
  const [destination, setDestination] = useState({ label: 'Indianapolis, IN' })
  const [departure, setDeparture] = useState(() => {
    const d = new Date(Date.now() + 3600e3); d.setMinutes(0)
    return d.toISOString().slice(0, 16)
  })
  const [load, setLoad] = useState(35000)
  const [spacing, setSpacing] = useState(25)
  const [data, setData] = useState(null)
  const [selected, setSelected] = useState(0)
  const [hour, setHour] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const mapRef = useRef(); const layerRef = useRef()

  useEffect(() => {
    mapRef.current = L.map('map').setView([39.5, -86.5], 6)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      { attribution: '&copy; OpenStreetMap contributors' }).addTo(mapRef.current)
    layerRef.current = L.layerGroup().addTo(mapRef.current)
  }, [])

  useEffect(() => {  // redraw map on data / selection / slider change
    if (!data || !layerRef.current) return
    const layer = layerRef.current; layer.clearLayers()
    const bounds = []
    // heatmap corridor (under routes)
    data.heatmap.forEach(p => {
      const score = p.hourly_risk[hour] ?? 0
      L.circle([p.lat, p.lon], { radius: 22000, color: RISK_COLORS[score],
        weight: 0, fillColor: RISK_COLORS[score], fillOpacity: 0.28 + score * 0.1 })
        .bindTooltip(`${RISK_NAMES[score]} risk at +${hour}h`).addTo(layer)
    })
    data.routes.forEach(route => {
      const latlngs = route.geometry.map(([lon, lat]) => [lat, lon])
      bounds.push(...latlngs)
      L.polyline(latlngs, { color: ROUTE_COLORS[route.id],
        weight: route.id === selected ? 6 : 3,
        opacity: route.id === selected ? 1 : 0.45 })
        .bindTooltip(`Route ${route.id + 1}${route.recommended ? ' (recommended)' : ''}`)
        .on('click', () => setSelected(route.id)).addTo(layer)
      if (route.id === selected) route.checkpoints.forEach(cp => {
        L.circleMarker([cp.lat, cp.lon], { radius: 6, color: '#fff', weight: 1.5,
          fillColor: RISK_COLORS[cp.risk.score], fillOpacity: 1 })
          .bindPopup(`<b>${cp.miles_from_origin} mi</b> · ETA ${new Date(cp.eta).toLocaleString()}<br/>
            Risk: <b>${cp.risk.level}</b><br/>Wind ${cp.weather.wind_mph.toFixed(0)} mph ·
            Rain ${cp.weather.rain_in_hr.toFixed(2)} in/hr · Snow ${cp.weather.snow_in_hr.toFixed(2)} in/hr<br/>
            ${cp.risk.reasons.join('; ')}`).addTo(layer)
      })
    })
    L.marker([data.origin.lat, data.origin.lon]).addTo(layer).bindTooltip('Origin')
    L.marker([data.destination.lat, data.destination.lon]).addTo(layer).bindTooltip('Destination')
    if (bounds.length) mapRef.current.fitBounds(bounds, { padding: [30, 30] })
  }, [data, selected, hour])

  const plan = async (e) => {
    e.preventDefault(); setLoading(true); setError('')
    try {
      const r = await fetch(`${API}/api/plan`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ origin, destination,
          departure: new Date(departure).toISOString(),
          load_lb: Number(load), spacing_miles: Number(spacing) }) })
      const d = await r.json()
      if (!r.ok) throw new Error(d.error || 'Request failed')
      setData(d); setSelected(d.recommended_route_id); setHour(0)
    } catch (err) { setError(err.message) } finally { setLoading(false) }
  }

  const fmtDur = s => `${Math.floor(s / 3600)}h ${Math.round(s % 3600 / 60)}m`
  return (
    <div className="layout">
      <aside>
        <h1>🚛 Weather-Aware Truck Routing</h1>
        <form onSubmit={plan}>
          <PlaceInput label="Origin" value={origin} onChange={setOrigin} />
          <PlaceInput label="Destination" value={destination} onChange={setDestination} />
          <label className="field">Departure
            <input type="datetime-local" value={departure}
                   onChange={e => setDeparture(e.target.value)} required /></label>
          <label className="field">Load weight (lb)
            <input type="number" min="0" max="100000" value={load}
                   onChange={e => setLoad(e.target.value)} required /></label>
          <label className="field">Weather checkpoint spacing
            <select value={spacing} onChange={e => setSpacing(e.target.value)}>
              <option value={10}>Every 10 miles</option>
              <option value={25}>Every 25 miles</option>
              <option value={50}>Every 50 miles</option>
            </select></label>
          <button disabled={loading}>{loading ? 'Planning…' : 'Plan routes'}</button>
          {error && <p className="error">{error}</p>}
        </form>

        {data && <>
          <p className="reason">⭐ {data.recommendation_reason}</p>
          {data.routes.map(route => (
            <article key={route.id}
              className={`card ${route.id === selected ? 'active' : ''}`}
              onClick={() => setSelected(route.id)}>
              <h3><span className="dot" style={{ background: ROUTE_COLORS[route.id] }} />
                Route {route.id + 1} {route.recommended && '⭐ Recommended'}</h3>
              <p>{route.distance_miles} mi · {fmtDur(route.duration_s)} ·
                 ETA {new Date(route.eta).toLocaleString()}</p>
              <p>Worst: <b style={{ color: RISK_COLORS[RISK_NAMES.indexOf(route.summary.worst_level)] }}>
                {route.summary.worst_level}</b> · avg risk {route.summary.avg_risk_score}</p>
              <div className="bar">{RISK_NAMES.map((name, i) => {
                const mi = route.summary.miles_by_risk[name]
                return mi > 0 && <span key={name} title={`${name}: ${mi} mi`}
                  style={{ background: RISK_COLORS[i],
                           width: `${100 * mi / route.distance_miles}%` }} />
              })}</div>
              <small>{RISK_NAMES.filter(n => route.summary.miles_by_risk[n] > 0)
                .map(n => `${n} ${route.summary.miles_by_risk[n]}mi`).join(' · ')}</small>
            </article>))}
          <label className="field">Corridor heatmap: departure +{hour}h
            <input type="range" min="0" max="48" value={hour}
                   onChange={e => setHour(Number(e.target.value))} /></label>
          <div className="legend">{RISK_NAMES.map((n, i) =>
            <span key={n}><i style={{ background: RISK_COLORS[i] }} />{n}</span>)}</div>
        </>}
      </aside>
      <main><div id="map" /></main>
    </div>)
}
