'use strict';
const busIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="3" width="16" height="16" rx="4"/><path d="M4 12h16M7 19v2m10-2v2M9 6h6M8 15.5h.4m7.2 0h.4"/></svg>';
const safe = value => {
  const span = document.createElement('span');
  span.textContent = value ?? '—';
  return span.innerHTML;
};
const point = p => [Number(p.lat),Number(p.lon)];
const number = bus => bus.vehicle_id.replace(/^unit-demo-/, '');
const nav = bus => bus.navigation || {};
const to = bus => ({forward:'Las Américas', reverse:'La Quebrada'}[nav(bus).direction] || 'Por confirmar');
const eta = seconds => seconds == null ? '—' : seconds === 0 ? 'En andén' :
  seconds < 60 ? '<1 min' : Math.ceil(seconds/60)+' min';
const normalized = s => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
const map = L.map('map',{zoomControl:false, minZoom:9, maxZoom:19,zoomSnap:0.25})
  .setView([19.61,-99.11],12);
L.control.zoom({position:'bottomleft',zoomInTitle:'Acercar',zoomOutTitle:'Alejar'}).addTo(map);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
  attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  maxZoom:19
}).addTo(map);
let bounds, selected, assignment, following=false, stale=false, alerts=[], fleet=[], stations=[];
let assignmentRequest=0;
let activeShifts = new Map();
let shiftsReady = false;
let shiftRequest = 0;
let assignmentReady = false;
const markers = new Map();
const rows = new Map();
const mobile = () => window.matchMedia('(max-width:800px)').matches;
function fit() {
  if (bounds) map.fitBounds(bounds,{paddingTopLeft:[54,110],paddingBottomRight:[54,80]});
}
async function loadLine() {
  const [route, stops] = await Promise.all([api('routes/route-l2'),api('routes/route-l2/stations')]);
  const points = route.path.map(point);
  if (!points.length) throw Error('Ruta no disponible');
  L.polyline(points,{weight:10,color:'white',opacity:.9}).addTo(map);
  bounds = L.polyline(points,{weight:5,color:'#bd1031'}).addTo(map).getBounds();
  stations = stops.stations;
  stations.forEach(station => {
    const dot = L.circleMarker(point(station.position),{
      color:'#b50d2b',weight:2,fillColor:'white',fillOpacity:1,radius:4
    }).addTo(map);
    dot.bindTooltip(safe(station.name));
    dot.on('click',() => openStation(station));
    dot.on('mouseover',() => dot.setRadius(7));
    dot.on('mouseout',() => dot.setRadius(4));
  });
  fit();
}
let openStop;
function openStation(stop) {
  closeDetail();
  openStop = stop;
  const box = document.createElement('div');
  box.id='arrivals';
  L.popup({minWidth:205}).setLatLng(point(stop.position)).setContent(box).openOn(map);
  renderStop();
  map.eachLayer(layer=>{if(layer instanceof L.Popup) layer.update();});
}
function renderStop() {
  const box = $('#arrivals');
  if (!box || !openStop) return;
  box.innerHTML = '<strong>'+safe(openStop.name)+'</strong>';
  for (const [dir,label] of [['forward','Las Américas'],['reverse','La Quebrada']]) {
    const arrivals = fleet.map(bus => {
      const n = nav(bus);
      const seconds = n.arrivals?.[dir]?.[openStop.station_id] ??
        (!n.arrivals && n.direction === dir && n.next_station?.station_id === openStop.station_id
          ? n.eta_seconds : null);
      return {bus,seconds};
    }).filter(item => Number.isFinite(item.seconds)).sort((a,b) => a.seconds-b.seconds);
    if (!arrivals.length || stale) continue;
    box.insertAdjacentHTML('beforeend','<small>Hacia '+label+'</small>');
    for (const {bus,seconds} of arrivals.slice(0,3)) {
      const button = document.createElement('button');
      button.textContent = number(bus)+' · '+eta(seconds);
      button.onclick = () => select(bus.vehicle_id);
      box.append(button);
    }
  }
  if (!box.querySelector('button')) box.insertAdjacentHTML('beforeend','<small>Sin llegadas disponibles</small>');
}
function visibleBuses() {
  const term = normalized($('#search').value.trim());
  const dir = $('#direction').value;
  return fleet.filter(bus => (!dir || nav(bus).direction === dir) &&
    normalized(['Unidad '+number(bus),bus.vehicle_id,to(bus),nav(bus).next_station?.name,
      nav(bus).boarding_at].join(' ')).includes(term));
}
function render() {
  const visible = visibleBuses();
  const ids = new Set(visible.map(bus => bus.vehicle_id));
  $('#count').textContent = stale ? 'Últimos datos' : visible.length+' en servicio';
  for (const [id,row] of rows) {
    if (!ids.has(id)) {
      row.remove();
      rows.delete(id);
      markers.get(id)?.remove();
      markers.delete(id);
    }
  }
  for (const bus of visible) {
    const id=bus.vehicle_id, n=nav(bus), active=selected===id;
    if (!rows.has(id)) {
      const row=document.createElement('button');
      row.className='bus';
      row.onclick=()=>select(id);
      rows.set(id,row);
      $('#list').append(row);
    }
    const row=rows.get(id);
    row.setAttribute('aria-pressed',String(active));
    row.innerHTML='<span class="busIcon">'+busIcon+'</span><span>Unidad '+safe(number(bus))+
      '<small>Hacia '+safe(to(bus))+'</small></span><span>'+safe(stale ? '—' :
      n.boarding_at ? 'En andén' : eta(n.eta_seconds))+'<small>'+safe(n.boarding_at ||
      n.next_station?.name || 'Sin estación')+'</small></span>';
    if (activeShifts.has(id)) {
      row.querySelector('span:nth-child(2)').insertAdjacentHTML('beforeend',
        '<small class="shiftTag">En turno · '+safe(activeShifts.get(id).operator)+'</small>');
    }
    const rev=n.direction==='reverse';
    const iconKey=String(active)+rev;
    let marker=markers.get(id);
    if (marker?.iconKey!==iconKey) {
      const icon=L.divIcon({className:'unitPin'+(active?' active':'')+(rev?' rev':''),
        html:busIcon+safe(number(bus)),iconSize:[56,30],iconAnchor:[28,rev?-14:44]});
      if (marker) marker.setIcon(icon);
      else {
        marker=L.marker(point(bus.position),{icon,title:'Unidad '+number(bus)})
          .on('click',()=>select(id)).addTo(map);
        markers.set(id,marker);
      }
      marker.iconKey=iconKey;
    }
    marker.setZIndexOffset(active?1000:0).setLatLng(point(bus.position));
  }
  $('#list p')?.remove();
  if (!visible.length) $('#list').insertAdjacentHTML('beforeend','<p>'+
    (stale?'Esperando telemetría…':'Sin unidades para esta búsqueda.')+'</p>');
  if (selected) {
    const bus=fleet.find(bus=>bus.vehicle_id===selected);
    if (bus) {
      detail(bus);
      if (following && !stale) focusBus(bus);
    } else {
      closeDetail();
      toast('La unidad salió de servicio');
    }
  }
  renderStop();
}
function focusBus(bus) {
  const zoom=Math.max(map.getZoom(),15);
  const offset=mobile() ? [0,Math.min(140,map.getSize().y*.22)] : [164,0];
  map.setView(map.unproject(map.project(point(bus.position),zoom).add(offset),zoom),zoom,{animate:false});
}
function follow(value) {
  following=value;
  $('#follow').textContent=value?'Pausar seguimiento':'Seguir unidad';
}
map.on('dragstart',()=>follow(false));
map.on('resize',()=>{
  const bus=fleet.find(item=>item.vehicle_id===selected);
  if (following && bus) focusBus(bus);
  else if (!selected) fit();
});
function select(id) {
  const bus=fleet.find(item=>item.vehicle_id===id);
  if (!bus) return;
  map.closePopup();
  if (!visibleBuses().includes(bus)) {
    $('#search').value='';
    $('#direction').value='';
  }
  selected=id;
  $('#detail').hidden=false;
  follow(true);
  render();
  if (stale) focusBus(bus);
  rows.get(id)?.scrollIntoView({block:'nearest',inline:'nearest'});
  loadAssignment(id);
}
function closeDetail() {
  selected=null;
  follow(false);
  $('#detail').hidden=true;
  $('#metrics').replaceChildren();
  $('#person').textContent='';
  assignment=null;
  render();
}
$('#follow').onclick=()=>{ follow(!following);render(); };
$('#close').onclick=closeDetail;
$('#fit').onclick=()=>{ closeDetail();map.closePopup();fit(); };
for(const selector of ['#search','#direction']) {
  $(selector).oninput=()=>{ closeDetail();fit(); };
}
function detail(bus) {
  const n=nav(bus);
  const progress=Number(n.route_progress ?? n.progress_m/n.route_length_m);
  const percent=Number.isFinite(progress)?100*Math.max(0,Math.min(1,n.direction==='reverse'?1-progress:progress)):0;
  const occupancy={low:'Baja',medium:'Media',high:'Alta'}[bus.occupancy_level] || 'Sin dato';
  const distance=n.distance_remaining_m;
  const update=bus.last_update?new Date(bus.last_update).toLocaleTimeString('es-MX'):'—';
  const label=n.direction_label || 'Hacia '+to(bus);
  const data=[['Velocidad',bus.speed_mps==null?'—':Math.round(bus.speed_mps*3.6)+' km/h'],
    ['Ocupación',occupancy],['Distancia restante',distance==null?'—':Math.round(distance)+' m'],
    ['Tráfico',n.traffic || 'Sin dato']];
  $('#metrics').innerHTML='<h2>Unidad '+safe(number(bus))+'</h2><small>'+safe(label)+'</small>'+
    '<div class="row next"><div><small>Próxima estación</small><strong>'+safe(n.next_station?.name)+'</strong></div><b>'+
    safe(stale?'—':eta(n.eta_seconds))+'</b></div>'+
    (!stale && n.boarding_at?'<p>En '+safe(n.boarding_at)+' · Sale en '+safe(n.departure_seconds)+' s</p>':'')+
    '<div class="progress"><div style="width:'+percent+'%"></div></div><div class="values">'+
    data.map(([title,value])=>'<div><small>'+title+'</small>'+safe(value)+'</div>').join('')+
    '</div><small>Último reporte · '+safe(update)+'</small>'+
    alerts.filter(a=>(!a.vehicle_id || a.vehicle_id===selected) && (!a.route_id || a.route_id===bus.route_id))
      .map(a=>'<p class="alert">'+safe(a.message)+'</p>').join('');
}
const assignmentPath=id=>'control/vehicles/'+encodeURIComponent(id)+'/assignment';
async function loadAssignment(id) {
  const serial=++assignmentRequest;
  const edit=$('#edit');
  if (edit) edit.disabled=true;
  assignmentReady=false;
  assignment=null;
  showShift();
  $('#person').textContent='Consultando…';
  try {
    const result=await api(assignmentPath(id));
    if (selected!==id || serial!==assignmentRequest) return;
    assignment=result.assignment;
    assignmentReady=true;
    showShift();
    if (edit) {
      edit.disabled=activeShifts.has(id) || !shiftsReady;
      edit.textContent=assignment?'Editar':'Asignar';
    }
  } catch {
    if (selected===id && serial===assignmentRequest) $('#person').textContent='Consulta no disponible';
  }
}
if ($('#edit')) {
  const dialog=$('#assign'), form=$('#assign form');
  let vehicle,version;
  $('#edit').onclick=()=>{
    vehicle=selected;
    version=assignment?.version;
    $('#assign h2').textContent='Responsable · Unidad '+number({vehicle_id:vehicle});
    $('#assign .error').textContent='';
    form.elements.operator.value=assignment?.operator || '';
    form.elements.folio.value=assignment?.folio || '';
    $('#remove').hidden=!assignment;
    dialog.showModal();
  };
  handle(form,async data=>{
    await api(assignmentPath(vehicle),'PUT',{...data,version});
    dialog.close();
    if(selected===vehicle) await loadAssignment(vehicle);
    toast('Asignación guardada');
  });
  $('#remove').onclick=async()=>{
    if (!confirm('¿Quitar al responsable de esta unidad?')) return;
    try {
      await api(assignmentPath(vehicle),'DELETE',{version});
      dialog.close();
      if(selected===vehicle) await loadAssignment(vehicle);
    } catch(e) { $('#assign .error').textContent=e.message; }
  };
}
function timeLabel(seconds) {
  return new Date(seconds*1000).toLocaleString('es-MX',{dateStyle:'short',timeStyle:'short'});
}

function showShift() {
  if (!selected) return;
  const active=activeShifts.get(selected);
  if (assignmentReady || active) {
    const current=active || assignment;
    $('#person').textContent=current ? current.operator+' · Folio '+current.folio : 'Sin asignar';
  }
  $('#shiftState').textContent=!shiftsReady ? 'Estado del turno pendiente' : active
    ? active.plate+' · En turno desde '+timeLabel(active.started) : 'Sin turno activo';
  if ($('#invite')) {
    $('#edit').hidden=!!active;
    $('#edit').disabled=!assignmentReady || !shiftsReady || !!active;
    $('#invite').hidden=!!active;
    $('#invite').disabled=!assignmentReady || !shiftsReady;
  }
}

function drawHistory(shifts) {
  const records=$('#records');
  records.replaceChildren();
  if (!shifts.length) records.textContent='Todavía no hay ingresos de conductores.';
  for (const shift of shifts) {
    const item=document.createElement('section');
    const end=shift.ended ? timeLabel(shift.ended) : 'En turno';
    item.innerHTML='<strong>Unidad '+safe(number(shift))+' · '+safe(shift.plate)+'</strong>'+
      '<p>'+safe(shift.operator)+' · Folio '+safe(shift.folio)+'</p>'+
      '<small>'+timeLabel(shift.started)+' → '+end+'</small>';
    if (!shift.ended && $('#invite')) {
      const button=document.createElement('button');
      button.textContent='Finalizar turno';
      button.onclick=async()=>{
        if (!confirm('¿Finalizar el turno de '+shift.operator+'?')) return;
        try {
          await api('control/shifts/'+shift.id+'/end','POST',{});
          await refreshShifts();
          render();
        } catch { toast('No se pudo cerrar el turno'); }
      };
      item.append(button);
    }
    records.append(item);
  }
}
async function refreshShifts() {
  const request=++shiftRequest;
  const history=$('#history').open;
  try {
    const data=await api('control/shifts'+(history?'?history=1':''));
    if (request!==shiftRequest) return;
    activeShifts=new Map(data.shifts.filter(s=>!s.ended).map(s=>[s.vehicle_id,s]));
    shiftsReady=true;
    if (history) drawHistory(data.shifts);
  } catch {
    if (request!==shiftRequest) return;
    shiftsReady=false;
    activeShifts.clear();
    if (history) $('#records').textContent='No se pudieron consultar los turnos.';
  }
  showShift();
}
$('#shifts').onclick=()=>{
  $('#records').textContent='Consultando…';
  $('#history').showModal();
  refreshShifts();
};
document.querySelectorAll('.dismiss').forEach(button=>{
  button.onclick=()=>button.closest('dialog').close();
});
if ($('#invite')) {
  const dialog=$('#accessCode'), form=dialog.querySelector('form');
  let unit;
  $('#invite').onclick=()=>{
    unit=selected;
    form.hidden=false;
    form.reset();
    form.elements.operator.value=assignment?.operator || '';
    form.elements.folio.value=assignment?.folio || '';
    form.querySelector('h2').textContent='Turno · Unidad '+number({vehicle_id:unit});
    form.querySelector('.error').textContent='';
    dialog.querySelector('section').hidden=true;
    dialog.showModal();
  };
  dialog.onclose=()=>dialog.querySelector('output').textContent='';
  handle(form,async data=>{
    const result=await api('control/vehicles/'+encodeURIComponent(unit)+'/code','POST',data);
    if (!dialog.open) return;
    form.hidden=true;
    dialog.querySelector('section').hidden=false;
    dialog.querySelector('output').textContent=result.code;
  });
}
let sosRequest=0, lastSosIds=new Set();
function drawSos(items) {
  const list=$('#sosList');
  list.replaceChildren();
  if (!items.length) { list.textContent='Sin emergencias SOS registradas.'; return; }
  for (const item of items) {
    const card=document.createElement('section');
    if (!item.resolved_at) card.className='openSos';
    const coords=(item.lat!=null && item.lon!=null) ? item.lat.toFixed(5)+', '+item.lon.toFixed(5) : 'Sin GPS';
    const state=item.resolved_at ? 'Atendida '+timeLabel(item.resolved_at) : 'ACTIVA · '+timeLabel(item.created_at);
    card.innerHTML='<strong>Unidad '+safe(number(item))+' · '+safe(item.plate)+'</strong>'+
      '<p>'+safe(item.operator)+' · Folio '+safe(item.folio)+'</p>'+
      '<p>'+safe(item.station)+' · GPS '+safe(coords)+'</p>'+
      '<small>'+safe(state)+' · Vía '+safe(item.trigger_method)+'</small>';
    const focus=document.createElement('button');
    focus.textContent='Ver unidad';
    focus.onclick=()=>{
      $('#sosDialog').close();
      if (fleet.some(b=>b.vehicle_id===item.vehicle_id)) select(item.vehicle_id,true);
    };
    card.append(focus);
    if (!item.resolved_at && $('#invite')) {
      const done=document.createElement('button');
      done.textContent='Marcar atendida';
      done.onclick=async()=>{
        try {
          await api('control/sos/'+item.id+'/resolve','POST',{});
          await refreshSos();
          toast('Emergencia SOS marcada como atendida');
        } catch { toast('No se pudo actualizar la emergencia'); }
      };
      card.append(done);
    }
    list.append(card);
  }
}
async function refreshSos() {
  const req=++sosRequest;
  const open=$('#sosDialog').open;
  try {
    const data=await api('control/sos'+(open?'?history=1':''));
    if (req!==sosRequest) return;
    const items=data.sos || [];
    const active=items.filter(s=>!s.resolved_at);
    const badge=$('#sosCount');
    badge.textContent=String(active.length);
    badge.hidden=active.length===0;
    $('#sosBtn').classList.toggle('urgent',active.length>0);
    for (const item of active) {
      if (!lastSosIds.has(item.id)) toast('🚨 SOS Unidad '+number(item)+' ('+item.plate+') · '+item.station);
    }
    lastSosIds=new Set(active.map(s=>s.id));
    if (open) drawSos(items);
  } catch {
    if (req===sosRequest && open) $('#sosList').textContent='No se pudieron consultar las emergencias.';
  }
}
$('#sosBtn').onclick=()=>{
  $('#sosList').textContent='Consultando…';
  $('#sosDialog').showModal();
  refreshSos();
};

function drawAlerts() {
  const list=$('#alertsList');
  list.replaceChildren();
  if (!alerts.length) { list.textContent='No hay avisos activos para pasajeros.'; return; }
  for (const item of alerts) {
    const card=document.createElement('section');
    card.innerHTML='<strong>'+safe(item.severity.toUpperCase())+' · '+safe(item.type)+'</strong>'+
      '<p>'+safe(item.message)+'</p>';
    if ($('#invite')) {
      const closeBtn=document.createElement('button');
      closeBtn.textContent='Cerrar aviso';
      closeBtn.onclick=async()=>{
        try {
          await api('control/alerts/'+encodeURIComponent(item.alert_id)+'/resolve','POST',{});
          const res=await api('alerts');
          alerts=res.alerts || [];
          drawAlerts();
          render();
          toast('Aviso cerrado');
        } catch { toast('No se pudo cerrar el aviso'); }
      };
      card.append(closeBtn);
    }
    list.append(card);
  }
}
$('#alertsBtn').onclick=async()=>{
  $('#alertsList').textContent='Consultando…';
  $('#alertsDialog').showModal();
  try {
    const res=await api('alerts');
    alerts=res.alerts || [];
    drawAlerts();
  } catch { $('#alertsList').textContent='No se pudieron consultar los avisos.'; }
};
if ($('#alertForm')) {
  handle($('#alertForm'), async data=>{
    await api('control/alerts','POST',data);
    $('#alertForm').reset();
    const res=await api('alerts');
    alerts=res.alerts || [];
    drawAlerts();
    render();
    toast('Aviso publicado a los pasajeros');
  });
}

let cycle=0;
async function refresh() {
  try {
    if (!bounds) await loadLine();
    const [result]=await Promise.all([api('vehicles'), refreshShifts(), refreshSos()]);
    fleet=result.vehicles.filter(b=>b.route_id==='route-l2' && b.status==='online' && b.position);
    stale=false;
    $('#status').textContent=fleet.some(bus=>nav(bus).direction_source==='simulation')?'Simulación':'En línea';
    $('#notice').hidden=true;
    if (cycle++ % 6===0) {
      api('alerts').then(result=>{ alerts=result.alerts || []; if ($('#alertsDialog').open) drawAlerts(); }).catch(()=>alerts=[]);
      if (selected && !$('#assign')?.open) loadAssignment(selected);
    }
  } catch {
    stale=true;
    $('#status').textContent='Sin conexión';
    $('#notice').textContent='Sin conexión con la API. Reintentando…';
    $('#notice').hidden=false;
  }
  document.body.classList.toggle('off',stale);
  $('#status').classList.toggle('off',stale);
  render();
  setTimeout(refresh,2000);
}
refresh();
