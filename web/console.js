"use strict";
const $ = id => document.getElementById(id);
const report = JSON.parse($("report").textContent);
const {summary:s, incidents, sleepers, cells, traffic_bytes:traffic} = report;
const base = Date.parse(report.start_utc);
const N = traffic.length, day = N/2;
let zone = "UTC", view = "incident", selected = null, filtered = [], chosen = null;
const colors = {o:"#6ac6b2",u:"#d94f46",p:"#4276c5",s:"#e49921",d:"#8d426e",".":"#afbcca",x:"#35495c"};
const descriptions = {o:"Available",u:"Unplanned",p:"Planned",s:"Sleeping suspect",d:report.change ? "Down under 15 min" : "Isolated down",".":"Missing",x:"Decommissioned"};
const esc = val => String(val).replace(/[&<>"']/g, x => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]));
const number = v => Number(v).toLocaleString("en-US");
const vol = bytes => (bytes / 1e9).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
const duration = n => (n>=60 ? Math.floor(n/60)+"h " : "") + (n%60 ? (n%60)+"m" : "");
function time(t,full=true){
  const date = new Date(base + t*300000 + (zone==="IST" ? 19800000:0));
  return (full ? date.toISOString().slice(8,10)+" Dec ":"")+date.toISOString().slice(11,16);
}
function range(a,b){
  return time(a)+" – "+time(b,time(a).slice(0,6)!==time(b).slice(0,6))+" "+zone;
}
const key = (color,label) => `<span class="chip"><i style="background:${color}"></i>${esc(label)}</span>`;
const status = i => `<span class="state" style="color:${i.planned?"#305fa7":"#b83732"}"><i style="background:${i.planned?colors.p:colors.u}"></i>${i.planned?"Planned":"Unplanned"}</span>`;
function topSection(){
  $("ref").textContent=report.handover_ref;
  $("range").textContent=range(0,N)+"  ·  2026  ·  "+s.cells+" cells across "+s.sites+" sites";
  if(report.change){
    const change=report.change;
    document.querySelector("h1").textContent="Night shift handover · Revised";
    $("range").textContent+="  ·  "+change.arrivals+" late rows  ·  "+change.min_down_slots+" consecutive down slots required";
  }
  let metrics=[
    ["Total traffic",vol(s.traffic_bytes),"GB","48-hour downlink"],
    ["Unplanned incidents",s.unplanned,"",s.planned+" planned · "+s.incidents+" total","#b83c32"],
    ["Mean PRB",s.mean_prb_pct ?? "—",s.mean_prb_pct==null?"":"%",number(s.valid_prb)+" valid readings"],
    ["Sleeping cells",s.sleeping_cells.length,"","Day 2 suspects","#a76407"],
    ["Clean readings",number(s.clean_readings),"",number(s.duplicates)+" duplicates removed"]
  ];
  $("metrics").innerHTML=metrics.map(([label,value,unit,note,color])=>`<div class="metric"><div class="label">${label}</div><strong style="color:${color||"inherit"}">${value}<span class="unit">${unit}</span></strong><small>${note}</small></div>`).join("");
  $("inclegend").innerHTML=key(colors.u,"Unplanned")+key(colors.p,"Planned");
  $("foot").textContent=`${number(s.raw_rows)} arrivals  ·  ${s.counter_resets} counter resets  ·  ${number(s.missing_slots)} missing slots  ·  ${s.decommissioned} decommissioned cells`;
  $("checks").innerHTML=[
    ["Source readings",s.raw_rows],["Superseded duplicates",s.duplicates],["Retained readings",s.clean_readings],
    ["Downlink bytes",s.traffic_bytes],["First readings counted at zero",s.first_readings],["Counter resets",s.counter_resets],
    ["Down slots",s.down_slots],["Missing slots",s.missing_slots],["Expected silence after retirement",s.retired_slots],
    ["Empty PRB readings excluded",s.missing_prb]
  ].map(([label,n])=>`<div class="kv"><span>${label}</span><b>${number(n)}</b></div>`).join("")+
  `<p class="notes">Raw PRB maxima by vendor</p><p>${Object.keys(s.vendor_raw_max).sort().map(v=>esc(v)+" "+s.vendor_raw_max[v]).join(" · ")}</p><p class="notes">Multiply ${esc(report.rules.ratio_vendors.join(", "))} readings by 100 before averaging. Other vendors already send percentages.</p>`;
}
$("auditButton").onclick=()=>$("audit").showModal();
$("closeAudit").onclick=()=>$("audit").close();
$("download").onclick=()=>{
  const anchor=document.createElement("a");
  anchor.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  anchor.download="night-shift-report.json";anchor.click();
  setTimeout(()=>URL.revokeObjectURL(anchor.href),1500);
};

// All charts use the feed's real five-minute positions.
function frame(canvas){
  const w=canvas.clientWidth,h=canvas.clientHeight,scale=window.devicePixelRatio||1;
  canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
  const ctx=canvas.getContext("2d");
  ctx.scale(scale,scale);ctx.font='12px "Segoe UI",Arial,sans-serif';
  ctx.textBaseline="middle";
  return {ctx,w,h};
}
function line(c,x,y,x2,y2,color,width=1){
  c.strokeStyle=color;c.lineWidth=width;c.beginPath();c.moveTo(x,y);c.lineTo(x2,y2);c.stroke();
}
function label(c,txt,x,y,align="center",color="#51677a"){
  c.fillStyle=color;c.textAlign=align;c.fillText(txt,x,y);
}
function axis(ctx,l,r,y,n,offset=0){
  const steps=(r-l<470 ? 2:r-l<720?4:8);
  for(let i=0;i<=steps;i++){
    const t=Math.round(n*i/steps)+offset,x=l+(r-l)*i/steps;
    const showDate = n===N && (i===0||i===steps||i===steps/2) && ((r-l)>=300 || i===steps/2);
    label(ctx,time(t,showDate),x,y,i===0?"left":i===steps?"right":"center");
  }
}
function placeTip(canvas,html,x,y){
  const el=canvas.parentElement.querySelector(".tip");
  el.innerHTML=html;el.hidden=false;
  el.style.left=Math.max(1,Math.min(x+12,canvas.clientWidth-el.offsetWidth-2))+"px";
  el.style.top=Math.max(0,Math.min(y,canvas.clientHeight-el.offsetHeight-2))+"px";
}
function hover(canvas,callback,leave){
  canvas.onpointermove=e=>{const b=canvas.getBoundingClientRect();callback(e.clientX-b.left,e.clientY-b.top);};
  canvas.onpointerleave=()=>{canvas.parentElement.querySelector(".tip").hidden=true;if(leave)leave();};
}
function drawNetwork(focus=-1){
  const canvas=$("network"),{ctx:c,w,h}=frame(canvas);
  const l=37,r=w-5,b=h-53,top=13,high=Math.ceil(Math.max(1,...traffic)/5e10)*50;
  const x=t=>l+(r-l)*t/N,y=bytes=>b-(b-top)*bytes/(1e9*high);
  for(let m=0;m<=5;m++){
    const pos=y(m*high*1e9/5);
    line(c,l,pos,r,pos,"#e2eaf0");label(c,m*high/5,l-9,pos,"right");
  }
  const shade=c.createLinearGradient(0,top,0,b);
  shade.addColorStop(0,"#00a99647");shade.addColorStop(1,"#00a99609");
  c.beginPath();
  traffic.forEach((v,t)=>c.lineTo(x(t+0.5),y(v)));
  c.strokeStyle="#008b80";c.lineWidth=1.9;c.lineJoin="round";c.stroke();
  c.lineTo(r,b);c.lineTo(l,b);c.closePath();c.fillStyle=shade;c.fill();
  c.setLineDash([4,4]);line(c,x(day),top,x(day),b+22,"#92a6b2");c.setLineDash([]);
  c.fillStyle="#edf2f6";c.fillRect(l,b+9,r-l,13);
  const lanes=[];
  for(const inc of incidents){
    let lane=lanes.findIndex(v=>v<=inc.start);
    if(lane<0)lane=lanes.length;
    incLane.set(inc,lane);lanes[lane]=inc.end;
  }
  for(const inc of incidents){
    const band=13/lanes.length;
    c.fillStyle=inc.planned?colors.p:colors.u;
    c.fillRect(x(inc.start),b+9+incLane.get(inc)*band,Math.max(2,x(inc.end)-x(inc.start)),Math.max(2,band-1));
  }
  axis(c,l,r,h-12,N);
  if(focus>=0){
    let px=x(focus+.5);line(c,px,top,px,b+22,"#466072");
    c.beginPath();c.arc(px,y(traffic[focus]),4,0,2*Math.PI);c.fillStyle="#007e75";c.fill();
  }
  const at=px=>Math.min(N-1,Math.max(0,Math.floor((px-l)*N/(r-l))));
  hover(canvas,(px,py)=>{
    const t=at(px),active=incidents.filter(i=>i.start<=t && i.end>t);
    drawNetwork(t);canvas.style.cursor=active.length?"pointer":"crosshair";
    placeTip(canvas,`${time(t)} ${zone}<br><b>${vol(traffic[t])} GB</b>`+
      active.map(i=>"<br>"+esc(i.site_id)+" · "+(i.planned?"Planned":"Unplanned")).join(""),px,10);
  },()=>drawNetwork());
  canvas.onclick=e=>{
    const t=at(e.clientX-canvas.getBoundingClientRect().left);
    const found=incidents.find(i=>i.start<=t&&i.end>t);
    if(!found)return;
    $("incidentSearch").value=found.site_id;$("classification").value="all";selected=found;
    switchView("incident",true);
  };
}
const incLane=new Map();

function listIncidents(){
  const term=$("incidentSearch").value.trim().toLowerCase(),type=$("classification").value;
  let list=incidents.filter(i=>i.cells.some(c=>c.toLowerCase().includes(term))&&
             (type==="all" || i.planned===(type==="planned")));
  const order=$("sort").value;
  list.sort((a,b)=>order==="long"?b.minutes-a.minutes||b.start-a.start:order==="old"?a.start-b.start:b.start-a.start);
  if(!list.includes(selected))selected=list[0];
  $("startLabel").textContent="Start ("+zone+")";
  $("resultCount").textContent=list.length+" of "+incidents.length+" incidents";
  $("rows").innerHTML=list.map((i,k)=>`<tr data-index="${k}" class="${i===selected?"current":""}"><td><button>${esc(i.site_id)}</button></td><td>${status(i)}</td><td>${time(i.start)}</td><td>${duration(i.minutes)}</td><td>${i.cells.length}</td></tr>`).join("")||'<tr><td colspan="5">No matching incidents.</td></tr>';
  $("rows").querySelectorAll("tr[data-index]").forEach(tr=>tr.onclick=()=>{
    selected=list[+tr.dataset.index];
    $("rows").querySelectorAll("tr").forEach(r=>r.classList.toggle("current",r===tr));
    incidentDetail();
    if(window.innerWidth<1031)$("detail").scrollIntoView({block:"nearest"});
  });
  document.querySelector(".scrollTable").scrollTop=0;
  incidentDetail();
}
function incidentDetail(){
  const box=$("detail"),i=selected;
  if(!i){box.innerHTML='<p class="sub">Clear a filter to see incident details.</p>';return;}
  const a=Math.max(0,i.start-2),b=Math.min(N,i.end+2);
  const tracks=cells.filter(c=>c.site_id===i.site_id).map(c=>{
    const blocks=Array.from(c.states.slice(a,b),(v,k)=>`<i style="background:${v==="o"?"#d6e9e6":colors[v]}" title="${time(a+k)} · ${descriptions[v]}"></i>`).join("");
    return `<div class="track"><span>${esc(c.cell_id)}</span><div class="blocks">${blocks}</div></div>`;
  }).join("");
  const note=i.planned?esc(i.ticket)+" · "+esc(i.activity):"No approved window covers this entire incident.";
  box.innerHTML=`<div class="row"><h3>${esc(i.site_id)}</h3>${status(i)}</div><p class="sub">${range(i.start,i.end)} · ${duration(i.minutes)}</p>
  <div class="timeline">${tracks}</div><div class="sub">Each block is 5 min · ${i.cells.length} affected ${i.cells.length===1?"cell":"cells"}</div>
  <p class="notes">${note}</p><button class="link" id="mapLink">View site on cell map</button>`;
  $("mapLink").onclick=()=>showSite(i.site_id);
}
$("incidentSearch").oninput=listIncidents;
$("classification").onchange=$("sort").onchange=()=>{selected=null;listIncidents();};
// The overview always includes every matching cell and every interval.
$("mapLegend").innerHTML=Object.entries(colors).map(([k,color])=>key(color,descriptions[k])).join("");
for(const cluster of [...new Set(cells.map(c=>c.cluster))].sort())$("cluster").add(new Option(cluster,cluster));
for(const code of Object.keys(colors))$("condition").add(new Option(descriptions[code],code));
function showSite(id){
  $("cluster").value="";$("condition").value="";$("cellSearch").value=id;chosen=null;
  switchView("map",true);
}
function plotStates(canvas,rows,single=false){
  const n=rows.length;
  canvas.style.height=(single?64:Math.min(580,Math.max(118,n*16+38)))+"px";
  const {ctx:c,w,h}=frame(canvas),l=single?0:82,r=w-6,top=single?3:8;
  const height=(h-30-top)/Math.max(1,n),width=(r-l)/N;
  if(!n){label(c,"No cells match these filters.",w/2,h/2);return;}
  const step=Math.max(1,Math.ceil(22/height));
  const priority=["o",".","x","d","p","u","s"];
  const stripes=rows.map(row=>row.states.match(/(.)\1*/g));
  priority.forEach(code=>{
    c.fillStyle=colors[code];
    stripes.forEach((runs,k)=>{
      let pos=0;
      for(const run of runs){
        if(run[0]===code){
          const x=Math.round(l+pos*width),y=Math.round(top+k*height);
          c.fillRect(x,y,Math.max(1,Math.round(l+(pos+run.length)*width)-x),
                      Math.max(1,Math.round(top+(k+1)*height)-y-(height>=8?1:0)));
        }
        pos+=run.length;
      }
    });
  });
  if(!single)rows.forEach((row,k)=>{
    if(k%step===0)label(c,row.cell_id,l-7,top+(k+.5)*height,"right");
  });
  for(let i=1;i<8;i++)line(c,l+i*(r-l)/8,top,l+i*(r-l)/8,h-30,"#ffffff88",i===4?1.6:.7);
  axis(c,l,r,h-13,N);
  const pick=(x,y)=>[rows[Math.min(n-1,Math.max(0,Math.floor((Math.floor(y)+0.5-top)/height)))],
                      Math.min(N-1,Math.max(0,Math.floor((Math.floor(x)+0.5-l)/width)))];
  hover(canvas,(x,y)=>{
    const [row,t]=pick(x,y);
    placeTip(canvas,`<b>${esc(row.cell_id)}</b> · ${time(t)} ${zone}<br>${descriptions[row.states[t]]}`,x,y+8);
  });
  canvas.onclick=e=>{
    if(single)return;
    const rect=canvas.getBoundingClientRect();
    chosen=pick(e.clientX-rect.left,e.clientY-rect.top)[0];cellDetail();
  };
}
function cellDetail(){
  const box=$("cellDetail");box.hidden=!chosen;if(!chosen)return;
  const c=chosen;
  const counts=Object.keys(colors).map(code=>{
    const count=c.states.split(code).length-1;
    return count ? `<span>${descriptions[code]} <b>${count}</b></span>`:"";
  }).join("");
  box.innerHTML=`<div class="row"><h3>${esc(c.cell_id)}</h3><span class="sub">${esc(c.cluster)} · ${esc(c.vendor)} · ${esc(c.band_mhz)} MHz · ${vol(c.traffic_bytes)} GB</span></div>
    <div class="chartbox"><canvas id="cellTrack" class="cellplot" aria-label="Selected cell timeline"></canvas><div class="tip" hidden></div></div>
    <div class="cellmeta">${counts}</div>`;
  plotStates($("cellTrack"),[chosen],true);
}
function drawMap(){
  const term=$("cellSearch").value.toLowerCase().trim(),category=$("condition").value,cluster=$("cluster").value;
  filtered=cells.filter(c=>c.cell_id.toLowerCase().includes(term)&&(!cluster||c.cluster===cluster)&&c.states.includes(category));
  if(!filtered.includes(chosen))chosen=filtered[0];
  $("cellCount").textContent=filtered.length+" of "+cells.length+" cells";
  $("mapHint").textContent=filtered.length?"Each row is one cell. Select a row for its 576 five-minute intervals.":"Try a different site or reset the filters.";
  plotStates($("map"),filtered);cellDetail();
}
$("cellSearch").oninput=$("cluster").onchange=$("condition").onchange=drawMap;
$("resetMap").onclick=()=>showSite("");

function comparison(canvas,item){
  const {ctx:c,w,h}=frame(canvas),l=40,r=w-4,top=13,b=h-27;
  const scale=Math.max(1,...item.before,...item.after)/1e6;
  const m=Math.ceil(scale/200)*200;
  const x=t=>l+(r-l)*t/day,y=v=>b-(b-top)*v/(m*1e6);
  c.fillStyle="#fcebd0";c.fillRect(x(item.start-day),top,x(item.end-day)-x(item.start-day),b-top);
  for(let i=0;i<=2;i++){
    const pos=top+(b-top)*i/2;
    line(c,l,pos,r,pos,"#dee7eb");label(c,number(m*(2-i)/2),l-6,pos,"right");
  }
  function trace(values,color){
    c.beginPath();let drawing=false;
    values.forEach((v,t)=>{
      if(v==null){drawing=false;return;}
      if(drawing)c.lineTo(x(t+.5),y(v));else c.moveTo(x(t+.5),y(v));
      drawing=true;
    });
    c.strokeStyle=color;c.lineWidth=1.6;c.stroke();
  }
  trace(item.before,"#8094ad");trace(item.after,"#007d74");
  line(c,x(item.start-day),b,x(item.end-day),b,"#cb7803",3);
  axis(c,l,r,h-10,day,day);
  const mb=v=>v===null?"Missing":(v/1e6).toFixed(2)+" MB";
  hover(canvas,(px,py)=>{
    const t=Math.min(day-1,Math.max(0,Math.floor((px-l)*day/(r-l))));
    placeTip(canvas,`<b>${time(t+day,false)} ${zone}</b><br>Day 1 · ${mb(item.before[t])}<br>Day 2 · ${mb(item.after[t])}`,px,5);
  });
}
function drawSleep(){
  const r=report.rules;
  $("method").textContent=`At least ${r.sleep_min_slots*5} continuous minutes at 100% availability with zero traffic and zero users. In the same window on day 1, at least ${Math.round(r.baseline_min_active_fraction*100)}% of slots must have traffic, with at least ${r.baseline_min_mean_users} connected users on average.`;
  $("sleepGrid").innerHTML=sleepers.map((item,i)=>`<article class="sleepCard">
    <div class="row"><h3>${esc(item.cell_id)}</h3><button class="link" data-cell="${i}">View on map</button></div>
    <div class="sub">${range(item.start,item.end)} · ${duration(item.minutes)}</div>
    <div class="legend">${key("#8094ad","Day 1")}${key("#007d74","Day 2")}${key("#e49921","Silent window")}<span>MB / 5 min</span></div>
    <div class="chartbox"><canvas class="sleepplot" id="sleep${i}" aria-label="Traffic comparison for ${esc(item.cell_id)}"></canvas><div class="tip" hidden></div></div>
    <div class="sleepStats"><span>Day 1 traffic<strong>${item.baseline_gb} GB</strong></span><span>Day 2 traffic<strong>0 GB</strong></span><span>Availability<strong>100%</strong></span><span>Avg. users<strong>${item.baseline_users} to 0</strong></span></div>
    <p class="notes">The cell carried traffic in ${item.baseline_active} of ${item.slots} matching slots on day 1. All ${item.slots} slots on day 2 reported zero traffic and zero users.</p>
    </article>`).join("")||"<p>No suspects matched the current rules.</p>";
  sleepers.forEach((item,i)=>comparison($("sleep"+i),item));
  document.querySelectorAll("[data-cell]").forEach(btn=>btn.onclick=()=>showSite(sleepers[btn.dataset.cell].cell_id));
}
const tabs=[["incident","Incidents",incidents.length],["map","Cell map",cells.length],["sleep","Sleeping cells",s.sleeping_cells.length]];
$("tabs").innerHTML=tabs.map(([id,name,n])=>`<button id="${id}Tab" aria-controls="${id}View">${name}<span>${n}</span></button>`).join("");
function switchView(id,scroll=false){
  view=id;
  tabs.forEach(([key])=>{
    $(key+"View").hidden=key!==id;
    $(key+"Tab").setAttribute("aria-pressed",String(key===id));
  });
  ({incident:listIncidents,map:drawMap,sleep:drawSleep})[id]();
  if(scroll)$("results").scrollIntoView({block:"start"});
}
tabs.forEach(([id])=>$(id+"Tab").onclick=()=>switchView(id));
for(const z of ["UTC","IST"])$(z.toLowerCase()).onclick=()=>{
  zone=z;
  $("utc").setAttribute("aria-pressed",String(z==="UTC"));
  $("ist").setAttribute("aria-pressed",String(z==="IST"));
  document.querySelectorAll(".tip").forEach(el=>el.hidden=true);
  topSection();drawNetwork();switchView(view);
};
let redraw;
window.addEventListener("resize",()=>{
  clearTimeout(redraw);redraw=setTimeout(()=>{
    drawNetwork();if(view==="map")drawMap();if(view==="sleep")drawSleep();
  },100);
});
topSection();drawNetwork();switchView(view);
