import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[1]
FIG = RAIZ / "experimentos" / "img"
SITIO = "http://127.0.0.1:8000"
MOTOR = "http://127.0.0.1:8001"
errores = []


def estado(pag, nombre, extra=""):
    info = pag.evaluate("""() => ({
        modo: state.mode,
        sector: document.querySelector('#sector-id').value,
        fecha: state.dateMode === 'pick' ? document.querySelector('#scenario-date').value : 'datos actuales',
        theta: document.querySelector('#theta').value,
        focos_simulados: (state.focosSimulados || []).length,
        restricciones: {solo_bosque: document.querySelector('#forest-only').checked,
                        evitar_senderos: document.querySelector('#avoid-trails').checked,
                        evitar_clima: document.querySelector('#avoid-weather').checked,
                        evitar_aves: document.querySelector('#avoid-birds').checked},
        tecnicas_visibles: [...state.visiblePlans],
        capas_encendidas: Object.entries(layers).filter(([k, l]) => map.hasLayer(l.group)).map(([k, l]) => l.name),
        zoom: map.getZoom(), centro: map.getCenter()
    })""")
    texto = "\n".join(f"{k}: {v}" for k, v in info.items())
    (FIG / f"{nombre}.txt").write_text(texto + ("\n" + extra if extra else "") + "\n", encoding="utf-8")


def capas(pag, encender=(), apagar=()):
    pag.evaluate("""([on, off]) => {
        for (const k of on) { layers[k].on = true; layers[k].group.addTo(map); }
        for (const k of off) { layers[k].on = false; map.removeLayer(layers[k].group); }
        document.querySelectorAll('#layer-list input').forEach(i => i.checked = layers[i.dataset.layer].on);
    }""", [list(encender), list(apagar)])


def esperar_mapa(pag, ms=2500):
    pag.wait_for_load_state("networkidle")
    pag.wait_for_timeout(ms)


def abrir(nav):
    pag = nav.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=2, color_scheme="light")
    pag.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
    pag.on("pageerror", lambda e: errores.append(str(e)))
    pag.goto(SITIO, wait_until="networkidle")
    pag.wait_for_function("document.querySelector('#sector-id').options.length > 0", timeout=60000)
    return pag


def caso_ejemplo(pag):
    pag.click("#example-button")
    pag.wait_for_selector("#plan-list li", timeout=180000)
    pag.wait_for_function("!document.querySelector('#plan-button').disabled", timeout=180000)
    esperar_mapa(pag)


def captura_bloqueo(nav):
    import csv

    filas = list(csv.DictReader(open(RAIZ / "experimentos" / "resultados" / "E1_bloqueos_por_base.csv", encoding="utf-8")))
    sector = max(filas, key=lambda f: int(f["bloqueadas_linea_de_vista"]))["sector"]
    pag = abrir(nav)
    pag.select_option("#sector-id", sector)
    pag.click("#plan-button")
    pag.wait_for_selector("#plan-list li", timeout=180000)
    pag.wait_for_function("!document.querySelector('#plan-button').disabled", timeout=180000)
    esperar_mapa(pag)
    capas(pag, encender=("blocked", "radius", "bases"), apagar=("trails", "birds", "edges", "weather", "sectors", "routes"))
    bloqueo = pag.evaluate("""() => {
        const ls = layers.blocked.group.getLayers();
        if (!ls.length) return null;
        map.fitBounds(L.featureGroup([...ls, ...layers.radius.group.getLayers()]).getBounds().pad(0.05));
        ls[0].openPopup(ls[0].getBounds().getCenter());
        return state.plan.capas.aristas_bloqueadas.length;
    }""")
    pag.wait_for_timeout(1500)
    pag.locator("#map").screenshot(path=str(FIG / "fig_bloqueo.png"))
    estado(pag, "fig_bloqueo", f"Sector {sector}: {bloqueo} tramos bloqueados desde su base (rojo discontinuo); popup de uno de ellos.")
    pag.close()


FIG4_ANCHO, FIG4_ALTO, FIG4_ESCALA = 1050, 900, 1.0

SIDEBAR_EN = """() => {
    const textos = {
        'Vuelos de monitoreo de fauna · Parque Pumalín': 'Wildlife monitoring flights · Pumalín Park',
        'Planificar': 'Plan', 'Campañas': 'Campaigns', 'Mapa': 'Map',
        '¿Qué quieres monitorear?': 'What do you want to monitor?',
        'Un sector': 'A sector', 'Una especie': 'A species', 'Cámaras': 'Cameras', 'Todo el parque': 'Whole park',
        '¿Con qué datos?': 'Which data?', 'Datos actuales': 'Current data', 'Otra fecha': 'Another date',
        'Opciones': 'Options', '(opcional)': '(optional)', 'Base del operador': 'Operator base',
        'Más corto': 'Shorter', 'Más seguro': 'Safer', 'equilibrado': 'balanced',
        'Volar solo sobre bosque': 'Fly over forest only', 'Evitar senderos con visitantes': 'Avoid trails with visitors',
        'Evitar mal clima': 'Avoid bad weather', 'Evitar zonas con aves': 'Avoid bird areas',
        'No visitar estas cámaras': 'Skip these cameras', 'Amenaza simulada': 'Simulated threat', 'Quitar': 'Remove',
        'Toca un tramo en el mapa y elige «Simular amenaza».': 'Tap a leg on the map and choose “Simulate threat”.',
        'Probabilidad': 'Probability', 'Planificar vuelos': 'Plan flights', 'Ver el caso de ejemplo': 'See the example case',
    };
    const especies = {'perro doméstico': 'domestic dog', 'güiña': 'kodkod', 'pudú': 'southern pudu', 'puma': 'puma',
        'zorro culpeo': 'culpeo fox', 'liebre europea': 'European hare', 'vaca': 'cattle', 'quique': 'lesser grison',
        'visón americano': 'American mink'};
    const sp = (x) => { const m = x.match(/^(.*?)\\s*(\\(\\w+\\))?$/); return (especies[m[1]] || m[1]) + (m[2] ? ' ' + m[2] : ''); };
    const panel = document.querySelector('#panel');
    const w = document.createTreeWalker(panel, NodeFilter.SHOW_TEXT);
    const nodos = [];
    while (w.nextNode()) nodos.push(w.currentNode);
    for (const n of nodos) {
        const t = n.textContent.trim();
        if (textos[t]) n.textContent = n.textContent.replace(t, textos[t]);
    }
    for (const o of document.querySelectorAll('#sector-id option')) {
        const s = state.sectors.find((x) => String(x.id) === o.value);
        o.textContent = `Sector ${s.id} · priority ${Math.round(s.prioridad)} % · ${s.n_camaras} camera${s.n_camaras > 1 ? 's' : ''}${s.base ? '' : ' · no base'}`;
    }
    const s = state.sectors.find((x) => String(x.id) === document.querySelector('#sector-id').value);
    const d = s.descripcion;
    document.querySelector('#sector-info').innerHTML =
        (d.predominan.length ? `Most recorded: <b>${d.predominan.map(sp).join(', ')}</b><br>` : '') +
        (d.objetivo.length ? `Target: ${d.objetivo.map((x) => `<span class="tag ${/\\(VU\\)/.test(x) ? 'vu' : 'nt'}">${sp(x)}</span>`).join('')}<br>` : '') +
        (d.exoticas.length ? `Pressure: ${d.exoticas.map((x) => `<span class="tag exotic">${sp(x)}</span>`).join('')}<br>` : '') +
        `<span class="hint">Camera${s.camaras.length > 1 ? 's' : ''}: ${s.camaras.map(cameraName).join(', ')}</span>`;
    for (const o of document.querySelectorAll('#base-id option')) {
        o.textContent = o.textContent.replace('Automática (la más cercana a las cámaras)', 'Automatic (closest to the cameras)')
            .replace(/^Junto a la cámara /, 'Next to camera ').replace(/^Entre Camara (\\S+) y Camara (\\S+)$/, 'Between cameras $1 and $2');
    }
    const nCam = state.data.nodes.features.filter((f) => f.properties.is_camera).length;
    document.querySelector('#plan-status').textContent = `${state.sectors.length} sectors and ${nCam} cameras. Choose what to monitor and press “Plan flights”.`;
    document.documentElement.lang = 'en';
    return null;
}"""

ESTILO_FIG4 = """([mitad, escala]) => {
    const px = (v) => v / escala;
    const R = px(16), RC = px(6.5);
    map.options.zoomSnap = 0.1;
    for (const k of ['trails', 'birds', 'fires', 'edges', 'weather', 'routes', 'bases', 'radius', 'blocks', 'blocked', 'threat', 'failures']) {
        layers[k].on = false; map.removeLayer(layers[k].group);
    }
    const st = document.createElement('style');
    st.textContent = `.etiqueta-sector{background:rgba(255,255,255,.9);border:0;box-shadow:none;font:700 ${px(21)}px/1.15 Outfit,sans-serif;padding:0 ${px(4)}px;color:#1f2a24;border-radius:${px(4)}px}
        .etiqueta-sector:before{display:none}
        .leyenda-fig4{background:rgba(255,255,255,.88);border-radius:${px(8)}px;padding:${px(14)}px ${px(18)}px;font:400 ${px(34)}px/1.25 Outfit,sans-serif;color:#1f2a24;box-shadow:0 0 0 ${px(1.5)}px rgba(31,42,36,.35)}
        .leyenda-fig4 b{font-weight:600}
        .leyenda-fig4 .barra{height:${px(26)}px;width:${px(300)}px;margin:${px(6)}px 0 ${px(2)}px;border:${px(1.5)}px solid #111;background:linear-gradient(90deg, rgb(243,227,176), rgb(182,58,43))}
        .leyenda-fig4 .extremos{display:flex;justify-content:space-between;width:${px(300)}px}
        .leyenda-fig4 .fila{display:flex;align-items:center;gap:${px(12)}px;margin-top:${px(14)}px}
        .leyenda-fig4 .cam{width:${px(13)}px;height:${px(13)}px;border-radius:50%;background:#00e5ff;border:${px(1.5)}px solid #000;flex:none}
        .leyenda-fig4 .escala{height:${px(12)}px;border:${px(2)}px solid #111;border-top:0;flex:none}`;
    document.head.appendChild(st);
    const centro = (s) => state.sectorShapes.get(String(s.id)).getBounds().getCenter();
    const orden = [...state.sectors].sort((a, b) => centro(b).lat - centro(a).lat);
    const mitadN = Math.ceil(orden.length / 2);
    const norte = orden.slice(0, mitadN), sur = orden.slice(mitadN);
    const grupo = mitad === 'norte' ? norte : sur;
    const ids = new Set(grupo.map((s) => String(s.id)));
    const camsGrupo = new Set(grupo.flatMap((s) => s.camaras));
    for (const s of state.sectors) {
        const sh = state.sectorShapes.get(String(s.id));
        if (ids.has(String(s.id))) sh.setStyle({color: '#111', weight: px(2), fillColor: priorityColor(s.prioridad), fillOpacity: 0.5});
        else sh.setStyle({opacity: 0, fillOpacity: 0});
    }
    const bounds = L.latLngBounds(grupo.map((s) => state.sectorShapes.get(String(s.id)).getBounds()));
    state.cameraMarkers.forEach((m, id) => { if (camsGrupo.has(id)) bounds.extend(m.getLatLng()); });
    let derecha = px(70);
    if (mitad === 'sur') {
        const Ley = L.Control.extend({onAdd: () => {
            const div = L.DomUtil.create('div', 'leyenda-fig4');
            div.innerHTML = `<b>Sector priority</b><div class="barra"></div><div class="extremos"><span>low</span><span>high</span></div>
                <div class="fila"><span class="cam"></span><span>Camera trap</span></div>
                <div class="fila"><span class="escala" id="escala-fig4"></span><span id="escala-txt"></span></div>`;
            return div;
        }});
        window._leyenda = new Ley({position: 'topright'}).addTo(map);
        derecha = window._leyenda.getContainer().offsetWidth + px(50);
    }
    map.fitBounds(bounds, {paddingTopLeft: [px(70), px(75)], paddingBottomRight: [derecha, px(55)], animate: false});
    const H = map.getSize().y;
    const g = L.layerGroup().addTo(map);
    const cajas = [];
    const mapaRect = document.querySelector('#map').getBoundingClientRect();
    for (const sel of ['.leaflet-control-zoom', '.leaflet-control-layers', '.leaflet-control-attribution', '.leyenda-fig4']) {
        const el = document.querySelector(sel);
        if (!el) continue;
        const r = el.getBoundingClientRect();
        cajas.push({x0: r.left - mapaRect.left - px(4), y0: r.top - mapaRect.top - px(4), x1: r.right - mapaRect.left + px(4), y1: r.bottom - mapaRect.top + px(4)});
    }
    const pts = grupo.map((s) => ({s, p: map.latLngToContainerPoint(centro(s))}));
    for (const {p} of pts) cajas.push({x0: p.x - R, y0: p.y - R, x1: p.x + R, y1: p.y + R});
    state.cameraMarkers.forEach((m, id) => { if (!camsGrupo.has(id)) return; const p = map.latLngToContainerPoint(m.getLatLng()); cajas.push({x0: p.x - RC, y0: p.y - RC, x1: p.x + RC, y1: p.y + RC}); });
    const medidor = document.createElement('span');
    medidor.className = 'leaflet-tooltip etiqueta-sector';
    medidor.style.cssText = 'position:absolute;visibility:hidden';
    document.body.appendChild(medidor);
    const choque = (a, b) => Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0)) * Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
    const W = map.getSize().x, gap = px(3);
    for (const {s, p} of pts) {
        medidor.textContent = String(s.id);
        const w = medidor.offsetWidth, h = medidor.offsetHeight;
        const opciones = {
            right: {x0: p.x + R + gap, y0: p.y - h / 2}, left: {x0: p.x - R - gap - w, y0: p.y - h / 2},
            top: {x0: p.x - w / 2, y0: p.y - R - gap - h}, bottom: {x0: p.x - w / 2, y0: p.y + R + gap},
        };
        let mejor = null;
        for (const [dir, o] of Object.entries(opciones)) {
            const c = {x0: o.x0, y0: o.y0, x1: o.x0 + w, y1: o.y0 + h};
            let pena = cajas.reduce((acc, b) => acc + choque(c, b), 0);
            if (c.x0 < 0 || c.x1 > W || c.y0 < 0 || c.y1 > H) pena += 1e5;
            if (!mejor || pena < mejor.pena - 1e-6) mejor = {dir, c, pena};
        }
        cajas.push(mejor.c);
        const off = {right: [R + gap, 0], left: [-(R + gap), 0], top: [0, -(R + gap)], bottom: [0, R + gap]}[mejor.dir];
        L.circleMarker(centro(s), {radius: R + px(2), color: '#fff', weight: px(2.5), fill: false, opacity: 0.95}).addTo(g);
        L.circleMarker(centro(s), {radius: R, color: '#111', weight: px(2), fillColor: priorityColor(s.prioridad), fillOpacity: 0.6})
          .bindTooltip(String(s.id), {permanent: true, direction: mejor.dir, offset: off, className: 'etiqueta-sector'}).addTo(g);
    }
    medidor.remove();
    window._fig4 = g;
    map.removeLayer(layers.cameras.group);
    state.cameraMarkers.forEach((m, id) => m.setStyle(camsGrupo.has(id)
        ? {radius: RC, color: '#000', weight: px(1.5), fillColor: '#00e5ff', fillOpacity: 1, opacity: 1}
        : {opacity: 0, fillOpacity: 0}));
    state.cameraMarkers.forEach((m) => m.unbindTooltip());
    layers.cameras.group.addTo(map);
    if (mitad === 'sur') {
        const y = map.getSize().y / 2;
        const mPorPx = map.distance(map.containerPointToLatLng([0, y]), map.containerPointToLatLng([100, y])) / 100;
        const km = [1, 2, 5, 10, 20, 50].filter((k) => k * 1000 / mPorPx <= px(300)).pop();
        document.querySelector('#escala-fig4').style.width = `${km * 1000 / mPorPx}px`;
        document.querySelector('#escala-txt').textContent = `${km} km`;
    }
    return null;
}"""

VISIBLES_FIG4 = """() => {
    const b = map.getBounds();
    return state.sectors.filter((s) => state.sectorShapes.get(String(s.id)).options.opacity !== 0 && b.contains(state.sectorShapes.get(String(s.id)).getBounds().getCenter())).map((s) => s.id).sort((a, b) => a - b);
}"""


def captura_fig4(nav):
    from PIL import Image

    rangos = {}
    for mitad in ("norte", "sur"):
        destino = FIG / f"fig_sectores_{mitad}.png"
        pag = nav.new_page(viewport={"width": round(FIG4_ANCHO / FIG4_ESCALA), "height": round(FIG4_ALTO / FIG4_ESCALA)},
                           device_scale_factor=FIG4_ESCALA, color_scheme="light", locale="en-US")
        pag.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
        pag.on("pageerror", lambda e: errores.append(str(e)))
        pag.goto(SITIO, wait_until="networkidle")
        pag.wait_for_function("document.querySelector('#sector-id').options.length > 0", timeout=60000)
        if mitad == "norte":
            pag.evaluate("""() => {
                const sel = document.querySelector('#sector-id');
                sel.size = 6;
                document.querySelector('#options').open = true;
                return null;
            }""")
            pag.evaluate(SIDEBAR_EN)
        else:
            pag.evaluate("void (document.querySelector('#panel').style.display = 'none')")
        pag.evaluate("void map.invalidateSize()")
        pag.evaluate(ESTILO_FIG4, [mitad, FIG4_ESCALA])
        esperar_mapa(pag, 3500)
        pag.screenshot(path=str(destino))
        rangos[mitad] = pag.evaluate(VISIBLES_FIG4)
        estado(pag, f"fig_sectores_{mitad}", f"Mitad {mitad} del parque. Sectores visibles: {rangos[mitad]}.")
        pag.close()
        with Image.open(destino) as im:
            im.load()
            (im if im.size == (FIG4_ANCHO, FIG4_ALTO) else im.resize((FIG4_ANCHO, FIG4_ALTO), Image.LANCZOS)).save(destino, dpi=(300, 300))
    print("Fig. 4:", {k: (min(v), max(v), len(v)) for k, v in rangos.items()}, rangos)
    return rangos


FIG5_ANCHO, FIG5_ALTO_MAX = 1050, 1000

ESTILO_FIG5 = """([ancho, altoMax]) => {
    const FS = 34, SEP = 5, GROSOR = 3.5;
    const TEC = [
        {k: 'dijkstra_distancia', t: 'T1', nombre: 'T1 Dijkstra (dist.)', color: '#000000', dash: null},
        {k: 'milp', t: 'T2', nombre: 'T2 Gurobi (MILP)', color: '#1f77b4', dash: '14 7'},
        {k: 'dijkstra_ponderado', t: 'T3', nombre: 'T3 Dijkstra (wtd.)', color: '#ff7f0e', dash: '0.1 7.5'},
        {k: 'aco', t: 'T4', nombre: 'T4 ACO', color: '#7b3294', dash: '12 5 2.5 5'},
    ];
    const ORDEN_SLOT = ['dijkstra_distancia', 'dijkstra_ponderado', 'milp', 'aco'];
    const plan = state.plan;
    const planDe = (k) => plan.planes.find((p) => p.tecnica === k);
    const firma = (p) => JSON.stringify(p.vuelos.map((v) => v.aristas.join(',')).sort());
    for (const a of TEC) {
        const p = planDe(a.k);
        a.R = p.R; a.min = p.tiempo_s / 60; a.km = p.distancia_m / 1000;
        const previo = TEC.find((b) => b !== a && TEC.indexOf(b) < TEC.indexOf(a) && firma(planDe(b.k)) === firma(p));
        a.igualA = previo ? previo.t : null;
        a.mejor = plan.mas_resiliente === a.k;
    }
    const fmt = (x, d) => x.toFixed(d);

    for (const l of Object.values(layers)) { l.on = false; map.removeLayer(l.group); }
    document.querySelector('#panel').style.display = 'none';
    document.body.style.display = 'block';
    document.body.style.background = '#fff';
    const mapa = document.querySelector('#map');
    mapa.style.width = `${ancho}px`;
    mapa.style.background = '#fff';

    const st = document.createElement('style');
    st.textContent = `
      .ley5{width:${ancho}px;box-sizing:border-box;background:#fff;padding:14px 22px 16px;font:400 ${FS}px/1.22 Outfit,sans-serif;color:#1f2a24;border-top:2px solid #d9d4c7}
      .ley5 .tec{display:grid;grid-template-columns:78px max-content 1fr;column-gap:14px;row-gap:2px;align-items:center}
      .ley5 .val{white-space:nowrap;font-variant-numeric:tabular-nums}
      .ley5 .nom{white-space:nowrap}
      .ley5 .nota{font-size:${FS}px;color:#4a5a50}
      .ley5 .sim{display:flex;flex-wrap:wrap;column-gap:26px;row-gap:4px;margin-top:10px;padding-top:10px;border-top:1px solid #e3ded2}
      .ley5 .sim span{display:inline-flex;align-items:center;gap:10px;white-space:nowrap}
      .leaflet-tile-pane{filter:grayscale(0.45) opacity(0.7)}`;
    document.head.appendChild(st);

    const muestra = (a) => `<svg width="78" height="24"><line x1="3" y1="12" x2="75" y2="12" stroke="${a.color}" stroke-width="${GROSOR + 0.5}" ${a.dash ? `stroke-dasharray="${a.dash}"` : ''} stroke-linecap="round"/></svg>`;
    const ley = document.createElement('div');
    ley.className = 'ley5';
    ley.innerHTML = `<div class="tec">${TEC.map((a) => `${muestra(a)}<span class="nom">${a.nombre}${a.mejor ? ' ★' : ''}${a.igualA ? ` <span class="nota">(same route as ${a.igualA})</span>` : ''}</span>
        <span class="val">R = ${fmt(a.R, 3)} · ${fmt(a.min, 1)} min · ${fmt(a.km, 1)} km</span>`).join('')}</div>
      <div class="sim">
        <span><svg width="30" height="30"><circle cx="15" cy="15" r="10" fill="#fff" stroke="#000" stroke-width="3"/></svg>Base</span>
        <span><svg width="56" height="20"><line x1="2" y1="10" x2="54" y2="10" stroke="#555" stroke-width="3" stroke-dasharray="9 6"/></svg>1,500 m radius</span>
        <span><svg width="30" height="30"><rect x="3" y="3" width="24" height="24" fill="rgba(255,255,255,.55)" stroke="#333" stroke-width="2.5"/><circle cx="15" cy="15" r="3.5" fill="#333"/></svg>Sampling block</span>
        <span><svg width="40" height="40"><circle cx="20" cy="20" r="17" fill="rgba(214,39,40,.12)" stroke="#d62728" stroke-width="2" stroke-dasharray="5 4"/><circle cx="20" cy="20" r="7.5" fill="#d62728" stroke="#fff" stroke-width="2"/></svg>Simulated hotspot</span>
      </div>`;
    mapa.after(ley);
    const desborde = ley.scrollWidth > ancho + 1;
    const altoMapa = Math.min(700, altoMax - ley.offsetHeight);
    mapa.style.height = `${altoMapa}px`;
    map.invalidateSize();

    const base = L.latLng(plan.capas.bases[0].lat, plan.capas.bases[0].lon);
    const foco = state.focosSimulados[0];
    const focoLL = L.latLng(foco.lat, foco.lon);
    const R_FOCO = 1000;
    map.options.zoomSnap = 0.05;
    const caja = L.latLngBounds([base, focoLL]);
    for (const pl of plan.planes) for (const v of pl.vuelos) for (const aid of v.aristas) {
        const g = state.edgesById.get(aid).geometry;
        for (const [lon, lat] of (g.type === 'LineString' ? g.coordinates : g.coordinates.flat())) caja.extend([lat, lon]);
    }
    for (const f of plan.capas.bloques.features) for (const [lon, lat] of f.geometry.coordinates[0]) caja.extend([lat, lon]);
    map.stop();
    map.fitBounds(caja, {padding: [40, 40], animate: false});
    window._fig5dibujar = () => {
    map.stop();
    map.invalidateSize();
    map.fitBounds(caja, {padding: [40, 40], animate: false});
    const pt = (ll) => map.latLngToContainerPoint(ll);
    const radioPx = (ll, m) => { const b = ll.toBounds(2 * m); return Math.abs(pt(L.latLng(ll.lat, b.getEast())).x - pt(ll).x); };
    const NS = 'http://www.w3.org/2000/svg';
    const capa = document.createElement('div');
    capa.style.cssText = 'position:absolute;inset:0;z-index:450;pointer-events:none';
    mapa.appendChild(capa);
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('width', mapa.clientWidth); svg.setAttribute('height', mapa.clientHeight);
    capa.appendChild(svg);
    const el = (tag, at) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(at)) e.setAttribute(k, v); svg.appendChild(e); return e; };

    const pf = pt(focoLL), pb = pt(base);
    el('circle', {cx: pf.x, cy: pf.y, r: radioPx(focoLL, R_FOCO), fill: 'rgba(214,39,40,.10)', stroke: '#d62728', 'stroke-width': 2, 'stroke-dasharray': '6 5'});
    el('circle', {cx: pb.x, cy: pb.y, r: radioPx(base, plan.capas.radio_m), fill: 'none', stroke: '#555', 'stroke-width': 2.5, 'stroke-dasharray': '10 7'});
    for (const f of plan.capas.bloques.features) {
        const anillo = f.geometry.coordinates[0].map(([lon, lat]) => pt(L.latLng(lat, lon)));
        el('polygon', {points: anillo.map((p) => `${p.x},${p.y}`).join(' '), fill: 'rgba(255,255,255,.55)', stroke: '#333', 'stroke-width': 2.5});
    }

    const coordsDe = (f) => {
        const g = f.geometry;
        const cs = g.type === 'LineString' ? g.coordinates : g.coordinates.flat();
        return cs.map(([lon, lat]) => pt(L.latLng(lat, lon)));
    };
    const nodoLL = (id) => id === plan.capas.bases[0].id ? base : (() => { const n = state.nodesById.get(id); return L.latLng(n.lat, n.lon); })();
    const usos = {};
    const trayectos = [];
    for (const a of TEC) {
        for (const v of planDe(a.k).vuelos) {
            const piezas = [];
            v.aristas.forEach((aid, i) => {
                const f = state.edgesById.get(aid);
                const pts = coordsDe(f);
                const desde = pt(nodoLL(v.nodos[i]));
                const inv = Math.hypot(pts[0].x - desde.x, pts[0].y - desde.y) > Math.hypot(pts[pts.length - 1].x - desde.x, pts[pts.length - 1].y - desde.y);
                piezas.push({aid, pts, inv});
                ((usos[aid] ||= {})[a.k] ||= new Set()).add(inv ? 'b' : 'f');
            });
            trayectos.push({a, v, piezas});
        }
    }
    const offsetDe = (aid, k) => {
        const ks = ORDEN_SLOT.filter((x) => usos[aid][x]);
        if (ks.length < 2) return 0;
        return (ks.indexOf(k) - (ks.length - 1) / 2) * SEP;
    };
    const desplazar = (pts, d) => {
        if (!d) return pts.map((p) => ({x: p.x, y: p.y}));
        return pts.map((p, i) => {
            const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)];
            const dx = b.x - a.x, dy = b.y - a.y, n = Math.hypot(dx, dy) || 1;
            return {x: p.x - dy / n * d, y: p.y + dx / n * d};
        });
    };
    const flechas = [];
    const dibujados = new Set();
    for (const tr of [...trayectos].sort((x, y) => ORDEN_SLOT.indexOf(x.a.k) - ORDEN_SLOT.indexOf(y.a.k))) {
        const camino = [];
        for (const pz of tr.piezas) {
            const off = desplazar(pz.pts, offsetDe(pz.aid, tr.a.k));
            const orientado = pz.inv ? [...off].reverse() : off;
            camino.push(...orientado);
            const clave = `${tr.a.k}|${pz.aid}|${pz.inv}`;
            if (!dibujados.has(clave)) { dibujados.add(clave); flechas.push({a: tr.a, pts: orientado, ambos: usos[pz.aid][tr.a.k].size > 1, inv: pz.inv}); }
        }
        el('polyline', {points: camino.map((p) => `${p.x},${p.y}`).join(' '), fill: 'none', stroke: tr.a.color, 'stroke-width': GROSOR,
            'stroke-dasharray': tr.a.dash || 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: 0.95});
    }
    const puntoEn = (pts, frac) => {
        const L0 = []; let tot = 0;
        for (let i = 1; i < pts.length; i++) { const s = Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y); L0.push(s); tot += s; }
        let obj = tot * frac;
        for (let i = 1; i < pts.length; i++) {
            if (obj <= L0[i - 1] || i === pts.length - 1) {
                const t = L0[i - 1] ? obj / L0[i - 1] : 0;
                return {x: pts[i - 1].x + (pts[i].x - pts[i - 1].x) * t, y: pts[i - 1].y + (pts[i].y - pts[i - 1].y) * t,
                        ang: Math.atan2(pts[i].y - pts[i - 1].y, pts[i].x - pts[i - 1].x), tot};
            }
            obj -= L0[i - 1];
        }
    };
    for (const f of flechas) {
        const tot = puntoEn(f.pts, 0.5).tot;
        if (tot < 40) continue;
        const fr = f.ambos ? (f.inv ? [0.62] : [0.38]) : (tot > 300 ? [0.3, 0.7] : [0.5]);
        for (const x of fr) {
            const q = puntoEn(f.pts, x);
            const L1 = 13, W1 = 6.5;
            const c = Math.cos(q.ang), s = Math.sin(q.ang);
            const tip = {x: q.x + c * L1 / 2, y: q.y + s * L1 / 2};
            const b1 = {x: q.x - c * L1 / 2 - s * W1, y: q.y - s * L1 / 2 + c * W1};
            const b2 = {x: q.x - c * L1 / 2 + s * W1, y: q.y - s * L1 / 2 - c * W1};
            el('polygon', {points: `${tip.x},${tip.y} ${b1.x},${b1.y} ${b2.x},${b2.y}`, fill: f.a.color, stroke: '#fff', 'stroke-width': 1.2, 'stroke-linejoin': 'round'});
        }
    }
    el('circle', {cx: pb.x, cy: pb.y, r: 11, fill: '#fff', stroke: '#000', 'stroke-width': 3.5});
    el('circle', {cx: pf.x, cy: pf.y, r: 9, fill: '#d62728', stroke: '#fff', 'stroke-width': 2.5});
    const muestras = [];
    for (const tr of trayectos) for (const pz of tr.piezas) {
        const ps = desplazar(pz.pts, offsetDe(pz.aid, tr.a.k));
        for (let i = 1; i < ps.length; i++) {
            const n = Math.max(1, Math.ceil(Math.hypot(ps[i].x - ps[i - 1].x, ps[i].y - ps[i - 1].y) / 3));
            for (let j = 0; j <= n; j++) muestras.push({x: ps[i - 1].x + (ps[i].x - ps[i - 1].x) * j / n, y: ps[i - 1].y + (ps[i].y - ps[i - 1].y) * j / n});
        }
    }
    const ocupadas = [];
    for (const sel of ['.leaflet-control-zoom', '.leaflet-control-layers', '.leaflet-control-attribution']) {
        const r = document.querySelector(sel).getBoundingClientRect(), m = mapa.getBoundingClientRect();
        ocupadas.push({x0: r.left - m.left - 6, y0: r.top - m.top - 6, x1: r.right - m.left + 6, y1: r.bottom - m.top + 6});
    }
    ocupadas.push({x0: pb.x - 16, y0: pb.y - 16, x1: pb.x + 16, y1: pb.y + 16}, {x0: pf.x - 14, y0: pf.y - 14, x1: pf.x + 14, y1: pf.y + 14});
    const Wm = mapa.clientWidth, Hm = mapa.clientHeight;
    const camaras = [];
    for (const f of plan.capas.bloques.features) {
        const cam = state.nodesById.get(f.properties.camara_id);
        const pc = pt(L.latLng(cam.lat, cam.lon));
        el('circle', {cx: pc.x, cy: pc.y, r: 4.5, fill: '#333'});
        const anillo = f.geometry.coordinates[0].map(([lon, lat]) => pt(L.latLng(lat, lon)));
        const bx0 = Math.min(...anillo.map((p) => p.x)), bx1 = Math.max(...anillo.map((p) => p.x));
        const by0 = Math.min(...anillo.map((p) => p.y)), by1 = Math.max(...anillo.map((p) => p.y));
        ocupadas.push({x0: bx0, y0: by0, x1: bx1, y1: by1});
        camaras.push({nombre: cameraName(f.properties.camara_id), bx0, bx1, by0, by1});
    }
    const medir = el('text', {x: -999, y: -999, 'font-family': 'Outfit, sans-serif', 'font-size': FS, 'font-weight': 600});
    const posiciones = [];
    for (const c of camaras) {
        medir.textContent = c.nombre;
        const w = medir.getBBox().width, h = FS * 0.78;
        const cx = (c.bx0 + c.bx1) / 2, cy = (c.by0 + c.by1) / 2;
        let mejor = null;
        for (const g of [8, 30, 55]) {
            const cands = [
                [c.bx0 - g - w, cy - h / 2], [c.bx1 + g, cy - h / 2], [cx - w / 2, c.by0 - g - h], [cx - w / 2, c.by1 + g],
                [c.bx0 - g - w, c.by0 - g - h], [c.bx1 + g, c.by0 - g - h], [c.bx0 - g - w, c.by1 + g], [c.bx1 + g, c.by1 + g],
            ];
            for (const [x, y] of cands) {
                const r = {x0: x - 4, y0: y - 4, x1: x + w + 4, y1: y + h + 4};
                let pena = muestras.filter((p) => p.x > r.x0 && p.x < r.x1 && p.y > r.y0 && p.y < r.y1).length * 300 + g * 2;
                for (const o of [...ocupadas, ...posiciones]) pena += Math.max(0, Math.min(r.x1, o.x1) - Math.max(r.x0, o.x0)) * Math.max(0, Math.min(r.y1, o.y1) - Math.max(r.y0, o.y0));
                if (r.x0 < 0 || r.y0 < 0 || r.x1 > Wm || r.y1 > Hm) pena += 1e6;
                if (!mejor || pena < mejor.pena) mejor = {x, y, r, pena, g, w, h};
            }
        }
        posiciones.push(mejor.r);
        if (mejor.g > 8) {
            const lx = Math.min(Math.max(cx, mejor.r.x0 + 4), mejor.r.x1 - 4), ly = Math.min(Math.max(cy, mejor.r.y0 + 4), mejor.r.y1 - 4);
            const ex = Math.min(Math.max(lx, c.bx0), c.bx1), ey = Math.min(Math.max(ly, c.by0), c.by1);
            el('line', {x1: lx, y1: ly, x2: ex, y2: ey, stroke: '#1f2a24', 'stroke-width': 1.5});
        }
        el('text', {x: mejor.x, y: mejor.y + h, 'font-family': 'Outfit, sans-serif', 'font-size': FS, 'font-weight': 600, fill: '#1f2a24',
            stroke: '#fff', 'stroke-width': 7, 'stroke-linejoin': 'round', 'paint-order': 'stroke'}).textContent = c.nombre;
    }
    medir.remove();
    return {zoom: map.getZoom(), centro: map.getCenter()};
    };
    window._fig5 = {altoMapa, legendH: ley.offsetHeight};
    return {altoMapa, legendH: ley.offsetHeight, desborde, legendW: ley.scrollWidth, TEC: TEC.map((a) => ({t: a.t, R: a.R, min: a.min, km: a.km, igualA: a.igualA, mejor: a.mejor}))};
}"""


def captura_fig5(nav):
    destino = FIG / "fig_caso.png"
    pag = nav.new_page(viewport={"width": FIG5_ANCHO, "height": FIG5_ALTO_MAX}, device_scale_factor=1, color_scheme="light", locale="en-US")
    pag.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
    pag.on("pageerror", lambda e: errores.append(str(e)))
    pag.goto(SITIO, wait_until="networkidle")
    pag.wait_for_function("document.querySelector('#sector-id').options.length > 0", timeout=60000)
    caso_ejemplo(pag)
    info = pag.evaluate(ESTILO_FIG5, [FIG5_ANCHO, FIG5_ALTO_MAX])
    pag.wait_for_timeout(2500)
    dibujo = pag.evaluate("window._fig5dibujar()")
    esperar_mapa(pag, 3000)
    final = pag.evaluate("({zoom: map.getZoom(), centro: map.getCenter()})")
    if abs(final["zoom"] - dibujo["zoom"]) > 1e-9:
        errores.append(f"Fig. 5: el zoom cambió después de dibujar ({dibujo['zoom']} -> {final['zoom']})")
    alto = info["altoMapa"] + info["legendH"]
    pag.screenshot(path=str(destino), clip={"x": 0, "y": 0, "width": FIG5_ANCHO, "height": alto})
    from PIL import Image

    with Image.open(destino) as im:
        im.load()
        im.save(destino, dpi=(300, 300))
    filas = [f"{x['t']}: R = {x['R']:.3f} · {x['min']:.1f} min · {x['km']:.1f} km" + (" ★" if x["mejor"] else "")
             + (f" (same route as {x['igualA']})" if x["igualA"] else "") for x in info["TEC"]]
    estado(pag, "fig_caso", f"Un solo mapa con las 4 técnicas; leyenda debajo. Zoom {final['zoom']}. "
                            f"Mapa {info['altoMapa']} px + leyenda {info['legendH']} px.\n" + "\n".join(filas))
    pag.close()
    print("Fig. 5:", FIG5_ANCHO, "x", alto, "|", "; ".join(filas))
    return info


PANELES_ANCHO, PANELES_ALTO, PANELES_SUPER = 1050, 875, 1.75
PANELES_TEC = [
    ("dijkstra_distancia", "T1", {"color": "#7d8590", "dash": "28 16", "cap": "butt", "w": 15, "tonos": True}),
    ("milp", "T2", {"color": "#2f6f9f", "dash": None, "cap": "round", "w": 13, "tonos": True}),
    ("dijkstra_ponderado", "T3", {"color": "#e60000", "dash": "1 25", "cap": "round", "w": 13, "tonos": False}),
    ("aco", "T4", {"color": "#7b3fa0", "dash": "28 15", "cap": "butt", "w": 11, "tonos": True}),
]

PANELES_PREPARAR = """([d, escala]) => {
    for (const [k, l] of Object.entries(layers)) if (k !== 'cameras') { l.on = false; map.removeLayer(l.group); }
    document.querySelectorAll('.leaflet-control-zoom, .leaflet-control-layers').forEach((e) => (e.style.display = 'none'));
    map.stop();
    const todas = L.latLngBounds(Object.values(d.vuelos).flat(3));
    map.fitBounds(todas.pad(0.35), {maxZoom: 15, animate: false});
    window._paneles = L.layerGroup().addTo(map);
    return {zoom: map.getZoom(), centro: map.getCenter()};
}"""

PANELES_DIBUJAR = """([d, tec, est, escala]) => {
    const px = (v) => v / escala;
    const g = window._paneles;
    g.clearLayers();
    L.circle(d.base, {radius: d.radio_op, color: '#2f6f9f', weight: 1.5, dashArray: '6 6', fill: false}).addTo(g);
    for (const b of d.bloques) L.polygon(b, {color: '#2f6f9f', weight: 1, fillColor: '#2f6f9f', fillOpacity: 0.18}).addTo(g);
    L.circle(d.foco, {radius: d.radio_foco, color: '#d62728', weight: px(2), dashArray: '8 6', fill: false, opacity: 0.95}).addTo(g);
    const tono = (hex, k, n) => {
        if (n <= 1) return hex;
        const f = 0.75 + (0.5 * k) / (n - 1);
        const c = [1, 3, 5].map((i) => Math.max(0, Math.min(255, Math.round(parseInt(hex.slice(i, i + 2), 16) * f))));
        return `rgb(${c.join(',')})`;
    };
    const vuelos = d.vuelos[tec];
    vuelos.forEach((v) => L.polyline(v, {color: '#fff', weight: est.w + px(4), opacity: 1, lineCap: 'round', lineJoin: 'round'}).addTo(g));
    vuelos.forEach((v, k) => L.polyline(v, {color: est.tonos ? tono(est.color, k, vuelos.length) : est.color, weight: est.w,
        dashArray: est.dash, lineCap: est.cap, lineJoin: 'round', opacity: 1}).addTo(g));
    L.circleMarker(d.base, {radius: 7, color: '#2f6f9f', weight: 3, fillColor: '#fff', fillOpacity: 1}).addTo(g);
    L.circleMarker(d.foco, {radius: 7, color: '#fff', weight: px(2.5), fillColor: '#d62728', fillOpacity: 1}).addTo(g);
    return {zoom: map.getZoom(), centro: map.getCenter()};
}"""


def datos_paneles_caso():
    import csv

    sys.path.insert(0, str(RAIZ / "Motor"))
    from motor.config import amenazas_cfg, parametros_mision, valor
    from motor.mision import bloques

    leer = lambda *p: json.loads(RAIZ.joinpath(*p).read_text(encoding="utf-8"))
    caso = leer("Motor", "config", "caso_ejemplo.json")
    sector = next(s for s in leer("Motor", "sectores.json")["sectores"] if s["id"] == caso["sector"])
    base = next(b for b in leer("Infraestructura", "bases.json")["bases"] if b["id"] == sector["base"]["id"])
    perfiles = {p["arista_id"]: p for p in leer("Infraestructura", "perfiles_aristas.json")["perfiles"]}
    nodos = {n["id"]: n for n in leer("Infraestructura", "nodosv2.json")["nodos"]}
    enlaces = {e["id"]: e for e in base["enlaces"]}
    m = parametros_mision()
    vuelos = {}
    archivo = RAIZ / "experimentos" / "resultados" / "E4_caso_amenazas.csv"
    for f in csv.DictReader(archivo.open(encoding="utf-8")):
        tec = next(k for k, t, _ in PANELES_TEC if f["tecnica"].startswith(t + " "))
        actual, coords, vistos = base["id"], [], set()
        for a in (int(x) for x in f["tramos"].split()):
            if a in enlaces:
                pts = [[p[1], p[0]] for p in enlaces[a]["puntos"]]
                if actual == base["id"]:
                    actual = enlaces[a]["nodo_id"]
                else:
                    pts, actual = pts[::-1], base["id"]
            else:
                p = perfiles[a]
                pts = [[q[1], q[0]] for q in p["puntos"]]
                if actual == p["source"]:
                    actual = p["target"]
                elif actual == p["target"]:
                    pts, actual = pts[::-1], p["source"]
                else:
                    raise ValueError(f"El tramo {a} no sigue al nodo {actual} en {f['tecnica']} vuelo {f['vuelo']}")
            if a not in vistos:
                coords.append(pts)
                vistos.add(a)
        if actual != base["id"]:
            raise ValueError(f"{f['tecnica']} vuelo {f['vuelo']} no vuelve a la base")
        vuelos.setdefault(tec, []).append(coords)
    bloques_geo = [[[la, lo] for lo, la in bloques.cuadrado(nodos[c]["lon"], nodos[c]["lat"], m)] for c in sector["camaras"]]
    foco = caso["foco_simulado"]
    radio_foco = float(valor(amenazas_cfg()["amenazas"]["firms"]["radio_m"]))
    return {"base": [base["lat"], base["lon"]], "radio_op": 1500, "bloques": bloques_geo, "foco": [foco["lat"], foco["lon"]],
            "radio_foco": radio_foco, "vuelos": vuelos}


def captura_paneles_caso(nav):
    from PIL import Image

    d = datos_paneles_caso()
    pag = nav.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=PANELES_SUPER, color_scheme="light")
    pag.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
    pag.on("pageerror", lambda e: errores.append(str(e)))
    pag.goto(SITIO, wait_until="networkidle")
    pag.wait_for_function("document.querySelector('#sector-id').options.length > 0", timeout=60000)
    escala = PANELES_ANCHO / 1200
    vista = pag.evaluate(PANELES_PREPARAR, [d, escala])
    for k, (tec, t, est) in enumerate(PANELES_TEC, start=1):
        info = pag.evaluate(PANELES_DIBUJAR, [d, tec, est, escala])
        esperar_mapa(pag, 1500)
        destino = FIG / f"fig_caso_t{k}.png"
        pag.locator("#map").screenshot(path=str(destino))
        with Image.open(destino) as im:
            im.load()
            im.resize((PANELES_ANCHO, PANELES_ALTO), Image.LANCZOS).save(destino, dpi=(300, 300))
        (FIG / f"fig_caso_t{k}.txt").write_text(
            f"Técnica {t} ({tec}) del caso de ejemplo, dibujada con los tramos guardados en E4_caso_amenazas.csv (sin volver a ejecutar el caso).\n"
            f"zoom: {info['zoom']}\ncentro: {info['centro']}\nvuelos: {len(d['vuelos'][tec])}\n"
            f"estilo: {est}\nhalo blanco de 2 px; foco simulado con radio de {d['radio_foco']:.0f} m\n", encoding="utf-8")
    pag.close()
    print("Paneles del caso:", vista, PANELES_ANCHO, "x", PANELES_ALTO)
    return vista


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        nav = p.chromium.launch(channel="chrome", headless=True)
        if "--solo-paneles-caso" in sys.argv:
            captura_paneles_caso(nav)
            nav.close()
            return
        if "--solo-fig5" in sys.argv:
            captura_fig5(nav)
            nav.close()
            return
        if "--solo-fig4" in sys.argv:
            captura_fig4(nav)
            nav.close()
            return
        captura_bloqueo(nav)
        if "--solo-bloqueo" in sys.argv:
            nav.close()
            return

        pag = abrir(nav)
        pag.click("#options summary")
        pag.evaluate("document.querySelector('#panel').style.height = 'auto'")
        pag.wait_for_timeout(400)
        pag.locator("#panel").screenshot(path=str(FIG / "fig_formulario.png"))
        estado(pag, "fig_formulario", "Solo el panel, con las opciones desplegadas.")

        capas(pag, apagar=("trails", "birds", "fires", "edges", "weather"))
        pag.evaluate("""() => {
            const g = L.layerGroup().addTo(map);
            for (const s of state.sectors) {
                const c = state.sectorShapes.get(String(s.id)).getBounds().getCenter();
                if (s.base) L.circleMarker([s.base.lat, s.base.lon], {radius: 4, color: '#2f6f9f', weight: 2, fillColor: '#fff', fillOpacity: 1}).addTo(g);
                L.circleMarker(c, {radius: 9, color: '#1f2a24', weight: 1, fillColor: priorityColor(s.prioridad), fillOpacity: 0.95})
                  .bindTooltip(String(s.id), {permanent: true, direction: 'right', offset: [8, 0], className: 'etiqueta-sector'}).addTo(g);
            }
            const st = document.createElement('style');
            st.textContent = '.etiqueta-sector{background:rgba(255,255,255,.85);border:0;box-shadow:none;font:600 12px Outfit,sans-serif;padding:0 3px;color:#1f2a24}.etiqueta-sector:before{display:none}';
            document.head.appendChild(st);
            window._sectores = g;
            const todas = L.featureGroup([...state.sectorShapes.values()]);
            map.fitBounds(todas.getBounds().pad(0.03));
            return null;
        }""")
        esperar_mapa(pag)
        top = pag.evaluate("[...state.sectors].sort((a,b)=>b.prioridad-a.prioridad).find(s=>s.base).id")
        pag.evaluate(f"void state.sectorShapes.get('{top}').openPopup(state.sectorShapes.get('{top}').getBounds().getCenter())")
        pag.wait_for_timeout(800)
        pag.locator("#map").screenshot(path=str(FIG / "fig_sectores.png"))
        estado(pag, "fig_sectores", f"Popup abierto: sector {top} (mayor prioridad con base). Marcadores azules: base de cada sector.")
        pag.evaluate("void map.closePopup()")
        pag.close()
        captura_fig4(nav)

        pag = abrir(nav)
        caso_ejemplo(pag)
        capas(pag, apagar=("trails", "birds", "edges", "weather", "sectors"))
        pag.evaluate("void (window._vista = [map.getCenter(), map.getZoom()])")
        pag.locator("#map").screenshot(path=str(FIG / "fig_caso_rutas.png"))
        estado(pag, "fig_caso_rutas", "Las 4 técnicas superpuestas. Foco simulado en naranjo, base y radio de 1.500 m en azul.")
        pag.locator("#plan-list").screenshot(path=str(FIG / "fig_leyenda.png"))
        leyendas = pag.evaluate("state.plan.planes.map(p => (p.tecnica === state.plan.mas_resiliente ? '★ ' : '') + p.leyenda)")
        (FIG / "fig_leyenda.txt").write_text("\n".join(leyendas) + "\n", encoding="utf-8")
        pag.evaluate("""() => {
            state.visiblePlans = new Set(['dijkstra_distancia', 'milp', 'dijkstra_ponderado', 'aco']);
            document.querySelectorAll('#plan-list input[data-plan]').forEach(i => i.checked = true);
            drawPlan();
            map.setView(window._vista[0], window._vista[1], {animate: false});
            return null;
        }""")
        pag.click("#fail-button")
        pag.wait_for_selector("#fail-result:not([hidden])", timeout=60000)
        pag.evaluate("document.querySelector('#fail-result').scrollIntoView({block: 'end'})")
        esperar_mapa(pag, 1500)
        pag.screenshot(path=str(FIG / "fig_fallas.png"))
        (FIG / "fig_fallas_resultado.txt").write_text(pag.inner_text("#fail-result"), encoding="utf-8")
        estado(pag, "fig_fallas", "Página completa: panel con el resultado del sorteo y mapa con lo que falló (rombos y tramos rojos).")

        capas(pag, encender=("edges",), apagar=("routes", "failures", "blocks"))
        perfil = pag.evaluate("""() => {
            let elegido = null;
            const base = state.plan.capas.bases[0];
            const c = L.latLng(base.lat, base.lon);
            layers.edges.group.eachLayer(g => g.eachLayer(l => {
                const p = l.feature.properties;
                if (p.densified && !p.blocked && p.climb_m > 20) {
                    const d = c.distanceTo(l.getBounds().getCenter());
                    if (!elegido || d < elegido[1]) elegido = [l, d];
                }
            }));
            if (!elegido) return null;
            map.fitBounds(elegido[0].getBounds().pad(1.2));
            elegido[0].setStyle({color: '#1c4330', weight: 5});
            elegido[0].openPopup(elegido[0].getBounds().getCenter());
            return elegido[0].feature.properties.id;
        }""")
        pag.wait_for_timeout(1500)
        pag.locator("#map").screenshot(path=str(FIG / "fig_perfil.png"))
        estado(pag, "fig_perfil", f"Tramo {perfil}: densificado para seguir el relieve, con su popup de perfil.")
        pag.evaluate("void map.closePopup()")
        pag.close()

        cuerpo = json.dumps({"consulta": {"modo": "sector", "sector_id": 20}, "fecha_inicio": "2026-12-14",
                             "tipo": "ronda", "dias_disponibles": 3}).encode()
        req = urllib.request.Request(f"{MOTOR}/api/campanas", data=cuerpo, headers={"Content-Type": "application/json"})
        camp = json.loads(urllib.request.urlopen(req, timeout=60).read())
        parcial = json.dumps({"consulta": {"modo": "sector", "sector_id": 22}, "fecha_inicio": "2026-12-21",
                              "tipo": "evento: incendio apagado", "dias_disponibles": 2}).encode()
        urllib.request.urlopen(urllib.request.Request(f"{MOTOR}/api/campanas", data=parcial,
                                                      headers={"Content-Type": "application/json"}), timeout=60)
        pag = abrir(nav)
        pag.click(".tab[data-tab='campaigns']")
        pag.wait_for_selector("#campaign-list li", timeout=60000)
        pag.click(f"#campaign-list button[data-decide='{camp['id']}']")
        pag.wait_for_function("document.querySelector('#campaign-status').textContent.match(/^(Volar|Postergar)/)", timeout=300000)
        pag.wait_for_timeout(2500)
        pag.evaluate("document.querySelector('#panel').style.height = 'auto'")
        pag.locator("#panel").screenshot(path=str(FIG / "fig_campanas.png"))
        estado(pag, "fig_campanas", f"Campañas de ejemplo creadas para la captura (ids {camp['id']} y siguiente). "
                                    f"Decisión mostrada: {pag.inner_text('#campaign-status')}")
        pag.close()
        captura_paneles_caso(nav)
        captura_fig5(nav)
        nav.close()
    print("Capturas listas.", "Errores del navegador: " + ("; ".join(errores) if errores else "ninguno"))
    if errores:
        sys.exit(1)


if __name__ == "__main__":
    main()
