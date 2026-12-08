#pragma once

#include <Arduino.h>

// Pagina del nodo: es estatica y se actualiza sola pidiendo /data
static const char PAGINA_HTML[] PROGMEM = R"HTML(<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nodo de sensores</title>
<style>
:root{color-scheme:light dark;--plano:#f9f9f7;--sup:#fcfcfb;--tinta:#0b0b0b;--tinta2:#52514e;--tenue:#898781;
--borde:rgba(11,11,11,.10);--rejilla:#e1e0d9;--acento:#2a78d6;--bien:#0ca30c;--mal:#d03b3b}
@media (prefers-color-scheme:dark){:root{--plano:#0d0d0d;--sup:#1a1a19;--tinta:#f0efec;--tinta2:#c3c2b7;
--borde:rgba(255,255,255,.10);--rejilla:#2c2c2a;--acento:#3987e5}}
*{box-sizing:border-box}
body{margin:0;background:var(--plano);color:var(--tinta);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:760px;margin:0 auto;padding:20px 16px 32px}
header{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;margin-bottom:16px}
h1{font-size:1.25rem;margin:0;flex:1 1 240px;min-width:0;overflow-wrap:anywhere}
.sub{display:block;color:var(--tinta2);font-size:.85rem;font-weight:400}
.estado{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border:1px solid var(--borde);
border-radius:999px;background:var(--sup);font-size:.8rem;font-weight:400;white-space:nowrap}
.estado i{width:8px;height:8px;border-radius:50%;background:var(--tenue)}
.bien i{background:var(--bien)}
.mal i{background:var(--mal);border-radius:1px}
section{background:var(--sup);border:1px solid var(--borde);border-radius:10px;padding:14px 16px;margin-bottom:12px}
h2{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:.95rem;margin:0 0 10px}
.fichas{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px 24px}
.rot{color:var(--tinta2);font-size:.8rem}
.val{font-size:1.9rem;font-weight:600;line-height:1.15}
.val small{margin-left:4px;color:var(--tinta2);font-size:.95rem;font-weight:400}
.vacio{color:var(--tenue);font-weight:400}
.ficha svg{display:block;width:100%;height:34px;margin-top:4px}
.rango{color:var(--tinta2);font-size:.75rem}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:8px 24px;margin:0}
dl div{display:flex;justify-content:space-between;gap:12px;padding-bottom:6px;border-bottom:1px solid var(--rejilla)}
dt{color:var(--tinta2);white-space:nowrap}
dd{margin:0;text-align:right}
footer{margin-top:14px;color:var(--tinta2);font-size:.8rem}
a{color:var(--acento)}
.viejo .val,.viejo dd{opacity:.45}
</style>
</head>
<body>
<main id="pagina">
<header>
<h1><span id="nodo">Nodo de sensores</span><span class="sub" id="sub">ESP32-C3</span></h1>
<span class="estado" id="conexion"><i></i><span>Conectando…</span></span>
</header>
<div id="sensores"></div>
<section>
<h2>Nodo</h2>
<dl id="info"></dl>
</section>
<footer>
Valores sin calibrar: las alertas se evalúan en Prometheus con los valores calibrados.
Las gráficas muestran hasta los últimos 10 min con esta página abierta.<br>
<a href="/metrics">Métricas</a> · <a href="/data">JSON</a> · <a href="/buffer">Buffer local (CSV)</a>
</footer>
</main>
<script>
const INTERVALO = 30000, MAX = 20, SVG = 'http://www.w3.org/2000/svg';
// medida: [nombre, unidad, tramo minimo de la grafica para no exagerar el ruido]
const MEDIDAS = {temperatura: ['Temperatura', '°C', 1], humedad: ['Humedad', '%', 2], presion: ['Presión', 'hPa', 1]};
const SENSORES = {bme280: ['BME280', ['temperatura', 'humedad', 'presion']], dht22: ['DHT22', ['temperatura', 'humedad']]};
const FILAS = ['Señal WiFi', 'Encendido hace', 'Último reinicio', 'Hora del nodo', 'Memoria libre', 'Buffer local', 'LED de alerta'];
const $ = id => document.getElementById(id);
const sensores = {}, filas = [];

function el(tag, clase, texto) {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  if (texto != null) e.textContent = texto;
  return e;
}

function svg(tag, attrs) {
  const e = document.createElementNS(SVG, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  return e;
}

function marcar(estado, clase, texto) {
  estado.className = 'estado ' + clase;
  estado.lastChild.textContent = texto;
}

function crearSensor(clave) {
  const [nombre, medidas] = SENSORES[clave];
  const seccion = el('section'), titulo = el('h2', '', nombre), estado = el('span', 'estado'), caja = el('div', 'fichas');
  estado.append(el('i'), el('span'));
  titulo.append(estado);
  const fichas = {};
  for (const m of medidas) {
    const ficha = el('div', 'ficha'), val = el('div', 'val'), grafica = svg('svg', {role: 'img'});
    const linea = svg('polyline', {fill: 'none', stroke: 'var(--tenue)', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round'});
    const punto = svg('circle', {r: 4, fill: 'var(--acento)', stroke: 'var(--sup)', 'stroke-width': 2, visibility: 'hidden'});
    grafica.append(linea, punto);
    val.append(el('span', '', '—'), el('small', '', MEDIDAS[m][1]));
    const rango = el('div', 'rango', ' ');
    ficha.append(el('div', 'rot', MEDIDAS[m][0]), val, grafica, rango);
    caja.append(ficha);
    fichas[m] = {val: val.firstChild, grafica, linea, punto, rango, datos: []};
  }
  seccion.append(titulo, caja);
  $('sensores').append(seccion);
  return {estado, fichas};
}

function actualizarFicha(f, valor, [nombre, unidad, tramo]) {
  f.val.textContent = valor == null ? '—' : valor.toFixed(1);
  f.val.className = valor == null ? 'vacio' : '';
  if (valor == null) return;
  const d = f.datos;
  d.push(valor);
  if (d.length > MAX) d.shift();
  const min = Math.min(...d), max = Math.max(...d), medio = (min + max) / 2, alto = Math.max(max - min, tramo);
  const w = f.grafica.clientWidth || 200, h = 34, p = 5;
  const x = i => d.length > 1 ? p + (w - 2 * p) * i / (d.length - 1) : w - p;
  const y = v => h / 2 - (h - 2 * p) * (v - medio) / alto;
  f.linea.setAttribute('points', d.map((v, i) => x(i).toFixed(1) + ',' + y(v).toFixed(1)).join(' '));
  f.punto.setAttribute('cx', x(d.length - 1));
  f.punto.setAttribute('cy', y(valor));
  f.punto.setAttribute('visibility', 'visible');
  f.rango.textContent = `mín ${min.toFixed(1)} · máx ${max.toFixed(1)}`;
  f.grafica.setAttribute('aria-label', `${nombre} en ${unidad}: tendencia reciente, de ${min.toFixed(1)} a ${max.toFixed(1)}`);
}

function duracion(s) {
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : m ? `${m} min` : `${s} s`;
}

function pintar(d) {
  $('nodo').textContent = document.title = d.node_id;
  $('sub').textContent = 'ESP32-C3 · ' + d.ip;
  for (const clave in SENSORES) {
    if (!(clave in d)) continue;
    const s = sensores[clave] || (sensores[clave] = crearSensor(clave)), ok = d[clave].valido;
    marcar(s.estado, ok ? 'bien' : 'mal', ok ? 'Lectura válida' : 'Sin lectura válida');
    for (const m in s.fichas) actualizarFicha(s.fichas[m], ok ? d[clave][m] : null, MEDIDAS[m]);
  }
  const senal = d.rssi >= -60 ? 'excelente' : d.rssi >= -70 ? 'buena' : d.rssi >= -80 ? 'regular' : 'débil';
  const valores = [
    `${d.rssi} dBm · ${senal}`,
    duracion(d.uptime_s),
    d.reinicio,
    d.hora ? new Date(d.hora * 1000).toLocaleString() : 'sin sincronizar: el buffer no guarda',
    Math.round(d.heap_libre / 1024) + ' KB',
    d.buffer.total ? Math.round(100 * d.buffer.usado / d.buffer.total) + ' % usado' : 'no disponible',
    d.led.sin_noticias ? 'parpadea: sin órdenes del servidor' : d.led.alerta ? 'encendido: hay una alerta' : 'apagado'
  ];
  valores.forEach((v, i) => filas[i].textContent = v);
}

async function leer() {
  const corte = new AbortController(), reloj = setTimeout(() => corte.abort(), 4000);
  try {
    const r = await fetch('/data', {signal: corte.signal, cache: 'no-store'});
    pintar(await r.json());
    marcar($('conexion'), 'bien', 'En línea · ' + new Date().toLocaleTimeString());
    $('pagina').className = '';
  } catch (e) {
    marcar($('conexion'), 'mal', 'Sin respuesta del nodo');
    $('pagina').className = 'viejo';
  }
  clearTimeout(reloj);
}

async function ciclo() {
  if (!document.hidden) await leer();
  setTimeout(ciclo, INTERVALO);
}

for (const nombre of FILAS) {
  const fila = el('div'), dd = el('dd', '', '—');
  fila.append(el('dt', '', nombre), dd);
  $('info').append(fila);
  filas.push(dd);
}
ciclo();
</script>
</body>
</html>
)HTML";
