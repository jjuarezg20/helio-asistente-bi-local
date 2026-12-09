(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const labels = {idle:'EN REPOSO',listening:'ESCUCHANDO',thinking:'PENSANDO',speaking:'HABLANDO',error:'REQUIERE ATENCIÓN'};
  const params = {idle:{speed:.065,radius:1,glow:.65},listening:{speed:.13,radius:1.06,glow:.85},thinking:{speed:.65,radius:.77,glow:1},speaking:{speed:.17,radius:1,glow:1.05},error:{speed:.05,radius:.76,glow:.55}};
  let state='idle',audioLevel=0,displayLevel=0,lastReal=null,simulation=false,preview=false,bridgeReady=false,cursor=0,toastTimer,coreFade;
  let focused=true,raf=0,lastFrame=0,phase=0,elapsed=0,transitionAt=0,renderCount=0,renderCost=0,statsAt=0;
  let motion={...params.idle},target={...params.idle},width=1,height=1,ratio=1,particleCount=2400;
  const canvas=$('universe'),ctx=canvas.getContext('2d',{alpha:true}),starCanvas=$('stars'),stars=starCanvas.getContext('2d',{alpha:true});
  const palette={gold:[239,182,90],warm:[233,133,70],cyan:[126,203,208],white:[255,238,208]};
  const particles=Array.from({length:2600},(_,i)=>({r:Math.pow(Math.random(),.57),a:Math.random()*Math.PI*2,arm:i%4,jitter:(Math.random()-.5)*.8,z:(Math.random()-.5),size:.4+Math.random()*1.3,twinkle:Math.random()*6.28,color:Math.random()}));
  const sky=Array.from({length:56},()=>({x:Math.random(),y:Math.random(),r:Math.random()*.6+.25,a:Math.random()*.10+.04}));
  let pointer={x:0,y:0},pointerEase={x:0,y:0};
  const glow=document.createElement('canvas');glow.width=glow.height=256;const gc=glow.getContext('2d');
  function buildGlow(){const g=gc.createRadialGradient(128,128,0,128,128,128);g.addColorStop(0,'rgba(255,246,219,1)');g.addColorStop(.025,'rgba(255,231,174,1)');g.addColorStop(.09,`rgba(${palette.gold},.75)`);g.addColorStop(.27,`rgba(${palette.warm},.19)`);g.addColorStop(.62,`rgba(${palette.gold},.035)`);g.addColorStop(1,`rgba(${palette.gold},0)`);gc.clearRect(0,0,256,256);gc.fillStyle=g;gc.fillRect(0,0,256,256)}buildGlow();
  function resize(){const b=canvas.getBoundingClientRect();width=b.width;height=b.height;ratio=Math.min(devicePixelRatio||1,1.6);canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);starCanvas.width=Math.round(innerWidth*ratio);starCanvas.height=Math.round(innerHeight*ratio);starCanvas.style.width=innerWidth+'px';starCanvas.style.height=innerHeight+'px';drawStars();if(reduced.matches)render(performance.now(),true)}
  function drawStars(){stars.setTransform(ratio,0,0,ratio,0,0);stars.clearRect(0,0,innerWidth,innerHeight);for(const s of sky){stars.fillStyle=`rgba(174,198,214,${s.a})`;stars.beginPath();stars.arc(s.x*innerWidth,s.y*innerHeight,s.r,0,Math.PI*2);stars.fill()}}
  function render(now,force=false){raf=0;if(!focused&&!force)return;const active=state!=='idle';const interval=active?1000/60:1000/24;if(!force&&now-lastFrame<interval-1){raf=requestAnimationFrame(render);return}const costStart=performance.now();const dt=Math.min(.08,(now-lastFrame)/1000||.016);lastFrame=now;elapsed+=dt;const lerp=1-Math.exp(-dt/.19);for(const key of Object.keys(motion))motion[key]+=(target[key]-motion[key])*lerp;displayLevel+=(audioLevel-displayLevel)*(1-Math.exp(-dt/.085));pointerEase.x+=(pointer.x-pointerEase.x)*.03;pointerEase.y+=(pointer.y-pointerEase.y)*.03;phase+=reduced.matches?0:dt*motion.speed;
    ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,width,height);const cx=width*.5+pointerEase.x*4,cy=height*.5+pointerEase.y*3;const base=Math.min(width*.42,height*.9,380);const level=(state==='listening'||state==='speaking')?displayLevel:0;const breath=reduced.matches?0:Math.sin(elapsed*Math.PI/2)*.035;const radius=base*(motion.radius+level*.20+breath);const flare=state==='error'?Math.max(0,1-(now-transitionAt)/700):0;
    ctx.save();ctx.translate(cx,cy);ctx.rotate(-.27);
    ctx.globalCompositeOperation='lighter';const colors=[palette.gold,palette.warm,palette.cyan,palette.white];const links=[];
    for(let bucket=0;bucket<4;bucket++){ctx.fillStyle=`rgba(${colors[bucket]},${bucket===2?.55:.7})`;ctx.beginPath();for(let i=bucket;i<particleCount;i+=4){const p=particles[i],r=p.r*radius;const spiral=p.arm*Math.PI/2+p.r*5.1+p.jitter;const angle=spiral+phase*(1.25-p.r*.6)+p.a*.13;const contraction=state==='thinking'?Math.sin(elapsed*.8+p.r*7)*.015:0;const x=Math.cos(angle)*r*(1+contraction);const y=Math.sin(angle)*r*.40+p.z*(12+p.r*11);const twinkle=.72+Math.sin(elapsed*1.2+p.twinkle)*.28;const size=p.size*twinkle*(1-p.r*.25);ctx.rect(x,y,size,size);if(state==='thinking'&&i<100&&bucket<2)links.push([x,y])}ctx.fill()}
    if(state==='thinking'){ctx.strokeStyle=`rgba(${palette.gold},${.08+.05*Math.sin(elapsed*3)})`;ctx.lineWidth=.6;ctx.beginPath();for(let i=1;i<links.length;i++){const a=links[i-1],b=links[i];if(Math.hypot(a[0]-b[0],a[1]-b[1])<base*.44){ctx.moveTo(...a);ctx.lineTo(...b)}}ctx.stroke()}
    const gsize=base*(1.35+level*.5+breath*2);ctx.globalAlpha=Math.min(1,motion.glow+level*.4+flare);ctx.drawImage(glow,-gsize/2,-gsize/2,gsize,gsize);ctx.globalAlpha=.45;ctx.scale(1,.2);ctx.drawImage(glow,-base*.8,-base*.8,base*1.6,base*1.6);ctx.restore();
    if((state==='listening'||state==='speaking')&&!reduced.matches){for(let j=0;j<3;j++){const progress=(elapsed*.43+j/3)%1;ctx.strokeStyle=`rgba(${state==='listening'?palette.cyan:palette.gold},${(1-progress)*(.07+level*.32)})`;ctx.lineWidth=.8;ctx.beginPath();ctx.ellipse(cx,cy,base*(.35+progress*.9),base*(.14+progress*.38),-.27,0,Math.PI*2);ctx.stroke()}}
    if(flare>0){ctx.fillStyle=`rgba(233,133,105,${flare*.08})`;ctx.fillRect(0,0,width,height)}
    renderCount++;renderCost+=performance.now()-costStart;if(now-statsAt>1500){$('render-stats').textContent=`${Math.round(renderCount*1000/(now-statsAt))} fps · ${particleCount} partículas · ${(renderCost/renderCount).toFixed(1)} ms/dibujo`;if(renderCost/renderCount>14&&particleCount>1600)particleCount-=200;renderCount=0;renderCost=0;statsAt=now}if(!reduced.matches&&focused)raf=requestAnimationFrame(render)
  }
  function startRendering(){if(!raf&&focused){lastFrame=performance.now();raf=requestAnimationFrame(render)}}
  function updateCoreLabel(text) {
    const label = $('core-state');
    if (label.textContent === text) return;
    coreFade?.cancel();
    label.textContent = text;
    if (!reduced.matches && focused) {
      coreFade = label.animate([{opacity: 0}, {opacity: 1}], {duration: 200, easing: 'ease-out'});
    }
  }
  // Botón circular: el anillo dorado indica que la escucha está activa; el nombre va en aria-label y title.
  function setVoiceButton(label, icon) {
    $('listen-button').setAttribute('aria-label', label);
    $('listen-button').title = label;
    $('listen-button').querySelector('use').setAttribute('href', icon);
  }
  function updateListeningControl(listening) {
    $('listen-button').setAttribute('aria-pressed', String(!!listening));
    setVoiceButton(listening ? 'Detener escucha' : 'Escuchar', '#i-mic');
  }
  function notice(text = '') {
    $('status-detail').textContent = text;
    $('status-detail').hidden = !text;
  }
  window.setState = function(next) {
    if (!Object.hasOwn(params, next)) return;
    state = next;
    target = {...params[next]};
    transitionAt = performance.now();
    document.body.dataset.state = next;
    updateCoreLabel(labels[next]);
    updateListeningControl(next === 'listening');
    if (next === 'error') setTimeout(() => { if (state === 'error') target = {...params.idle}; }, 750);
    if (reduced.matches) { motion = {...target}; render(performance.now(), true); }
    else startRendering();
    syncSubtitles();
  };
  window.setAudioLevel = function(value) {
    audioLevel = Math.max(0, Math.min(1, Number(value) || 0));
  };
  function toast(text){$('toast').textContent=text;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,4000)}

  // Mismo radio que usa render() para la galaxia.
  function galaxyRadius() { return Math.min(width * .42, height * .9, 380); }
  function layoutCore() { updateShift(); }

  // ---------- Modo y estado técnico (pie) ----------
  const modeNames = {normal: 'conversación', 'conversación': 'conversación', conversacion: 'conversación', debate: 'debate',
    diablo: 'abogado del diablo', socratico: 'socrático', decision: 'decisión', creacion: 'creación'};
  function modeLabel(raw) {
    const [name, ...rest] = String(raw || '').split('·');
    const key = name.trim().toLocaleLowerCase('es');
    return 'Modo ' + (modeNames[key] || key || 'conversación') + (rest.length ? ' · ' + rest.join('·').trim() : '');
  }
  // El pie solo muestra un modo especial (debate, creación…); en la conversación normal queda vacío.
  function footerMode(raw) {
    const label = modeLabel(raw);
    return label === 'Modo conversación' ? '' : label;
  }
  function timeLabel(date) {
    return date.toLocaleTimeString('es-SV', {hour: '2-digit', minute: '2-digit', hour12: false});
  }

  // ---------- Historial de la sesión ----------
  const history = [];
  function addMessage(message) {
    const who = message.who || 'HELIO';
    const entry = {who, text: String(message.text ?? ''), time: new Date(), artifact: null, el: null};
    history.push(entry);
    renderHistoryEntry(entry);
    if (who === 'EQUIPO') showUserLine(entry.text);
    else if (who === 'HELIO') showReply(entry);
    else if (/^Archivo actualizado/.test(entry.text)) toast(entry.text);
    return entry;
  }
  function renderHistoryEntry(entry) {
    const list = $('history-list'), body = $('history-body');
    const nearBottom = body.scrollHeight - body.scrollTop - body.clientHeight < 110;
    const article = document.createElement('article');
    article.className = 'history-item ' + (entry.who === 'EQUIPO' ? 'user' : entry.who === 'SISTEMA' ? 'system' : 'assistant');
    const meta = document.createElement('div');
    meta.className = 'history-meta';
    const name = document.createElement('span');
    name.textContent = entry.who === 'HELIO' ? 'Helio' : entry.who === 'SISTEMA' ? 'Sistema' : entry.who === 'EQUIPO' ? 'Equipo de BI' : entry.who;
    const time = document.createElement('time');
    time.textContent = timeLabel(entry.time);
    meta.append(name, time);
    const text = document.createElement('p');
    text.className = 'history-text';
    text.append(linkSources(keepUnits(entry.text)));
    article.append(meta, text);
    if (entry.who === 'HELIO') {
      const actions = document.createElement('div');
      actions.className = 'history-actions';
      const wrong = document.createElement('button');
      wrong.type = 'button';
      wrong.className = 'link-button report-link';
      wrong.textContent = 'Esto está mal';
      wrong.onclick = () => openReport(entry, actions);
      actions.append(wrong);
      article.append(actions);
    }
    list.append(article);
    entry.el = article;
    $('history-empty').hidden = true;
    if (nearBottom || entry.who === 'EQUIPO') body.scrollTop = body.scrollHeight;
  }
  function attachArtifact(entry, doc) {
    entry.artifact = doc;
    if (!entry.el || entry.el.querySelector('.artifact-link')) return;
    const link = document.createElement('button');
    link.type = 'button';
    link.className = 'link-button artifact-link';
    link.textContent = 'Ver texto completo · ' + doc.title;
    link.onclick = () => openText(doc, true);
    const actions = entry.el.querySelector('.history-actions');
    if (actions) actions.prepend(link); else entry.el.append(link);
  }
  // «Esto está mal»: la respuesta va a Por aprender con lo que el equipo diga que estaba mal (opcional).
  function questionFor(entry) {
    for (let i = history.indexOf(entry) - 1; i >= 0; i--) if (history[i].who === 'EQUIPO') return history[i].text;
    return '';
  }
  function openReport(entry, actions) {
    if (preview || !bridgeReady) { toast('Vista previa: no se anotó.'); return; }
    const trigger = actions.querySelector('.report-link');
    const form = document.createElement('form');
    form.className = 'report-form';
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 300;
    input.placeholder = '¿Qué estaba mal? (opcional)';
    input.setAttribute('aria-label', '¿Qué estaba mal? (opcional)');
    const send = document.createElement('button');
    send.type = 'submit';
    send.className = 'button mini';
    send.textContent = 'Anotar';
    form.append(input, send);
    const cancel = () => { form.remove(); trigger.hidden = false; trigger.focus(); };
    input.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); cancel(); } });
    form.onsubmit = async e => {
      e.preventDefault();
      send.disabled = true;
      const result = await action('report_wrong', {question: questionFor(entry), answer: entry.text, note: input.value.trim()});
      if (!result?.ok) { send.disabled = false; return; }
      const done = document.createElement('span');
      done.className = 'report-done';
      done.textContent = 'Anotado en Por aprender';
      form.replaceWith(done);
      trigger.remove();
    };
    trigger.hidden = true;
    actions.append(form);
    input.focus();
  }
  // Fuentes: «KPI-006», «FAQ-044», «REGLA-D09»… se abren con un clic para verificar la ficha completa.
  const SOURCE_ID = /\b(?:TERM|KPI|REGLA|RULE|QRY|DEC|FAQ|GAP|MODEL|TBL|FUENTE|MASTER)-[A-Z0-9]+(?:-[A-Z0-9]+)*\b/g;
  function linkSources(value) {
    const text = String(value), fragment = document.createDocumentFragment();
    let last = 0;
    for (const match of text.matchAll(SOURCE_ID)) {
      if (match.index > last) fragment.append(text.slice(last, match.index));
      const link = document.createElement('button');
      link.type = 'button';
      link.className = 'source-link';
      link.textContent = match[0];
      link.title = 'Abrir la ficha ' + match[0];
      link.onclick = () => openCard(match[0]);
      fragment.append(link);
      last = match.index + match[0].length;
    }
    if (last < text.length) fragment.append(text.slice(last));
    return fragment;
  }
  async function openCard(id) {
    if (preview || !bridgeReady) { toast('Vista previa: no se abrió la ficha.'); return; }
    const card = await action('card', {id});
    if (card?.text) openText({title: card.id + ' — ' + card.topic, meta: 'Ficha de la base · ' + card.file + ' · ' + card.date, text: card.text.replace(/^## .*\n+/, '')}, true);  // el título ya va arriba del panel
  }
  function lastReply() {
    for (let i = history.length - 1; i >= 0; i--) if (history[i].who === 'HELIO') return history[i];
    return null;
  }

  // ---------- Subtítulos ----------
  // La voz no informa en qué frase va: se estima por longitud y se corrige con las pausas
  // del nivel de salida. Si no hay pausas claras, se usa solo la estimación.
  const CHARS_PER_SECOND = 14, START_LATENCY = 600, PAUSE_MS = 260, FADE_AFTER = 8000;
  const copy = document.querySelector('.assistant-copy');
  const subtitles = $('subtitles'), reply = $('subtitle-reply'), more = $('subtitle-more');
  let exchange = null, sync = null, syncTimer = 0, fadeTimer = 0;
  function showSubtitles(on) {
    copy.dataset.view = on ? 'subtitles' : 'greeting';
    subtitles.setAttribute('aria-hidden', String(!on));
    subtitles.inert = !on;
    $('status-title').setAttribute('aria-hidden', String(on));
  }
  function clearFade() { clearTimeout(fadeTimer); fadeTimer = 0; }
  function readingReply() {
    return (!sync && (exchange?.previewClipped || exchange?.entry?.artifact))
      || subtitles.matches(':hover') || subtitles.contains(document.activeElement);
  }
  function refreshReplyAccess() {
    if (!exchange?.entry) return;
    const clipped = reply.scrollHeight > reply.clientHeight + 1;
    if (!sync) exchange.previewClipped = clipped;
    more.hidden = !(clipped || exchange.previewClipped || exchange.entry.artifact);
    if (readingReply()) clearFade();
  }
  // Subtítulos como en cine: bloques de hasta dos líneas (~46 caracteres cada una). Una oración
  // larga se parte en el punto más natural y parejo: tras «;» «:» o «,», o antes de una conjunción;
  // nunca dentro de un paréntesis o comillas, ni dejando un artículo o preposición al final.
  const MAX_SEGMENT = 92;
  const JOINERS = /^(?:y|e|o|u|ni|que|pero|porque|pues|aunque|sino|para|donde|cuando|mientras|como|ya|lo|si)$/i;
  const WEAK_END = /^(?:el|la|los|las|un|una|unos|unas|de|del|en|a|al|con|por|para|y|e|o|u|que|su|sus|lo|se|sin|sobre|entre|ya|muy|más|no)$/i;
  // «100 %» no se parte entre dos líneas: espacio que no separa entre el número y el signo.
  function keepUnits(text) { return String(text).replace(/(\d) %/g, '$1 %'); }
  function cleanSpoken(text) {
    return String(text).replace(/\*\*|__|`/g, '').replace(/^\s*(?:#+|[-*•]|\d+[.)])\s+/gm, '').replace(/\s+/g, ' ').trim();
  }
  function chunkSentence(sentence) {
    if (sentence.length <= MAX_SEGMENT) return [sentence];
    const tokens = sentence.match(/\([^)]*\)\S*|«[^»]*»\S*|“[^”]*”\S*|"[^"]*"\S*|\S+/g) || [sentence];
    const pieces = Math.ceil(sentence.length / MAX_SEGMENT), target = sentence.length / pieces;
    let best = -1, bestScore = -Infinity, left = 0;
    for (let i = 0; i < tokens.length - 1; i++) {
      left += (i ? 1 : 0) + tokens[i].length;
      if (left > MAX_SEGMENT) break;
      const word = tokens[i].replace(/[^\p{L}\p{N}]/gu, ''), next = tokens[i + 1];
      let score = -Math.abs(left - target) / 3;
      if (/[;:]$/.test(tokens[i])) score += 30;
      else if (/,$/.test(tokens[i])) score += 20;
      else if (/[)»”"]$/.test(tokens[i])) score += 6;
      if (JOINERS.test(next.replace(/[^\p{L}]/gu, ''))) score += 12;
      if (WEAK_END.test(word)) score -= 40;
      if (left < 24 || sentence.length - left - 1 < 24) score -= 25;  // sin colas de dos palabras
      if (score > bestScore) { bestScore = score; best = i; }
    }
    if (best < 0) return [sentence];
    const head = tokens.slice(0, best + 1).join(' '), tail = tokens.slice(best + 1).join(' ');
    return [head, ...chunkSentence(tail)];
  }
  function splitSentences(text) {
    // Fin de oración solo si sigue mayúscula, número o signo de apertura: «S.A. de C.V.» no corta.
    const sentences = cleanSpoken(text).split(/(?<=[.!?…][»”"')\]]*)\s+(?=[¿¡«"“(\p{Lu}\p{N}])/u).filter(Boolean);
    return sentences.flatMap(chunkSentence).map(keepUnits);
  }
  function estimate(sentence) { return Math.max(900, sentence.length / CHARS_PER_SECOND * 1000) + 250; }
  function showUserLine(text) {
    clearFade();
    stopSync();
    exchange = {entry: null, sentences: [], shown: 0, pending: false};
    $('subtitle-user').textContent = text;
    reply.replaceChildren();
    more.hidden = true;
    showSubtitles(true);
  }
  function showReply(entry) {
    clearFade();
    stopSync();
    if (!exchange || exchange.entry) { exchange = {}; $('subtitle-user').textContent = ''; }
    Object.assign(exchange, {entry, sentences: splitSentences(entry.text), shown: 0, pending: true, previewClipped: false});
    reply.replaceChildren();
    more.hidden = true;
    showSubtitles(true);
  }
  // Mientras Helio habla, solo se ve la oración que está diciendo; cada una reemplaza a la anterior.
  function showSegment(index) {
    index = Math.min(index, exchange.sentences.length - 1);
    if (index < 0) return;
    const span = document.createElement('span');
    span.textContent = exchange.sentences[index];
    reply.replaceChildren(span);
    exchange.shown = index + 1;
    refreshReplyAccess();
  }
  function showWholeReply() {
    reply.textContent = exchange.sentences.join(' ');
    exchange.shown = exchange.sentences.length;
    refreshReplyAccess();
  }
  function startSync() {
    // Medir la respuesta completa antes de mostrar el primer bloque de voz.
    showWholeReply();
    const now = performance.now();
    sync = {index: 0, start: now + START_LATENCY, voiceSeen: false, heard: false, lastVoice: 0, estimateOnly: false};
    showSegment(0);
    clearInterval(syncTimer);
    syncTimer = setInterval(tickSync, 80);
  }
  function tickSync() {
    if (!sync || !exchange) return;
    const now = performance.now(), sentences = exchange.sentences;
    // Con la ventana sin foco el sondeo es lento y el nivel no sirve para detectar pausas.
    const meterUsable = focused && !sync.estimateOnly;
    if (meterUsable && audioLevel > .08) {
      if (!sync.voiceSeen && sync.index === 0) sync.start = now;
      sync.voiceSeen = sync.heard = true;
      sync.lastVoice = now;
    }
    if (sync.index >= sentences.length - 1) return;
    const elapsed = now - sync.start, expected = estimate(sentences[sync.index]);
    let advance = false;
    if (meterUsable && sync.voiceSeen) {
      const pause = sync.heard && audioLevel < .04 && now - sync.lastVoice >= PAUSE_MS;
      if (pause && elapsed >= expected * .5) advance = true;
      else if (elapsed >= expected * 1.25) { advance = true; sync.estimateOnly = true; }
    } else advance = elapsed >= expected;
    if (advance) {
      sync.index++;
      sync.start = now;
      sync.heard = false;
      showSegment(sync.index);
    }
  }
  function stopSync() { clearInterval(syncTimer); syncTimer = 0; sync = null; }
  function finishReply() {
    stopSync();
    if (!exchange?.entry) return;
    exchange.pending = false;
    showWholeReply();
  }
  function syncSubtitles() {
    if (exchange?.pending) {
      exchange.pending = false;
      if (state === 'speaking') startSync(); else finishReply();
    } else if (sync && state !== 'speaking') finishReply();
    if (state === 'thinking' || state === 'speaking' || readingReply()) clearFade();
    else if (copy.dataset.view === 'subtitles' && !fadeTimer) {
      fadeTimer = setTimeout(() => {
        fadeTimer = 0;
        if (state !== 'thinking' && state !== 'speaking' && !readingReply()) showSubtitles(false);
      }, FADE_AFTER);
    }
  }
  more.onclick = () => {
    const entry = exchange?.entry;
    if (!entry) return;
    openText(entry.artifact || {title: 'Respuesta completa', meta: 'Helio · ' + timeLabel(entry.time), text: entry.text}, true);
  };
  // Recalcular al cambiar el ancho o cargar la tipografía, sin reiniciar el audio ni el texto leído.
  new ResizeObserver(() => { refreshReplyAccess(); syncSubtitles(); }).observe(reply);
  document.fonts.ready.then(refreshReplyAccess);
  subtitles.addEventListener('pointerenter', clearFade);
  subtitles.addEventListener('pointerleave', syncSubtitles);
  subtitles.addEventListener('focusin', clearFade);
  subtitles.addEventListener('focusout', () => setTimeout(syncSubtitles, 0));

  // ---------- Paneles laterales ----------
  let openPanel = null, panelTrigger = null, activeText = null;
  function openPanelById(id, moveFocus) {
    if (openPanel && openPanel.id !== id) closePanel(false);
    const panel = $(id);
    if (openPanel !== panel) panelTrigger = document.activeElement;
    panel.classList.add('open');
    panel.inert = false;
    openPanel = panel;
    $('panel-scrim').hidden = false;
    $('history-button').setAttribute('aria-expanded', String(id === 'history-panel'));
    updateShift();
    if (moveFocus) panel.querySelector('[data-panel-close]').focus({preventScroll: true});
  }
  function closePanel(restoreFocus = true) {
    if (!openPanel) return;
    const panel = openPanel;
    panel.classList.remove('open');
    panel.inert = true;
    openPanel = null;
    $('panel-scrim').hidden = true;
    $('history-button').setAttribute('aria-expanded', 'false');
    updateShift();
    if (restoreFocus && panel.contains(document.activeElement)) panelTrigger?.focus?.({preventScroll: true});
  }
  // Desplaza el escenario lo justo para que galaxia e indicador no queden bajo el panel,
  // sin sacar por la izquierda la galaxia ni la barra de entrada. En ventanas anchas es leve.
  function updateShift() {
    const stage = $('stage');
    if (!openPanel) { stage.style.setProperty('--shift', '0px'); return; }
    const current = parseFloat(stage.style.getPropertyValue('--shift')) || 0;
    const panelWidth = openPanel.offsetWidth;
    const right = Math.max(innerWidth / 2 + galaxyRadius() * 1.05,
                           document.querySelector('.voice-toggle').getBoundingClientRect().right - current);
    const needed = right + 24 - (innerWidth - panelWidth);
    const halfContent = Math.max(galaxyRadius() + 8, $('composer').offsetWidth / 2 + 24);
    const limit = Math.max(0, innerWidth / 2 - halfContent);
    stage.style.setProperty('--shift', -Math.round(Math.min(limit, Math.max(0, needed))) + 'px');
  }
  function toggleHistory() {
    if (openPanel?.id === 'history-panel') closePanel(); else openPanelById('history-panel', true);
  }
  function deriveTitle(text, mode) {
    const first = String(text).split('\n').map(line => line.trim()).find(Boolean) || '';
    const clean = first.replace(/^#+\s*|^tema:\s*/i, '').replace(/[*`]|(?<![^\W_])_+|_+(?![^\W_])/gu, '').replace(/:$/, '').trim();
    if (clean && clean.length <= 72 && String(text).trim().includes('\n')) return clean;
    return /creaci/i.test(String(mode)) ? 'Borrador' : 'Respuesta completa';
  }
  // Markdown del texto completo -> nodos DOM (nunca innerHTML: el texto viene del modelo).
  // Títulos, párrafos, listas, tablas, bloques de código, citas, **negrita** y `código`.
  function inlineMarkdown(text) {
    const fragment = document.createDocumentFragment();
    for (const part of String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/)) {
      if (!part) continue;
      if (/^\*\*[^*]+\*\*$/.test(part)) { const strong = document.createElement('strong'); strong.append(linkSources(part.slice(2, -2))); fragment.append(strong); }
      else if (/^`[^`]+`$/.test(part)) { const code = document.createElement('code'); code.textContent = part.slice(1, -1); fragment.append(code); }
      else fragment.append(linkSources(part));
    }
    return fragment;
  }
  function renderMarkdown(text) {
    const root = document.createDocumentFragment();
    const lines = String(text).replace(/\r\n?/g, '\n').split('\n');
    const cells = line => line.trim().replace(/^\||\|$/g, '').split('|').map(cell => cell.trim());
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { i++; continue; }
      if (/^\s*```/.test(line)) {
        const body = [];
        for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) body.push(lines[i]);
        i++;
        const pre = document.createElement('pre');
        pre.textContent = body.join('\n');
        root.append(pre);
        continue;
      }
      const heading = line.match(/^\s*(#{1,6})\s+(.*)$/);
      if (heading) {
        const level = Math.min(heading[1].length, 3);
        const node = document.createElement(['h3', 'h4', 'h5'][level - 1]);
        node.append(inlineMarkdown(heading[2].replace(/\s+#+\s*$/, '')));
        root.append(node);
        i++;
        continue;
      }
      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        const table = document.createElement('table');
        const head = table.createTHead().insertRow();
        for (const cell of cells(line)) { const th = document.createElement('th'); th.append(inlineMarkdown(cell)); head.append(th); }
        const tbody = table.createTBody();
        for (i += 2; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) {
          const row = tbody.insertRow();
          for (const cell of cells(lines[i])) row.insertCell().append(inlineMarkdown(cell));
        }
        const wrap = document.createElement('div');
        wrap.className = 'table-wrap';
        wrap.append(table);
        root.append(wrap);
        continue;
      }
      const bullet = /^\s*[-*•]\s+/, numbered = /^\s*\d+[.)]\s+/;
      if (bullet.test(line) || numbered.test(line)) {
        const ordered = numbered.test(line) && !bullet.test(line);
        const pattern = ordered ? numbered : bullet;
        const list = document.createElement(ordered ? 'ol' : 'ul');
        for (; i < lines.length && pattern.test(lines[i]); i++) {
          const item = document.createElement('li');
          item.append(inlineMarkdown(lines[i].replace(pattern, '')));
          list.append(item);
        }
        root.append(list);
        continue;
      }
      if (/^\s*>/.test(line)) {
        const quote = document.createElement('blockquote');
        const body = [];
        for (; i < lines.length && /^\s*>/.test(lines[i]); i++) body.push(lines[i].replace(/^\s*>\s?/, ''));
        quote.append(inlineMarkdown(body.join(' ')));
        root.append(quote);
        continue;
      }
      const paragraph = document.createElement('p');
      for (let first = true; i < lines.length && lines[i].trim() && !/^\s*(#{1,6}\s|```|[-*•]\s|\d+[.)]\s|>|\|)/.test(lines[i]); i++, first = false) {
        if (!first) paragraph.append(document.createElement('br'));
        paragraph.append(inlineMarkdown(lines[i]));
      }
      if (!paragraph.childNodes.length) { paragraph.append(inlineMarkdown(line)); i++; }
      root.append(paragraph);
    }
    return root;
  }
  function openText(doc, moveFocus) {
    activeText = doc;
    $('text-title').textContent = doc.title;
    $('text-meta').textContent = doc.meta || '';
    $('artifact').replaceChildren(renderMarkdown(doc.text));
    $('artifact').parentElement.scrollTop = 0;
    updateSaveButton();
    openPanelById('text-panel', moveFocus);
  }
  function updateSaveButton() {
    const saved = activeText?.savedAs;
    $('save-button').disabled = !!saved;
    $('save-button').lastChild.textContent = saved ? 'Guardado' : 'Guardar en Mis archivos';
    $('save-button').title = saved ? 'fase5/resultados/' + saved : '';
  }
  document.querySelectorAll('[data-panel-close]').forEach(b => b.onclick = () => closePanel());
  $('panel-scrim').onclick = () => closePanel();
  $('history-button').onclick = toggleHistory;

  async function action(name,payload={}){if(!bridgeReady){toast('Vista previa visual. Abran Helio para usar el asistente.');return}try{const result=await pywebview.api.action(name,payload);if(result?.error)toast(result.error);return result}catch(e){toast('No se pudo conectar con Helio. '+e.message)}}
  function showSnapshot(s) {
    lastReal = s;
    preview = !!s.preview;
    $('listen-button').disabled = !s.ready && !s.suspended;
    $('send-button').disabled = !s.ready || s.busy;
    $('speech-toggle').checked = s.speech_enabled;
    $('speech-label').textContent = s.speech_enabled ? 'Voz activada' : 'Voz desactivada';
    $('tech-status').textContent = s.suspended ? 'En pausa · modelo apagado'
      : preview ? 'Vista previa · sin audio'
      : !s.ready && s.state !== 'error' ? (s.status || 'Preparando Helio…')
      : s.latency_ms != null ? `Última respuesta: ${(s.latency_ms / 1000).toFixed(1)} s` : '';
    applyPower(!!s.suspended);
    // Contenido largo: el controlador lo señala con selected_tab. No se abre solo: queda en el Historial
    // y en «Ver completo» bajo los subtítulos, para abrirlo cuando el equipo quiera.
    if (s.selected_tab && s.artifact) {
      const entry = lastReply();
      const doc = {title: deriveTitle(s.artifact, s.mode), meta: modeLabel(s.mode) + ' · ' + timeLabel(new Date()), text: s.artifact};
      if (entry) attachArtifact(entry, doc);
      if (exchange && exchange.entry === entry && !exchange.pending) refreshReplyAccess();
    }
    if (simulation) return;
    $('hud-mode').textContent = footerMode(s.mode);
    if (suspendedUI) return;
    if (state !== s.state) setState(s.state);
    // Listening denotes the voice session, which stays enabled while answering.
    updateListeningControl(s.listening);
    setAudioLevel(s.audio_level || 0);
    const actionableDetail = /^(No se pudo|Audio:|El cálculo local sigue en curso)/.test(s.detail || '');
    notice(s.state === 'error' ? s.detail || s.status || 'Revisen la configuración de audio.' : actionableDetail ? s.detail : '');
    $('listen-button').title = s.ready ? '' : 'El motor local se está preparando.';
  }
  async function poll() {
    if (!bridgeReady) return;
    try {
      const update = await pywebview.api.get_updates(cursor);
      if (update) {
        if (update.restored) restoreSession(update.restored);
        for (const m of update.messages || []) { addMessage(m); cursor = Math.max(cursor, m.id); }
        if (update.snapshot) showSnapshot(update.snapshot);
        syncSubtitles();
      }
    } catch (e) {
      if (!simulation) { setState('error'); notice('Se perdió la conexión con la aplicación.'); }
    }
    setTimeout(poll, focused ? (state === 'idle' ? 250 : 90) : 1000);
  }

  // ---------- Simulación (F2) ----------
  const demos = {
    short: {user: '¿Qué detecta la regla D9?',
      reply: 'La D9 marca facturas con margen exactamente de 100 %. Es señal de un costo no configurado o registrado en otra transacción, no de rentabilidad real. Fuente: REGLA-D09.'},
    long: {user: 'Modo creación: redacta una propuesta breve para automatizar el reporte semanal de cobranza.',
      reply: 'Preparé el borrador de la propuesta. Incluye objetivo, alcance, fuentes de datos, un calendario de tres semanas y los riesgos principales. Conviene validar los supuestos de conciliación con finanzas antes de presentarla al comité.',
      mode: 'CREACION · v1',
      artifact: '# Propuesta: automatización del reporte semanal de cobranza\n\n' +
        '## Objetivo\nReducir de cuatro horas a quince minutos la preparación del reporte semanal, con datos consistentes y trazables.\n\n' +
        '## Alcance\n- Extracción automática de facturas y pagos.\n- Conciliación por cliente y antigüedad de saldo.\n- Tablero con vencimientos, recuperación y alertas.\n\n' +
        '## Calendario\n1. Semana 1: consultas y validación de datos con finanzas.\n2. Semana 2: modelo de datos y tablero.\n3. Semana 3: pruebas en paralelo y entrega.\n\n' +
        '## Riesgos\n- Diferencias de criterio en la conciliación. [PENDIENTE: confirmar con finanzas]\n- Accesos a las fuentes de datos.\n\n' +
        '## Indicadores de éxito\n| Indicador | Hoy | Meta |\n|---|---|---|\n| Tiempo de preparación | 4 h | 15 min |\n| Facturas conciliadas | **No disponible** | 100 % |\n\n' +
        '## Siguiente paso\nAgendar una sesión de 30 minutos con finanzas para validar supuestos.'}
  };
  let simTimers = [], simLevelTimer = 0;
  function simLater(ms, callback) { simTimers.push(setTimeout(callback, ms)); }
  function clearSim() { simTimers.forEach(clearTimeout); simTimers = []; clearInterval(simLevelTimer); simLevelTimer = 0; }
  // Envolvente de voz simulada: sonido por frase y una pausa entre frases, como la voz de Windows.
  function simulateVoice(sentences, done) {
    const amplitude = Number($('debug-level').value);
    const segments = [];
    let t = 500;
    for (const sentence of sentences) { const length = estimate(sentence) * .85; segments.push([t, t + length]); t += length + 380; }
    const startedAt = performance.now();
    clearInterval(simLevelTimer);
    simLevelTimer = setInterval(() => {
      const now = performance.now() - startedAt;
      const voiced = segments.some(([a, b]) => now >= a && now < b);
      setAudioLevel(voiced ? amplitude * (.65 + Math.random() * .35) : 0);
      if (now >= t) { clearInterval(simLevelTimer); simLevelTimer = 0; setAudioLevel(0); done(); }
    }, 55);
  }
  function runDemo(kind) {
    const demo = demos[kind];
    clearSim();
    closePanel(false);
    simulation = true;
    notice();
    setAudioLevel(0);
    addMessage({who: 'EQUIPO', text: demo.user});
    setState('thinking');
    simLater(1400, () => {
      const entry = addMessage({who: 'HELIO', text: demo.reply});
      $('hud-mode').textContent = footerMode(demo.mode);
      if (demo.artifact) {
        const doc = {title: deriveTitle(demo.artifact, demo.mode), meta: modeLabel(demo.mode) + ' · ' + timeLabel(entry.time), text: demo.artifact};
        attachArtifact(entry, doc);
      }
      setState('speaking');
      simulateVoice(exchange.sentences, () => setState('idle'));
    });
  }
  function simulate(next) {
    clearSim();
    simulation = true;
    notice();
    setState(next);
    setAudioLevel(['listening','speaking'].includes(next) ? $('debug-level').value : 0);
  }
  function leaveSimulation() {
    clearSim();
    simulation = false;
    setAudioLevel(0);
    if (lastReal) showSnapshot(lastReal);
    else { setState('idle'); notice(); $('hud-mode').textContent = ''; }
  }
  function interrupt(){if(simulation){clearSim();simulate('error');setTimeout(()=>simulate('idle'),750);return}action('interrupt');setState('error');setTimeout(()=>{if(lastReal&&!simulation)showSnapshot(lastReal)},650)}

  // ---------- Controles ----------
  // ---------- Energía: pausar, reiniciar, apagar ----------
  // En pausa el backend apaga el modelo; aquí se congela la galaxia (igual que sin foco)
  // y solo queda Reanudar. La conversación y el Historial siguen en memoria.
  let suspendedUI = false;
  const greeting = $('status-title').textContent;
  const suspendItem = document.querySelector('[data-power="suspend"]');
  function applyPower(suspended) {
    if (suspendedUI === suspended) return;
    suspendedUI = suspended;
    document.body.dataset.power = suspended ? 'suspended' : 'on';
    $('status-title').textContent = suspended ? 'Helio en pausa.' : greeting;
    $('suspend-label').textContent = suspended ? 'Reanudar' : 'Pausar';
    $('suspend-hint').textContent = suspended ? 'Vuelve a cargar el modelo y sigue donde quedó.' : 'Libera memoria. La conversación se conserva.';
    suspendItem.querySelector('use').setAttribute('href', suspended ? '#i-play' : '#i-pause');
    $('message-input').disabled = suspended;
    $('message-input').placeholder = suspended ? 'Helio está en pausa' : 'Escriban un mensaje…';
    if (suspended) {
      clearSim();
      finishReply();
      clearFade();
      showSubtitles(false);
      setAudioLevel(0);
      notice();
      setVoiceButton('Reanudar', '#i-play');
      $('listen-button').setAttribute('aria-pressed', 'false');
      $('listen-button').disabled = false;
      updateCoreLabel('EN PAUSA');
    } else {
      updateCoreLabel(labels[state]);
      updateListeningControl(state === 'listening');
    }
    focusChange();
  }
  function togglePowerMenu(open = $('power-menu').hidden) {
    $('power-menu').hidden = !open;
    $('power-button').setAttribute('aria-expanded', String(open));
    if (!open) return;
    const blocked = !suspendedUI && !!lastReal && (lastReal.busy || !lastReal.ready);
    suspendItem.disabled = blocked;
    suspendItem.title = blocked ? 'Disponible cuando Helio termine de cargar o de responder.' : '';
    (blocked ? document.querySelector('[data-power="restart"]') : suspendItem).focus({preventScroll: true});
  }
  async function power(mode) {
    togglePowerMenu(false);
    if (mode === 'suspend' && suspendedUI) mode = 'resume';
    if (!bridgeReady) {
      if (mode === 'restart' || mode === 'shutdown') { toast('Vista previa visual: no hay un programa que ' + (mode === 'restart' ? 'reiniciar.' : 'apagar.')); return; }
      if (mode === 'suspend') { simulation = false; setState('idle'); }
      applyPower(mode === 'suspend');
      return;
    }
    const payload = {mode};
    if (mode === 'restart') {
      payload.session = history.map(entry => ({who: entry.who, text: entry.text, time: entry.time.toISOString(),
        artifact: entry.artifact ? {title: entry.artifact.title, meta: entry.artifact.meta, text: entry.artifact.text} : null}));
    }
    if (mode === 'restart' || mode === 'shutdown') toast(mode === 'restart' ? 'Reiniciando Helio…' : 'Apagando Helio…');
    await action('power', payload);
  }
  function restoreSession(entries) {
    if (!entries.length) return;
    for (const item of entries) {
      const time = new Date(item.time);
      const entry = {who: item.who, text: item.text, time: isNaN(time) ? new Date() : time, artifact: null, el: null};
      history.push(entry);
      renderHistoryEntry(entry);
      if (item.artifact) attachArtifact(entry, item.artifact);
    }
    const note = {who: 'SISTEMA', text: 'Helio se reinició. Conversación restaurada.', time: new Date(), artifact: null, el: null};
    history.push(note);
    renderHistoryEntry(note);
    toast('Helio se reinició. El Historial se conservó.');
  }
  function toggleOptionsMenu(open = $('options-menu').hidden) {
    $('options-menu').hidden = !open;
    $('menu-button').setAttribute('aria-expanded', String(open));
    if (open) document.querySelector('#options-menu [role="menuitem"]').focus({preventScroll: true});
  }
  $('menu-button').onclick = () => toggleOptionsMenu();
  // Captura: se cierra el menú y el foco vuelve a ⋮ antes de abrir el panel o diálogo elegido.
  $('options-menu').addEventListener('click', e => {
    if (!e.target.closest('[role="menuitem"]')) return;
    toggleOptionsMenu(false);
    $('menu-button').focus({preventScroll: true});
  }, true);
  $('power-button').onclick = () => togglePowerMenu();
  document.querySelectorAll('[data-power]').forEach(item => item.onclick = () => power(item.dataset.power));
  document.addEventListener('pointerdown', e => {
    if (!$('power-menu').hidden && !e.target.closest('#power-menu, #power-button')) togglePowerMenu(false);
    if (!$('options-menu').hidden && !e.target.closest('#options-menu, #menu-button')) toggleOptionsMenu(false);
  });

  $('listen-button').onclick=()=>{if(suspendedUI){power('resume');return}if(preview||!bridgeReady){simulate(state==='listening'?'idle':'listening');return}action('listen')};$('interrupt-button').onclick=interrupt;
  $('composer').onsubmit=e=>{e.preventDefault();const text=$('message-input').value.trim();if(!text)return;if(lastReal?.busy){toast('Esperen a que termine la respuesta.');return}if(preview){addMessage({who:'EQUIPO',text});syncSubtitles();toast('Vista previa: no se envió al modelo.')}else action('send',{text});$('message-input').value='';$('message-input').style.height='auto'};
  $('message-input').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('composer').requestSubmit()}});$('message-input').addEventListener('input',e=>{e.target.style.height='auto';e.target.style.height=Math.min(e.target.scrollHeight,96)+'px'});
  document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{closePanel(false);$('message-input').value=b.dataset.prompt;$('message-input').focus()});
  $('speech-toggle').onchange=e=>{$('speech-label').textContent=e.target.checked?'Voz activada':'Voz desactivada';action('speech',{enabled:e.target.checked})};
  $('copy-button').onclick=async()=>{const text=activeText?.text||'';try{await navigator.clipboard.writeText(text);toast('Texto completo copiado.')}catch{const temp=document.createElement('textarea');temp.value=text;temp.style.position='fixed';temp.style.opacity=0;document.body.append(temp);temp.select();const ok=document.execCommand('copy');temp.remove();toast(ok?'Texto completo copiado.':'No se pudo copiar. Seleccionen el texto para copiarlo.')}};
  $('save-button').onclick = async () => {
    const doc = activeText;
    if (!doc) return;
    if (preview || !bridgeReady) { toast('Vista previa: no se guardó el archivo.'); return; }
    $('save-button').disabled = true;
    const result = await action('save_result', {title: doc.title, text: doc.text});
    if (result?.ok) { doc.savedAs = result.name; toast('Guardado en Mis archivos: ' + result.name); }
    if (activeText === doc) updateSaveButton();
  };

  // Mis archivos: conocimiento (memoria) y resultados guardados, en carpetas separadas.
  async function loadResults() {
    const list = $('results-list');
    list.replaceChildren();
    $('results-empty').textContent = 'Consultando…';
    $('results-empty').hidden = false;
    const result = bridgeReady ? await action('list_results') : null;
    const files = result?.files || [];
    for (const file of files) {
      const item = document.createElement('button');
      item.type = 'button';
      const label = document.createElement('div');
      label.textContent = file.name.replace(/\.md$/, '');
      const date = document.createElement('small');
      date.textContent = new Date(file.modified * 1000).toLocaleString('es-SV', {dateStyle: 'medium', timeStyle: 'short'});
      label.append(date);
      const code = document.createElement('code');
      code.textContent = '.md';
      item.append(label, code);
      item.onclick = () => openResult(file.name);
      list.append(item);
    }
    $('results-empty').textContent = !bridgeReady ? 'Vista previa visual.' : 'Aún no hay resultados guardados.';
    $('results-empty').hidden = files.length > 0;
  }
  async function openResult(name) {
    if (preview || !bridgeReady) { toast('Vista previa: no se abrió el archivo.'); return; }
    await action('open_result', {name});
  }
  async function loadMaster() {
    const list = $('master-list');
    list.replaceChildren();
    $('master-empty').textContent = 'Consultando…';
    $('master-empty').hidden = false;
    const result = bridgeReady ? await action('list_master') : null;
    const files = result?.files || [];
    for (const file of files) {
      const item = document.createElement('button');
      item.type = 'button';
      const label = document.createElement('div');
      label.textContent = file.name.replace(/^\d+_/, '').replace(/\.(md|csv)$/i, '').replace(/_/g, ' ');
      const detail = document.createElement('small');
      const unit = /\.csv$/i.test(file.name) ? 'filas' : 'bloques';
      detail.textContent = (file.blocks == null ? 'No se pudo leer' : `${file.blocks} ${unit}`) + ` · ${Math.max(1, Math.round(file.size / 1024))} KB`;
      label.append(detail);
      const code = document.createElement('code');
      code.textContent = file.name;
      item.append(label, code);
      item.onclick = () => {
        if (preview || !bridgeReady) { toast('Vista previa: no se abrió el archivo.'); return; }
        action('open_master', {name: file.name});
      };
      list.append(item);
    }
    $('master-empty').textContent = !bridgeReady ? 'Vista previa visual.' : 'Aún no hay base maestra en fase5/conocimiento/master_database.';
    $('master-empty').hidden = files.length > 0;
  }
  async function loadData() {
    const list = $('data-list');
    list.replaceChildren();
    $('data-empty').textContent = 'Consultando…';
    $('data-empty').hidden = false;
    const result = bridgeReady ? await action('list_data') : null;
    const files = result?.files || [];
    for (const file of files) {
      const item = document.createElement('button');
      item.type = 'button';
      const label = document.createElement('div');
      label.textContent = file.name.replace(/\.(xlsx|csv)$/i, '').replace(/_/g, ' ');
      const detail = document.createElement('small');
      detail.textContent = 'Actualizado ' + new Date(file.modified * 1000).toLocaleString('es-SV', {dateStyle: 'medium', timeStyle: 'short'}) + ` · ${Math.max(1, Math.round(file.size / 1024))} KB`;
      label.append(detail);
      const code = document.createElement('code');
      code.textContent = file.name;
      item.append(label, code);
      item.onclick = () => {
        if (preview || !bridgeReady) { toast('Vista previa: no se abrió el archivo.'); return; }
        action('open_data', {name: file.name});
      };
      list.append(item);
    }
    $('data-empty').textContent = !bridgeReady ? 'Vista previa visual.' : 'Aún no hay archivos en fase5/conocimiento/datos.';
    $('data-empty').hidden = files.length > 0;
  }
  async function loadUnanswered() {
    const list = $('unanswered-list');
    list.replaceChildren();
    $('unanswered-empty').textContent = 'Consultando…';
    $('unanswered-empty').hidden = false;
    const result = bridgeReady ? await action('list_unanswered') : null;
    const rows = result?.top || [];
    for (const row of rows) {
      const item = document.createElement('div');
      const label = document.createElement('div');
      label.textContent = row.question;
      const detail = document.createElement('small');
      detail.textContent = row.reason + (row.last ? ' · ' + row.last : '');
      label.append(detail);
      const times = document.createElement('code');
      times.textContent = row.times === 1 ? '1 vez' : `${row.times} veces`;
      item.append(label, times);
      list.append(item);
    }
    const more = (result?.count || 0) - rows.length;
    $('unanswered-empty').textContent = !bridgeReady ? 'Vista previa visual.'
      : rows.length ? `Y ${more} más en la lista.` : 'Todavía no hay preguntas sin respuesta.';
    $('unanswered-empty').hidden = rows.length > 0 && more <= 0;
    $('unanswered-open').disabled = bridgeReady && !rows.length;
  }
  $('unanswered-open').onclick = async () => {
    if (preview || !bridgeReady) { toast('Vista previa: no se abrió la lista.'); return; }
    const result = await action('open_unanswered');
    if (result?.error) toast(result.error);
  };
  $('files-button').onclick=()=>{$('files-dialog').showModal();loadMaster();loadData();loadUnanswered();loadResults()};
  document.querySelectorAll('[data-open-folder]').forEach(b=>b.onclick=()=>{if(preview||!bridgeReady){toast('Vista previa: no se abrió la carpeta.');return}action('files',{folder:b.dataset.openFolder})});
  document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
  $('audio-button').onclick=async()=>{$('audio-dialog').showModal();$('audio-note').textContent='Consultando dispositivos locales…';const info=await action('audio_options');if(!info){$('audio-note').textContent='Vista previa visual.';return}for(const [id,values,key,label] of [['device-select',info.devices||[],'index','name'],['voice-select',info.voices||[],'name','name']]){const select=$(id);select.length=1;for(const entry of values){const option=document.createElement('option');option.value=entry[key];option.textContent=entry[label];select.append(option)}select.value=String(info.settings?.[id==='device-select'?'device':'voice_name']??'')}$('auto-listen').checked=!!info.settings?.auto_listen;$('audio-note').textContent=info.error||'Reconocimiento local en español.'};
  $('audio-form').onsubmit=async e=>{e.preventDefault();await action('audio_save',{device:$('device-select').value===''?null:Number($('device-select').value),voice_name:$('voice-select').value||null,auto_listen:$('auto-listen').checked});$('audio-dialog').close()};
  // Esc: un diálogo lo cierra el navegador; un panel abierto se cierra; si no hay nada abierto, interrumpe (en reposo no hace nada).
  document.addEventListener('keydown',e=>{if(e.key==='F2'){e.preventDefault();$('debug-panel').hidden=!$('debug-panel').hidden;if($('debug-panel').hidden)leaveSimulation()}else if(e.key==='Escape'){if(document.querySelector('dialog[open]'))return;e.preventDefault();if(!$('options-menu').hidden){toggleOptionsMenu(false);$('menu-button').focus()}else if(!$('power-menu').hidden){togglePowerMenu(false);$('power-button').focus()}else if(openPanel)closePanel();else if(!suspendedUI&&state!=='idle')interrupt()}});
  document.querySelectorAll('.debug-states [data-state]').forEach(b=>b.onclick=()=>simulate(b.dataset.state));$('debug-level').oninput=e=>{if(simulation&&!simLevelTimer)setAudioLevel(e.target.value)};
  $('debug-short').onclick=()=>runDemo('short');$('debug-long').onclick=()=>runDemo('long');$('debug-history').onclick=toggleHistory;
  $('debug-interrupt').onclick=()=>{clearSim();simulate('error');setTimeout(()=>simulate('idle'),750)};$('debug-live').onclick=leaveSimulation;$('debug-close').onclick=()=>{$('debug-panel').hidden=true;leaveSimulation()};
  document.addEventListener('pointermove',e=>{pointer={x:e.clientX/innerWidth-.5,y:e.clientY/innerHeight-.5}});
  // Se pausa solo si la ventana está oculta (minimizada) o Helio en pausa; sin foco pero visible, sigue animando.
  function focusChange(){focused=!document.hidden&&!suspendedUI;document.body.classList.toggle('window-blurred',!focused);if(!focused){cancelAnimationFrame(raf);raf=0;coreFade?.cancel()}else if(reduced.matches)render(performance.now(),true);else startRendering()}
  addEventListener('blur',focusChange);addEventListener('focus',focusChange);document.addEventListener('visibilitychange',focusChange);reduced.addEventListener('change',()=>{coreFade?.cancel();cancelAnimationFrame(raf);raf=0;if(reduced.matches)render(performance.now(),true);else startRendering()});new ResizeObserver(()=>{resize();layoutCore()}).observe(canvas.parentElement);addEventListener('resize',()=>{resize();layoutCore()});
  async function extractPalette(){const img=$('brand-logo');try{await img.decode();const c=document.createElement('canvas');c.width=96;c.height=Math.max(1,Math.round(96*img.naturalHeight/img.naturalWidth));const x=c.getContext('2d',{willReadFrequently:true});x.drawImage(img,0,0,c.width,c.height);const data=x.getImageData(0,0,c.width,c.height).data,bins=new Map();for(let i=0;i<data.length;i+=4){const rgb=[data[i],data[i+1],data[i+2]],max=Math.max(...rgb),min=Math.min(...rgb);if(data[i+3]<180||max-min<35||max<65)continue;const key=rgb.map(v=>Math.round(v/24)*24).join(',');bins.set(key,(bins.get(key)||0)+1)}const dominant=[...bins].sort((a,b)=>b[1]-a[1]);if(dominant.length){const rgb=dominant[0][0].split(',').map(v=>Math.min(255,+v));palette.gold=rgb;document.documentElement.style.setProperty('--primario',`rgb(${rgb})`);document.documentElement.style.setProperty('--solar-rgb',rgb.join(','));if(dominant[1]){palette.warm=dominant[1][0].split(',').map(v=>Math.min(255,+v));document.documentElement.style.setProperty('--secundario',`rgb(${palette.warm})`)}buildGlow()}document.documentElement.dataset.palette=dominant.length?'logo':'solar-provisional'}catch{document.documentElement.dataset.palette='solar-provisional'}}extractPalette();
  addEventListener('pywebviewready', () => { bridgeReady = true; poll(); });
  setTimeout(() => {
    if (!bridgeReady) {
      preview = true;
      $('tech-status').textContent = 'Vista previa · sin audio';
      $('listen-button').disabled = false;
      $('send-button').disabled = false;
    }
  }, 900);
  window.HelioUI={setState:window.setState,setAudioLevel:window.setAudioLevel,addMessage,receive:showSnapshot,debug:simulate,demo:runDemo,toggleHistory,closePanel,power,togglePowerMenu,toggleOptionsMenu,restoreSession,splitSubtitles:splitSentences,getMetrics:()=>({power:suspendedUI?'suspended':'on',core:$('core-state').textContent,state,particles:particleCount,focused,reducedMotion:reduced.matches,simulation,palette:document.documentElement.dataset.palette,panel:openPanel?.id||null,subtitles:copy.dataset.view,shown:exchange?.shown??0,sentences:exchange?.sentences.length??0})};
  resize();layoutCore();startRendering();
})();
