(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const labels = {idle:'EN REPOSO',listening:'ESCUCHANDO',thinking:'PENSANDO',speaking:'HABLANDO',error:'REQUIERE ATENCIÓN'};
  const params = {idle:{speed:.065,radius:1,glow:.5},listening:{speed:.13,radius:1.015,glow:.7},thinking:{speed:.65,radius:.985,glow:.85},speaking:{speed:.17,radius:1,glow:.9},error:{speed:.05,radius:.95,glow:.4}};
  let state='idle',audioLevel=0,displayLevel=0,lastReal=null,simulation=false,preview=false,bridgeReady=false,cursor=0,toastTimer,coreFade;
  let focused=true,raf=0,lastFrame=0,phase=0,elapsed=0,transitionAt=0,renderCount=0,renderCost=0,statsAt=0;
  let motion={...params.idle},target={...params.idle},width=1,height=1,ratio=1,particleCount=2400;
  const canvas=$('universe'),ctx=canvas.getContext('2d',{alpha:true}),starCanvas=$('stars'),stars=starCanvas.getContext('2d',{alpha:true});
  const palette={gold:[239,182,90],warm:[233,133,70],cyan:[126,203,208],white:[255,238,208]};
  // Androide holográfico en unidades (centro del lienzo en 0,0; de y=-.9, la coronilla, a y=1, la base). Diseño propio, no es
  // ningún robot conocido. Proporciones: cabeza de .6 × .82, hombros de 1,6 (unas 2,7 cabezas), cuello corto y hombros caídos.
  // Lo fijo (rellenos, volumen del rostro, Fresnel, líneas, bloom y luz ambiente) se dibuja una vez por tamaño en capas; cada
  // cuadro mueve la cabeza, las partículas (por grupos de color y brillo) y las luces del rostro.
  const holo={deep:[52,120,255],blue:[88,170,255],cyan:[96,224,255],ice:[205,236,255]},dark=[4,9,22];
  // Ruido suave (suma de senos de frecuencias no múltiplos): movimientos que no se repiten a la vista.
  const noise=(t,s)=>(Math.sin(t*.37+s)+.6*Math.sin(t*.83+s*2.1)+.35*Math.sin(t*1.71+s*4.3))/1.95;
  const smooth=(a,b,v)=>{const t=Math.min(1,Math.max(0,(v-a)/(b-a)));return t*t*(3-2*t)};
  const robotHead=new Path2D(),robotFace=new Path2D(),eyeShape=new Path2D(),robotEyes=new Path2D(),robotNeck=new Path2D(),robotBody=new Path2D(),robotTorso=new Path2D(),robotShell=new Path2D(),robotCircuits=new Path2D(),bodyLines=new Path2D(),robotNodes=[];
  robotHead.moveTo(0,-.862);robotHead.bezierCurveTo(.166,-.862,.3,-.745,.3,-.6);robotHead.bezierCurveTo(.3,-.5,.295,-.42,.28,-.35);robotHead.bezierCurveTo(.27,-.29,.25,-.25,.215,-.21);robotHead.bezierCurveTo(.165,-.14,.1,-.093,.05,-.08);robotHead.quadraticCurveTo(0,-.073,-.05,-.08);robotHead.bezierCurveTo(-.1,-.093,-.165,-.14,-.215,-.21);robotHead.bezierCurveTo(-.25,-.25,-.27,-.29,-.28,-.35);robotHead.bezierCurveTo(-.295,-.42,-.3,-.5,-.3,-.6);robotHead.bezierCurveTo(-.3,-.745,-.166,-.862,0,-.862);robotHead.closePath();
  robotFace.moveTo(0,-.745);robotFace.quadraticCurveTo(.18,-.745,.235,-.65);robotFace.bezierCurveTo(.255,-.56,.25,-.45,.235,-.37);robotFace.bezierCurveTo(.215,-.27,.15,-.16,.085,-.105);robotFace.bezierCurveTo(.05,-.088,-.05,-.088,-.085,-.105);robotFace.bezierCurveTo(-.15,-.16,-.215,-.27,-.235,-.37);robotFace.bezierCurveTo(-.25,-.45,-.255,-.56,-.235,-.65);robotFace.quadraticCurveTo(-.18,-.745,0,-.745);robotFace.closePath();
  // Ojo derecho centrado en 0,0 (el izquierdo es su reflejo): almendra con el rabillo apenas hacia arriba. El izquierdo queda
  // un poco más alto: pequeñas asimetrías, como en un rostro real (también en cejas, pómulos y comisuras).
  eyeShape.moveTo(-.056,.004);eyeShape.bezierCurveTo(-.038,-.02,.018,-.027,.057,-.004);eyeShape.bezierCurveTo(.03,.014,-.025,.016,-.056,.004);eyeShape.closePath();
  const EYE_X=.1,PIVOT_Y=-.12,eyeY=side=>side<0?-.4912:-.49;for(const side of [-1,1])robotEyes.addPath(eyeShape,new DOMMatrix([side,0,0,1,side*EYE_X,eyeY(side)]));
  // Cejas en arco suave: el extremo interior no baja (sin gesto de enojo); pico a un tercio, cola apenas más baja.
  const browArch=ax=>{const t=Math.min(1,Math.max(0,(ax-.045)/.13));return -.552-.021*Math.sin(Math.PI*Math.pow(t,.8))+.005*t};
  // Cuello un 6 % más ancho que en la versión anterior; cuello y hombros forman un solo contorno (sin bordes internos).
  robotNeck.moveTo(-.122,-.16);robotNeck.lineTo(.122,-.16);robotNeck.bezierCurveTo(.128,-.075,.138,-.02,.2,.035);robotNeck.lineTo(-.2,.035);robotNeck.bezierCurveTo(-.138,-.02,-.128,-.075,-.122,-.16);robotNeck.closePath();
  robotBody.moveTo(.158,-.008);robotBody.bezierCurveTo(.245,.055,.42,.1,.56,.15);robotBody.bezierCurveTo(.7,.19,.79,.27,.8,.4);robotBody.bezierCurveTo(.81,.55,.78,.75,.73,1);robotBody.lineTo(-.73,1);robotBody.bezierCurveTo(-.78,.75,-.81,.55,-.8,.4);robotBody.bezierCurveTo(-.79,.27,-.7,.19,-.56,.15);robotBody.bezierCurveTo(-.42,.1,-.245,.055,-.158,-.008);robotBody.closePath();
  {const t=robotTorso;t.moveTo(-.122,-.16);t.lineTo(.122,-.16);t.bezierCurveTo(.128,-.075,.134,-.03,.158,-.008);t.bezierCurveTo(.245,.055,.42,.1,.56,.15);t.bezierCurveTo(.7,.19,.79,.27,.8,.4);t.bezierCurveTo(.81,.55,.78,.75,.73,1);t.lineTo(-.73,1);t.bezierCurveTo(-.78,.75,-.81,.55,-.8,.4);t.bezierCurveTo(-.79,.27,-.7,.19,-.56,.15);t.bezierCurveTo(-.42,.1,-.245,.055,-.158,-.008);t.bezierCurveTo(-.134,-.03,-.128,-.075,-.122,-.16);t.closePath()}
  for(const part of [robotHead,robotTorso])robotShell.addPath(part); // ambos en sentido horario: la unión se rellena sin huecos
  // Líneas finas y orgánicas: circuitos curvos del cráneo hacia las sienes; clavículas, cuello, deltoides, brazos, pecho y esternón.
  for(const t of [[.272,-.71,.29,-.66,.297,-.6,.295,-.555],[.293,-.445,.29,-.4,.284,-.37,.276,-.335],[.255,-.31,.247,-.28,.232,-.255,.205,-.225]])
    for(const side of [-1,1]){robotCircuits.moveTo(side*t[0],t[1]);robotCircuits.bezierCurveTo(side*t[2],t[3],side*t[4],t[5],side*t[6],t[7]);robotNodes.push([side*t[6],t[7]])}
  for(const side of [-1,1]){const b=bodyLines;b.moveTo(side*.06,.1);b.quadraticCurveTo(side*.24,.07,side*.46,.135);b.moveTo(side*.106,-.085);b.quadraticCurveTo(side*.09,0,side*.032,.085);b.moveTo(side*.53,.16);b.bezierCurveTo(side*.57,.26,side*.62,.33,side*.7,.38);
    b.moveTo(side*.6,.37);b.bezierCurveTo(side*.6,.5,side*.61,.62,side*.62,.75);b.moveTo(side*.06,.4);b.quadraticCurveTo(side*.3,.45,side*.54,.33)}
  bodyLines.moveTo(0,.12);bodyLines.lineTo(0,.255);bodyLines.moveTo(0,.345);bodyLines.lineTo(0,.75);
  // Orejas pequeñas y pegadas al cráneo: de la altura de las cejas (-.556) a la base de la nariz (-.336), con la parte de arriba
  // un poco más afuera (inclinadas hacia atrás). Unen el borde de la cabeza (x≈.29) con el hélix, el antihélix, la concha, el
  // trago y el lóbulo. `earPath[0]` es la izquierda y `earPath[1]` la derecha; `EAR_SENSOR`, el sensor dentro de la concha.
  const EAR_X=.293,EAR_D=-.05,EAR_SENSOR=[.315,-.466],earPath=[new Path2D(),new Path2D()],robotEars=new Path2D();
  for(const side of [-1,1]){const e=earPath[side<0?0:1],q=(...v)=>v.map((n,i)=>i%2?n:n*side);e.moveTo(...q(.288,-.556));e.bezierCurveTo(...q(.303,-.575,.333,-.573,.342,-.548));e.bezierCurveTo(...q(.35,-.522,.348,-.47,.341,-.432));
    e.bezierCurveTo(...q(.335,-.398,.33,-.372,.325,-.357));e.bezierCurveTo(...q(.319,-.338,.303,-.335,.295,-.348));e.bezierCurveTo(...q(.294,-.4,.297,-.48,.287,-.556));e.closePath();robotEars.addPath(e)}
  // Parte superior de la cabeza (sin cabello realista ni casco): línea de nacimiento del cabello (al centro a y=-.69, baja en
  // las sienes) y líneas finas que van de esa línea hacia atrás y arriba, convergiendo hacia la coronilla.
  const hairline=x=>-.69+.6*x*x+.06*smooth(.16,.28,Math.abs(x)),robotStrands=new Path2D(),strands=[];
  // Cada línea es un meridiano del cráneo visto de frente: se abre con su ancho (cuarto de elipse de .3 × .262) y converge solo
  // en parte, porque el polo queda atrás de la cabeza.
  const skullW=y=>.3*Math.sqrt(Math.max(0,1-((y+.6)/.262)**2));
  for(let i=0;i<15;i++){const kk=-.92+i*1.84/14+.035*Math.sin(i*2.7),pts=[];for(let y=-.6;y>-.855;y-=.008){const x=kk*.285*(.45+.55*skullW(y)/.3);if(y<hairline(x)-.004)pts.push([x,y])}
    if(pts.length<3)continue;strands.push(pts);robotStrands.moveTo(...pts[0]);for(const q of pts.slice(1))robotStrands.lineTo(...q)}
  // Estado vivo: cabeza (ancla, inclinación y avance), ojos, apertura de la boca, respiración, voz, color de las luces y lo
  // que pasa alrededor (pulsos del núcleo, ondas de energía, estela de la cabeza).
  const HEAD_C=-.49,head={a:0,x:0,y:PIVOT_Y,s:1},eyes={x:0,y:0,tx:0,ty:0,next:3,blinkAt:-9,saccade:1,glow:0},expr={open:0};
  // `?sin-intro` (lo usa el arnés de capturas) salta la materialización.
  const skipIntro=/[?&]sin-intro(?:&|$)/.test(location.search);
  const life={born:-1,breath:0,lift:0,shBreath:0,beat:-9,peak:0,energy:0,think:0,listen:0,lit:[...holo.cyan],state:'idle',since:0,
    nextBeh:3,lastBeh:'',nextNod:4,nextCurious:8,nextPulse:3,quietFrom:-1,pauseDone:true,voiceAt:-9,listenPause:true,speakTilt:0,speakTiltAt:0,lastKind:-1,
    thinkSide:1,thinkGaze:{x:0,y:0},thinkGazeAt:0,attentiveUntil:-9,attSide:1,greets:0,pointerAt:-1e9,typingAt:-1e9,typeX:0,typeY:0,typeW:0,cursorW:0,
    box:null,boxAt:-1e9,pax:0,pay:0,vx:0,vy:0,hpx:0,hpy:0,hvx:0,hvy:0,pulses:[],waves:[]};
  const stage={cx:0,cy:0,scale:1},trail=[];
  // Perfiles de movimiento: multiplican la amplitud de la cabeza y del cuerpo, la frecuencia de los gestos, la expresividad del
  // rostro, la rapidez de reacción, la respiración, el seguimiento del cursor y la actividad de las partículas. EXPRESSIVE por
  // defecto; se cambia con localStorage «helio.movimiento» (SUBTLE, NATURAL, EXPRESSIVE) o HelioUI.setMotionProfile.
  const MOTION_PROFILES={SUBTLE:{head:.45,body:.4,gestures:.55,face:.6,react:.75,breath:.7,cursor:.4,particles:.7},
    NATURAL:{head:.75,body:.7,gestures:.8,face:.85,react:.9,breath:1,cursor:.7,particles:1},
    EXPRESSIVE:{head:1,body:1,gestures:1,face:1,react:1,breath:1.15,cursor:1,particles:1.2}};
  let profileName='EXPRESSIVE';try{const saved=localStorage.getItem('helio.movimiento');if(MOTION_PROFILES[saved])profileName=saved}catch{}
  let profile=MOTION_PROFILES[profileName];
  // Controlador de animación. Un solo lugar decide la pose de cada región (ojos, cabeza, cuello, hombros, torso y rostro) a
  // partir del estado, de conductas al azar en reposo, de gestos con prioridad (usuario 3 > cambio de estado 2 > voz 1), del
  // audio, del cursor y de la escritura. Cada canal llega a su objetivo con un resorte críticamente amortiguado de rapidez
  // propia: los ojos primero, luego la cabeza y al final el torso (movimiento secundario con desfase, sin rebote).
  const RANGE={yaw:.14,pitch:.105,roll:.087,tRot:.052};
  const SPEED={lookX:20,lookY:20,yaw:5,pitch:5.4,roll:4.2,hx:3.6,hy:4.6,fwd:3.4,tRot:2.1,tShift:1.9,lean:2.6,chest:3.2,shL:4,shR:4,brow:10,browIn:7,browA:7,smile:6,cheek:6,eye:11,wide:12,contact:9};
  const pose=Object.fromEntries(Object.keys(SPEED).map(k=>[k,{x:k==='eye'?1:0,v:0}])),goal=Object.fromEntries(Object.keys(SPEED).map(k=>[k,0]));
  const HEAD_KEYS=['yaw','pitch','roll','hx','hy','fwd'],BODY_KEYS=['tRot','tShift','lean','chest','shL','shR'],FACE_KEYS=['brow','browIn','browA','smile','cheek','wide'];
  const spring=(s,to,w,dt)=>{const y=s.x-to,j=s.v+w*y,ex=Math.exp(-w*dt);s.x=to+(y+j*dt)*ex;s.v=(s.v-j*w*dt)*ex};
  const env=(u,a=.22,r=.3)=>smooth(0,a,u)*(1-smooth(1-r,1,u)),rand=(a,b)=>a+Math.random()*(b-a),side=()=>Math.random()<.5?-1:1,bump=u=>Math.sin(Math.PI*Math.min(1,Math.max(0,u)));
  // Conductas de reposo (una cada 4–9 s, nunca la misma dos veces seguidas). g: objetivos; k: envolvente; u: avance; o: azar.
  const IDLE={
    ladeo:{d:[2.6,4.2],f:(g,k,u,o)=>{g.roll+=o.s*.07*k*o.a;g.yaw+=o.s*.035*k;g.lookX+=o.s*.12*k;g.browA+=.35*k}},
    mirada:{d:[1.5,2.6],blink:true,f:(g,k,u,o)=>{g.lookX+=o.s*.85*k;g.lookY+=o.v*.35*k;g.yaw+=o.s*.05*k*o.a;g.tRot-=o.s*.022*k}},
    postura:{d:[1.4,1.8],start:()=>newPosture(),f:()=>{}},
    menton:{d:[2,3.2],f:(g,k,u,o)=>{g.pitch-=.075*k*o.a;g.lookY-=.3*k;g.hy-=.006*k;g.shL+=.004*k;g.shR+=.004*k;g.brow+=.002*k}},
    respiro:{d:[3.2,4.2],f:(g,k,u,o,w)=>{const b=bump(u*1.15)*w;g.chest+=.013*b*o.a;g.shL+=.009*b;g.shR+=.009*b;g.pitch-=.028*b;g.eye-=.05*b*smooth(.45,.8,u)}},
    abajo:{d:[1.6,2.6],blink:true,f:(g,k,u,o)=>{g.lookY+=.9*k;g.lookX+=o.s*.25*k;g.pitch+=.08*k*o.a;g.fwd+=.008*k}},
    sonrisa:{d:[2.4,3.6],f:(g,k,u,o)=>{g.smile+=.005*k*o.a;g.cheek+=k;g.eye-=.07*k;g.roll+=o.s*.028*k;g.brow+=.0015*k}},
    hombros:{d:[1.5,2.1],f:(g,k,u,o,w)=>{const a=bump(u*1.8)*w,b=bump((u-.35)*1.8)*w,l=o.s<0?a:b,r=o.s<0?b:a;g.shL+=.02*l;g.shR+=.02*r;g.tRot+=.018*(r-l);g.roll-=.016*(r-l)}}};
  // Gestos: los dispara el usuario, un cambio de estado o la voz.
  const GEST={
    asiente:{d:[.8,1.15],f:(g,k,u,o,w)=>{const n=o.double?Math.abs(Math.sin(2*Math.PI*u))*(u<.5?1:.6):bump(u);g.pitch+=.08*n*o.a*w;g.hy+=.005*n*w;g.brow+=.0015*k}},
    acuse:{d:[1,1.3],f:(g,k,u,o,w)=>{g.contact+=k;g.pitch+=.05*bump(u*1.6)*w;g.smile+=.004*k;g.cheek+=.6*k;g.brow+=.004*k;g.eye+=.04*k}},
    atento:{d:[1.2,1.5],f:(g,k,u,o)=>{g.contact+=k;g.lean+=.8*k;g.fwd+=.025*k;g.eye+=.04*k;g.smile+=.001*k;g.brow+=.004*k;g.pitch+=.02*k}},
    enfasis:{d:[.55,.85],f:(g,k,u,o,w)=>{const b=bump(u)*w*o.a;if(o.kind===0){g.pitch+=.065*b;g.hy+=.004*b;g.shL+=.005*b;g.shR+=.005*b}else if(o.kind===1){g.roll+=o.s*.055*b;g.tRot-=o.s*.022*b;g.tShift-=o.s*.006*b}else if(o.kind===2){g.brow+=.006*b;g.pitch-=.03*b;g.eye+=.04*b;g.smile+=.002*b}else{g.yaw+=o.s*.07*b;g.lookX+=o.s*.2*b;g.shL+=.006*b*(o.s<0?1:0);g.shR+=.006*b*(o.s>0?1:0)}}},
    inicio:{d:[1.3,1.6],f:(g,k,u,o,w)=>{const b=bump(u*1.3)*w;g.chest+=.01*b;g.shL+=.006*b;g.shR+=.006*b;g.pitch-=.045*k;g.brow+=.004*k;g.contact+=k;
      if(o.greet){g.smile+=.009*k;g.cheek+=1.3*k;g.eye-=.06*k;g.roll+=o.s*.03*k;g.pitch+=.06*bump((u-.45)*2.2)*w}else{g.smile+=.002*k;g.eye+=.03*k}}},
    cierre:{d:[1.5,1.8],f:(g,k,u,o,w)=>{g.pitch+=.06*bump((u-.1)*2.4)*w;g.smile+=.005*k;g.cheek+=.8*k;g.eye-=.03*k;g.contact+=k;g.brow+=.002*k}},
    pausa:{d:[1.6,2.4],f:(g,k,u,o)=>{g.roll+=o.s*.065*k;g.browA+=.7*k;g.brow+=.002*k;g.yaw+=o.s*.03*k;g.fwd+=.008*k}},
    curiosidad:{d:[1.4,2],f:(g,k,u,o)=>{g.browA+=k;g.roll+=o.s*.045*k;g.fwd+=.014*k;g.eye+=.06*k;g.yaw-=o.s*.02*k}},
    saludo:{d:[1.8,2.2],f:(g,k,u,o,w)=>{g.smile+=.008*k;g.cheek+=1.2*k;g.eye-=.05*k;g.brow+=.003*k;g.roll+=o.s*.025*k;g.contact+=k;g.pitch+=.06*bump((u-.3)*2.4)*w}},
    idea:{d:[.9,1.1],f:(g,k,u,o)=>{g.brow+=.006*k;g.eye+=.05*k;g.smile+=.002*k;g.contact+=k;g.pitch-=.035*k}},
    respiroHabla:{d:[1.1,1.5],f:(g,k,u,o,w)=>{const b=bump(u)*w;g.chest+=.01*b;g.shL+=.007*b;g.shR+=.007*b;g.pitch-=.025*b;if(o.look){g.lookX+=o.s*.4*k;g.yaw+=o.s*.03*k}}}};
  let act=null,beh=null,posture={yaw:0,pitch:0,roll:0,tRot:0,tShift:0,shL:0,shR:0};
  function newPosture(){const s=side();posture={yaw:rand(-.045,.045),pitch:rand(-.03,.03),roll:s*rand(.008,.035),tRot:-s*rand(.01,.032),tShift:s*rand(-.004,.016),shL:rand(-.005,.005),shR:rand(-.005,.005)}}
  function play(name,prio,o={},e=elapsed){if(act&&act.prio>prio&&(e-act.t0)<act.dur)return false;const def=GEST[name];act={name,def,prio,t0:e,dur:rand(...def.d),o:{s:side(),v:rand(-1,1),a:rand(.85,1.2),...o}};return true}
  const pulse=(a,up=false,e=elapsed)=>{life.pulses.push({t0:e,a});if(up)life.waves.push({t0:e+.15,a,dur:1.5})};
  const isGreeting=()=>{for(let i=history.length-1;i>=0;i--)if(history[i].who==='HELIO')return /^(hola|buen[oa]s|bienvenid)|a su disposici/i.test(history[i].text.trim());return life.greets===0};
  // Reacciones a la interfaz (no cambian nada de la conversación).
  function cue(kind){if(reduced.matches)return;if(kind==='enviar'){play('acuse',3);pulse(1,true);life.typingAt=-1e9}else if(kind==='microfono'&&state!=='listening')play('atento',3)}
  function onState(prev,next,e){const g=profile.gestures;
    if(next==='listening'){play('atento',2);life.nextNod=e+rand(2.5,5)/g;life.nextCurious=e+rand(6,11)/g}
    else if(next==='thinking'){life.thinkSide=side();life.thinkGazeAt=0;if(prev==='listening')play('asiente',2,{a:.7});if(Math.random()<.6)eyes.blinkAt=e+.05}
    else if(next==='speaking'){const greet=isGreeting();life.greets++;play(prev==='thinking'&&!greet?'idea':'inicio',2,{greet});pulse(.8,true);life.speakTilt=0;life.speakTiltAt=e+rand(1.2,2.4);life.quietFrom=-1;life.pauseDone=true}
    if(prev==='speaking'&&next==='idle'){play('cierre',2);life.attentiveUntil=e+4.5;life.attSide=side()}
    if(next==='idle')life.nextBeh=e+rand(4,6)/g}
  function animate(dt,e,now,level,still,m){
    const pr=profile,st=state,g=goal;for(const k in g)g[k]=0;g.eye=1;
    if(st!==life.state){if(!still)onState(life.state,st,e);life.state=st;life.since=e}
    if(!life.welcomed&&m>=1){life.welcomed=true;if(!still&&st==='idle')play('saludo',2)}
    life.energy+=(level-life.energy)*(1-Math.exp(-dt/.5));life.peak+=(level-life.peak)*(1-Math.exp(-dt/.4));
    // Respiración (4,2–5,8 s): sube el pecho y los hombros; la cabeza la acompaña.
    if(!still)life.breath+=dt*Math.PI*2/(5+.8*noise(e*.05,7));const bv=still?0:Math.sin(life.breath);
    // Postura de cada estado (más ruido lento para no volver nunca a la misma pose).
    const n=(f,s)=>still?0:noise(e*f,s);
    if(st==='idle'){g.lookX+=.12*n(.31,11);g.lookY+=.06*n(.27,12);g.yaw+=.035*n(.23,13);g.pitch+=.025*n(.19,14);g.roll+=.035*n(.17,15);g.tRot+=.02*n(.11,16);g.tShift+=.009*n(.09,17);g.hx+=.003*n(.13,18);g.shL+=.003*n(.2,31);g.shR+=.003*n(.22,32);
      const at=still?0:smooth(life.attentiveUntil,life.attentiveUntil-1.2,e);g.fwd+=.014*at;g.roll+=life.attSide*.03*at;g.brow+=.002*at;g.eye+=.02*at;g.smile+=.0008+.0012*at}
    else if(st==='listening'){g.lean+=.9+level*.5;g.fwd+=.022+level*.012;g.pitch+=.025;g.hy+=.006;g.eye+=.04+level*.04;g.brow+=.003+level*.004;g.smile+=.0008;g.yaw+=.018*n(.3,19);g.roll+=.02*n(.21,20);g.lookX+=.04*n(.5,21);g.tRot+=.012*n(.12,22);g.shL+=.003+.004*level;g.shR+=.003+.004*level}
    else if(st==='thinking'){const s=life.thinkSide;if(!still&&e>life.thinkGazeAt){life.thinkGaze={x:rand(-.25,.25),y:rand(-.2,.15)};life.thinkGazeAt=e+rand(1.4,2.8)}
      g.lookX+=s*.55+life.thinkGaze.x;g.lookY+=-.6+life.thinkGaze.y;g.yaw+=s*.065+.02*n(.25,23);g.roll+=s*.055;g.pitch-=.045;g.browIn+=.6;g.eye-=.06;g.smile+=.0003;g.tRot-=s*.026;g.tShift+=s*.006;g.brow+=.001;g.hx+=s*.004}
    else if(st==='speaking'){if(!still&&e>life.speakTiltAt){life.speakTilt=(life.speakTilt>0?-1:1)*rand(.02,.05);life.speakTiltAt=e+rand(2,4)/pr.gestures}
      g.yaw+=.055*n(.45,24);g.pitch+=-.025*life.energy+.014*n(.6,25);g.roll+=life.speakTilt+.012*n(.4,26);g.tRot-=life.speakTilt*.6-.01*n(.3,33);g.tShift+=.006*n(.2,34);g.shL+=.006*life.energy+.003*n(.5,29);g.shR+=.006*life.energy+.003*n(.5,30);g.fwd+=.01;g.brow+=.001+level*.003;g.smile+=.001;g.hy-=.004*life.energy;g.lookX+=.06*n(.7,27);g.lookY+=.03*n(.6,28)}
    else if(st==='error'){g.fwd-=.008;g.pitch+=.02;g.roll+=.03;g.brow+=.0015;g.browIn-=1.2;g.eye-=.03;g.smile+=.0012;g.lookY+=.12}
    if(!still){
      // Escuchando: asiente a veces (no siempre), ladea la cabeza en las pausas de la voz y muestra curiosidad.
      if(st==='listening'){if(level>.12)life.voiceAt=e;
        if(e>life.nextNod){play('asiente',1,{double:Math.random()<.3,a:rand(.6,1.15)});life.nextNod=e+rand(4,9)/pr.gestures}
        if(life.voiceAt>life.since&&e-life.voiceAt>.6&&!life.listenPause){play('pausa',1);life.listenPause=true}if(e-life.voiceAt<.2)life.listenPause=false;
        if(e>life.nextCurious){play('curiosidad',1);life.nextCurious=e+rand(7,13)/pr.gestures}}
      // Hablando: acentos de la voz → gestos de énfasis variados; pausas → respira y cambia de postura.
      if(st==='speaking'){if(level-life.peak>.1&&e-life.beat>.45){life.beat=e;const strength=Math.min(1,(level-life.peak)*5);
          if(Math.random()<.8*pr.gestures){let kind=Math.floor(Math.random()*4);if(kind===life.lastKind)kind=(kind+1)%4;life.lastKind=kind;play('enfasis',1,{kind,a:.6+strength*.7})}if(strength>.5&&Math.random()<.35)pulse(.6)}
        if(level<.045){if(life.quietFrom<0)life.quietFrom=e;else if(e-life.quietFrom>.4&&!life.pauseDone&&e-life.since>1.2){play('respiroHabla',1,{look:Math.random()<.35});life.pauseDone=true;life.speakTilt=-life.speakTilt*.6}}
        else if(level>.08){life.quietFrom=-1;life.pauseDone=false}}
      // Pulsos del núcleo: lentos en reposo, seguidos al pensar.
      if(e>life.nextPulse&&m>=1){const th=st==='thinking';pulse(th?.85:.5,th||Math.random()<.45);life.nextPulse=e+(th?rand(.9,1.4):st==='listening'?rand(3,5):rand(5,9))/pr.particles}
      // Reposo: una conducta al azar cada 4–9 s (sin repetir), con pausas naturales entre una y otra.
      if(st==='idle'&&m>=1&&!beh&&e>life.nextBeh&&life.typeW<.2&&(!act||e-act.t0>act.dur)){const names=Object.keys(IDLE).filter(x=>x!==life.lastBeh),name=names[Math.floor(Math.random()*names.length)],def=IDLE[name];
        beh={name,def,t0:e,dur:rand(...def.d),o:{s:side(),v:rand(-1,1),a:rand(.85,1.2)}};life.lastBeh=name;def.start?.();if(def.blink&&Math.random()<.5)eyes.blinkAt=e+.04}
      if(beh){const u=(e-beh.t0)/beh.dur;if(u>=1||st!=='idle'){beh=null;life.nextBeh=e+rand(4,9)/pr.gestures}else{const w=(act&&e-act.t0<act.dur?.35:1)*(1-.85*life.typeW);beh.def.f(g,env(u)*w,u,beh.o,w)}}
      if(act){const u=(e-act.t0)/act.dur;if(u>=1)act=null;else act.def.f(g,env(u,.18,.35),u,act.o,1)}
      for(const k in posture)g[k]+=posture[k]*(st==='idle'?1:.5);
      // Usuario: al escribir mira el campo de texto con la cabeza un poco abajo; el cursor en movimiento atrae la mirada y,
      // un poco después, la cabeza; quieto más de 1,5 s, vuelve el contacto visual.
      if(now-life.boxAt>1000){life.box=canvas.getBoundingClientRect();life.boxAt=now}const B=life.box,hsx=B.left+stage.cx+head.x*stage.scale,hsy=B.top+stage.cy+(head.y-.37)*stage.scale;
      const typing=now-life.typingAt<1500&&st!=='speaking'&&st!=='thinking';life.typeW+=((typing?1:0)-life.typeW)*(1-Math.exp(-dt/(typing?.2:.5)));
      if(life.typeW>.01){const w=life.typeW,dx=Math.max(-1,Math.min(1,(life.typeX-hsx)/(innerWidth*.4)));g.lookX+=dx*.7*w;g.lookY+=.95*w;g.pitch+=.07*w;g.yaw+=dx*.03*w;g.fwd+=.01*w;g.brow+=.002*w;g.eye+=.02*w}
      const moving=now-life.pointerAt<1500&&st!=='thinking';life.cursorW+=((moving?1:0)-life.cursorW)*(1-Math.exp(-dt/(moving?.25:.7)));
      if(life.cursorW>.01){const w=life.cursorW*(1-life.typeW)*pr.cursor*(st==='speaking'?.5:1),dx=Math.max(-1,Math.min(1,(pointer.x-hsx)/(innerWidth*.4))),dy=Math.max(-1,Math.min(1,(pointer.y-hsy)/(innerHeight*.45)));
        g.lookX+=dx*.65*w;g.lookY+=dy*.5*w;g.yaw+=dx*.06*w;g.pitch+=dy*.04*w;g.roll-=dx*.012*w}}
    // Contacto visual: anula las desviaciones de la mirada; la cabeza sigue a los ojos con retraso (su resorte es más lento).
    const c=1-Math.min(1,Math.max(0,pose.contact.x));g.lookX*=c;g.lookY*=c;g.contact=Math.min(1,g.contact);g.yaw+=g.lookX*.075;g.pitch+=g.lookY*.05;g.hx+=g.yaw*.1;g.roll+=g.yaw*.15;
    for(const k of HEAD_KEYS)g[k]*=pr.head;for(const k of BODY_KEYS)g[k]*=pr.body;for(const k of FACE_KEYS)g[k]*=pr.face;g.eye=1+(g.eye-1)*pr.face;
    for(const k in RANGE)g[k]=Math.max(-RANGE[k],Math.min(RANGE[k],g[k]));g.lookX=Math.max(-1,Math.min(1,g.lookX));g.lookY=Math.max(-1,Math.min(1,g.lookY));
    // Habla: apertura con el audio real; labios más anchos en los ataques y más redondos al sostener; mejillas con la sonrisa.
    const talk=st==='speaking'&&!still,openT=talk&&level>.05?Math.min(.9,(level-.04)*1.5):0;expr.open+=(openT-expr.open)*(still?1:1-Math.exp(-dt/(openT>expr.open?.035:.1)));
    g.wide+=talk?Math.max(-.08,Math.min(.14,(level-life.peak)*1.6))-.05*expr.open:0;g.wide+=g.smile*10;
    for(const k in SPEED){if(still){pose[k].x=g[k];pose[k].v=0}else spring(pose[k],g[k],SPEED[k]*pr.react,dt)}
    life.lift=bv*.0035*pr.breath+pose.chest.x;life.shBreath=bv*.0022*pr.breath;
    // Ojos: parpadeo cada 3–7 s (a veces doble); microsacadas; brillo según el estado.
    if(!still&&m>=1){if(e>eyes.next){eyes.blinkAt=e;eyes.next=e+(Math.random()<.1?.3:3+Math.random()*4)}
      if(e>eyes.saccade){const contact=st==='listening'||st==='speaking',amp=contact?.0018:.004;eyes.saccade=e+(contact?1.4+Math.random()*2:.7+Math.random()*1.8);eyes.tx=(Math.random()-.5)*2*amp;eyes.ty=(Math.random()-.5)*amp}}
    const k=still?1:1-Math.exp(-dt/.045);eyes.x+=(eyes.tx-eyes.x)*k;eyes.y+=(eyes.ty-eyes.y)*k;
    eyes.glow+=((st==='listening'?1+level*.25:st==='speaking'?.9+level*.2:st==='thinking'?.85:st==='error'?.8:.75)*smooth(.82,1,m)-eyes.glow)*(still?1:1-Math.exp(-dt/.45));
    life.think+=((st==='thinking'?1:0)-life.think)*(still?1:1-Math.exp(-dt/.5));life.listen+=((st==='listening'?1:0)-life.listen)*(still?1:1-Math.exp(-dt/.4));
    life.pulses=life.pulses.filter(p=>e-p.t0<2.2);life.waves=life.waves.filter(w=>e-w.t0<w.dur)}
  // Capas fijas, rehechas solo cuando cambia el tamaño (las anteriores se liberan).
  const layers={key:0};
  const blob=(f,x,y,rx,ry,c,a)=>{f.save();f.translate(x,y);f.scale(rx,ry);const gr=f.createRadialGradient(0,0,0,0,0,1);gr.addColorStop(0,`rgba(${c},${a})`);gr.addColorStop(1,`rgba(${c},0)`);f.fillStyle=gr;f.fillRect(-1,-1,2,2);f.restore()};
  const makeLayer=(x0,y0,w,h,k)=>{const c=document.createElement('canvas');c.width=Math.max(1,Math.ceil(w*k));c.height=Math.max(1,Math.ceil(h*k));const f=c.getContext('2d');f.setTransform(k,0,0,k,-x0*k,-y0*k);return {c,f,x0,y0,w,h}};
  const rim=(f,path,k,style,w=.045)=>{f.save();f.clip(path);f.strokeStyle=style;f.filter=`blur(${Math.max(1,w*.22*k).toFixed(1)}px)`;f.lineWidth=w;f.stroke(path);f.filter='none';f.lineWidth=1.1/k;f.stroke(path);f.restore()};
  const bloomOf=(L,k)=>{const b=makeLayer(L.x0,L.y0,L.w,L.h,k/2);b.f.setTransform(1,0,0,1,0,0);b.f.filter=`blur(${Math.max(2,.012*k).toFixed(1)}px)`;b.f.drawImage(L.c,0,0,b.c.width,b.c.height);return b};
  function buildLayers(k){
    for(const name of ['head','face','body','headBloom','bodyBloom','ambient'])if(layers[name])layers[name].c.width=layers[name].c.height=0;for(const L of layers.ears||[])L.c.width=L.c.height=0;
    // Orejas: relleno con volumen, borde tipo Fresnel, pliegues (hélix interior, antihélix), sombra de la concha, trago, luz en el
    // lóbulo y sombra donde se unen con la cabeza; lo que queda dentro del cráneo se borra con borde suave (se integran con la sien).
    const ears=[-1,1].map(side=>{const E=makeLayer(side<0?-.37:.27,-.59,.1,.27,k),e=E.f,path=earPath[side<0?0:1],X=v=>v*side,lit=side<0?1.15:.9;
      let g=e.createRadialGradient(X(.325),-.5,0,X(.325),-.5,.1);g.addColorStop(0,`rgba(${holo.blue},${(.1*lit).toFixed(3)})`);g.addColorStop(1,`rgba(${holo.deep},.05)`);e.fillStyle=g;e.fill(path);
      e.save();e.clip(path);blob(e,X(.314),-.46,.019,.045,dark,.75);blob(e,X(.301),-.452,.006,.014,holo.ice,.14*lit);blob(e,X(.318),-.352,.013,.012,holo.ice,.2*lit);blob(e,X(.333),-.54,.018,.014,holo.ice,.16*lit);blob(e,X(.341),-.49,.006,.04,holo.ice,.12*lit);blob(e,X(.295),-.45,.012,.11,dark,.5);e.restore();
      e.lineCap='round';e.lineWidth=.004;e.strokeStyle=`rgba(${dark},.45)`;e.beginPath();e.moveTo(X(.3),-.55);e.bezierCurveTo(X(.314),-.562,X(.331),-.558,X(.336),-.538);e.bezierCurveTo(X(.342),-.51,X(.341),-.47,X(.334),-.44);e.stroke();
      e.lineWidth=1/k;e.strokeStyle=`rgba(${holo.ice},${(.22*lit).toFixed(3)})`;e.beginPath();e.moveTo(X(.33),-.528);e.quadraticCurveTo(X(.326),-.47,X(.32),-.41);e.moveTo(X(.328),-.522);e.quadraticCurveTo(X(.314),-.526,X(.304),-.512);e.stroke();
      e.strokeStyle=`rgba(${holo.ice},${(.12*lit).toFixed(3)})`;e.beginPath();e.moveTo(X(.321),-.405);e.quadraticCurveTo(X(.31),-.39,X(.3),-.4);e.stroke();
      rim(e,path,k,`rgba(${holo.ice},${(.3*lit).toFixed(3)})`,.012);
      e.globalCompositeOperation='destination-out';e.filter=`blur(${Math.max(1,.006*k).toFixed(1)}px)`;e.fillStyle='#000';e.fill(robotHead);e.filter='none';e.globalCompositeOperation='source-over';return E});
    // Cráneo (H) y placa del rostro (F) van en capas separadas: al girar la cabeza, el rostro se desplaza más que el contorno.
    const H=makeLayer(-.34,-.94,.68,.9,k),h=H.f;
    let gr=h.createRadialGradient(-.04,-.55,0,-.04,-.55,.42);gr.addColorStop(0,`rgba(${holo.ice},.16)`);gr.addColorStop(.55,`rgba(${holo.blue},.08)`);gr.addColorStop(1,`rgba(${holo.deep},.05)`);h.fillStyle=gr;h.fill(robotHead);
    h.save();h.clip(robotHead);gr=h.createLinearGradient(0,-.862,0,-.62);gr.addColorStop(0,`rgba(${dark},.55)`);gr.addColorStop(1,`rgba(${dark},0)`);h.fillStyle=gr;h.fillRect(-.34,-.94,.68,.34);for(const side of [-1,1])blob(h,side*.275,-.47,.04,.24,dark,.3);h.fillStyle=`rgba(${holo.ice},.025)`;for(let y=-.94;y<-.04;y+=.016)h.fillRect(-.34,y,.68,.0035);h.restore();
    const F=makeLayer(-.27,-.77,.54,.72,k),f=F.f;
    // Volumen del rostro. Sombras: cuencas profundas (más en el lagrimal), bajo la ceja, sienes, costados, hueco bajo el pómulo,
    // mandíbula suave, flancos y surco de la nariz, filtrum, comisuras, pliegue nasolabial leve, bajo el labio y bajo el mentón.
    // Luces: frente que se funde con el cráneo, arco de la ceja, pómulos con punto de luz, puente que se ensancha hacia la punta,
    // brillo de la punta, aletas, filtrum, mentón y borde de la mandíbula. La luz viene de arriba a la izquierda.
    f.save();f.clip(robotFace);
    // Luz ambiente del rostro: base clara y pareja (el rostro no es una máscara oscura).
    let fg=f.createRadialGradient(0,-.44,0,0,-.44,.3);fg.addColorStop(0,`rgba(${holo.ice},.06)`);fg.addColorStop(1,`rgba(${holo.blue},.025)`);f.fillStyle=fg;f.fillRect(-.27,-.77,.54,.72);
    for(const side of [-1,1]){const lit=side<0,ey=eyeY(side);
      // Sombras suaves: cuencas poco profundas, costados, bajo el pómulo apenas y mandíbula suave.
      blob(f,side*.104,ey-.008,.07,.042,dark,.22);blob(f,side*.055,ey-.012,.022,.026,dark,.12);blob(f,side*.105,ey-.036,.055,.013,dark,.1);blob(f,side*.225,-.6,.045,.07,dark,.2);blob(f,side*.25,-.45,.07,.28,dark,lit?.26:.34);blob(f,side*.18,-.32,.05,.04,dark,.08);blob(f,side*.19,-.22,.06,.09,dark,.11);
      // Nariz: flancos del puente, aletas y surco; comisuras suaves.
      blob(f,side*.03,-.415,.011,.062,dark,.24);blob(f,side*.045,-.342,.012,.018,dark,.3);blob(f,side*.011,-.285,.004,.016,dark,.13);blob(f,side*.074,-.24,.012,.012,dark,.1);
      // Luces: arco de la ceja, mejillas con volumen, pómulo suave, bajo el ojo y aletas de la nariz.
      blob(f,side*.1,ey-.07,.06,.012,holo.ice,.11);blob(f,side*.14,-.395,.07,.05,holo.ice,lit?.09:.06);blob(f,side*.15,-.43,.05,.02,holo.ice,lit?.12:.08);blob(f,side*.105,ey+.03,.045,.013,holo.ice,.12);blob(f,side*.035,-.337,.012,.01,holo.ice,.18);blob(f,side*.2,-.2,.03,.06,holo.ice,.06);
      // Pliegue del párpado (suave) y contorno de la aleta de la nariz.
      f.lineCap='round';f.lineWidth=.0022;f.strokeStyle=`rgba(${holo.ice},.09)`;f.beginPath();f.moveTo(side*.052,ey-.022);f.bezierCurveTo(side*.072,ey-.037,side*.13,ey-.041,side*.156,ey-.018);f.stroke();
      f.strokeStyle=`rgba(${holo.ice},.26)`;f.beginPath();f.moveTo(side*.024,-.362);f.quadraticCurveTo(side*.046,-.346,side*.031,-.329);f.stroke();blob(f,side*.016,-.327,.008,.004,dark,.5);
      f.strokeStyle=`rgba(${holo.ice},.07)`;f.beginPath();f.moveTo(side*.018,-.47);f.quadraticCurveTo(side*.024,-.41,side*.03,-.37);f.stroke()}
    blob(f,0,-.312,.03,.009,dark,.3);blob(f,0,-.2,.04,.011,dark,.22);blob(f,0,-.09,.09,.022,dark,.2);
    blob(f,-.01,-.625,.12,.035,holo.ice,.1);gr=f.createLinearGradient(0,-.75,0,-.655);gr.addColorStop(0,`rgba(${dark},.5)`);gr.addColorStop(1,`rgba(${dark},0)`);f.fillStyle=gr;f.fillRect(-.27,-.77,.54,.12);for(const side of [-1,1]){f.lineWidth=.0028;f.strokeStyle=`rgba(${holo.ice},.11)`;f.beginPath();f.moveTo(side*.035,-.558);f.quadraticCurveTo(side*.1,-.603,side*.185,-.57);f.stroke();blob(f,side*.11,-.607,.07,.012,dark,.1)}blob(f,0,-.47,.008,.04,holo.ice,.3);blob(f,0,-.39,.013,.045,holo.ice,.38);blob(f,.002,-.346,.022,.016,holo.ice,.4);blob(f,-.004,-.351,.007,.005,holo.ice,.35);blob(f,0,-.285,.012,.016,holo.ice,.1);blob(f,.003,-.135,.045,.028,holo.ice,.24);
    f.restore();
    gr=h.createLinearGradient(0,-.862,0,-.6);gr.addColorStop(0,`rgba(${holo.ice},.09)`);gr.addColorStop(1,`rgba(${holo.ice},.24)`);rim(h,robotHead,k,gr);
    // El borde superior de la placa del rostro se funde con el cráneo (sin línea en la frente).
    f.lineWidth=1/k;gr=f.createLinearGradient(0,-.745,0,-.55);gr.addColorStop(0,`rgba(${holo.cyan},0)`);gr.addColorStop(1,`rgba(${holo.cyan},.12)`);f.strokeStyle=gr;f.stroke(robotFace);
    h.lineWidth=1/k;gr=h.createLinearGradient(0,-.67,0,-.86);gr.addColorStop(0,`rgba(${holo.ice},.055)`);gr.addColorStop(1,`rgba(${holo.ice},.008)`);h.strokeStyle=gr;h.stroke(robotStrands);h.strokeStyle=`rgba(${holo.cyan},.28)`;h.stroke(robotCircuits);
    h.fillStyle=`rgba(${holo.ice},.5)`;h.beginPath();for(const [nx,ny] of robotNodes){h.moveTo(nx+.0045,ny);h.arc(nx,ny,.0045,0,Math.PI*2)}h.fill();
    // Bloom de la cabeza: cráneo y rostro juntos.
    const HF=makeLayer(-.34,-.94,.68,.9,k);HF.f.setTransform(1,0,0,1,0,0);HF.f.drawImage(H.c,0,0);HF.f.setTransform(k,0,0,k,.34*k,.94*k);HF.f.drawImage(F.c,F.x0,F.y0,F.w,F.h);const headBloom=bloomOf(HF,k);HF.c.width=HF.c.height=0;
    const B=makeLayer(-.84,-.2,1.68,1.22,k),b=B.f;
    gr=b.createLinearGradient(0,-.2,0,1);gr.addColorStop(0,`rgba(${holo.ice},.11)`);gr.addColorStop(.35,`rgba(${holo.blue},.08)`);gr.addColorStop(.7,`rgba(${holo.deep},.05)`);gr.addColorStop(1,`rgba(${holo.deep},0)`);b.fillStyle=gr;b.fill(robotTorso);
    // Hombros y clavículas con luz; poco pecho; el cuello se integra con sombra bajo la mandíbula y el hueco del esternón.
    b.save();b.clip(robotTorso);for(const side of [-1,1]){blob(b,side*.6,.2,.2,.1,holo.ice,side<0?.13:.08);blob(b,side*.27,.27,.17,.08,holo.ice,.045);blob(b,side*.28,.1,.12,.03,holo.ice,.06);blob(b,side*.6,.55,.05,.25,dark,.3);blob(b,side*.106,-.08,.05,.07,dark,.3);blob(b,side*.72,.6,.06,.3,dark,.25);blob(b,side*.2,.04,.06,.03,dark,.14)}
      blob(b,0,-.03,.07,.08,holo.ice,.08);blob(b,0,-.06,.08,.03,dark,.28);blob(b,0,.08,.03,.02,dark,.22);b.fillStyle=`rgba(${holo.ice},.025)`;for(let y=-.2;y<1;y+=.016)b.fillRect(-.84,y,1.68,.0035);b.restore();
    gr=b.createLinearGradient(0,-.2,0,.8);gr.addColorStop(0,`rgba(${holo.ice},.32)`);gr.addColorStop(.5,`rgba(${holo.ice},.22)`);gr.addColorStop(1,`rgba(${holo.ice},0)`);rim(b,robotTorso,k,gr);
    b.lineWidth=1/k;gr=b.createLinearGradient(0,-.1,0,.8);gr.addColorStop(0,`rgba(${holo.cyan},.22)`);gr.addColorStop(.55,`rgba(${holo.cyan},.14)`);gr.addColorStop(1,`rgba(${holo.cyan},0)`);b.strokeStyle=gr;b.stroke(bodyLines);
    // La cabeza tapa el arranque del cuello; el torso se desintegra desde la parte baja del pecho y los extremos de los
    // hombros también se apagan hacia abajo (máscara horizontal × vertical), sin cortes rectos.
    const M=makeLayer(-.84,-.2,1.68,1.22,k),mf=M.f;gr=mf.createLinearGradient(-.84,0,.84,0);gr.addColorStop(0,'#000');gr.addColorStop(.2,'rgba(0,0,0,0)');gr.addColorStop(.8,'rgba(0,0,0,0)');gr.addColorStop(1,'#000');mf.fillStyle=gr;mf.fillRect(-.84,-.2,1.68,1.22);
    mf.globalCompositeOperation='destination-in';gr=mf.createLinearGradient(0,.3,0,.85);gr.addColorStop(0,'rgba(0,0,0,0)');gr.addColorStop(1,'#000');mf.fillStyle=gr;mf.fillRect(-.84,-.2,1.68,1.22);
    // El hueco de la cabeza tiene el borde suave: al moverse la cabeza sobre el cuello no aparece un corte.
    b.globalCompositeOperation='destination-out';b.fillStyle='#000';b.save();b.filter=`blur(${Math.max(1,.014*k).toFixed(1)}px)`;b.translate(0,-.5);b.scale(.95,.97);b.translate(0,.5);b.fill(robotHead);b.restore();gr=b.createLinearGradient(0,.3,0,.96);gr.addColorStop(0,'rgba(0,0,0,0)');gr.addColorStop(.45,'rgba(0,0,0,.5)');gr.addColorStop(1,'#000');b.fillStyle=gr;b.fillRect(-.84,.3,1.68,.72);
    b.save();b.setTransform(1,0,0,1,0,0);b.drawImage(M.c,0,0);b.restore();M.c.width=M.c.height=0;b.globalCompositeOperation='source-over';
    // Luz ambiente azul cian muy tenue alrededor del holograma.
    const A=makeLayer(-1.25,-1.3,2.5,2.5,96),a=A.f;gr=a.createRadialGradient(0,-.15,0,0,-.15,1.2);gr.addColorStop(0,`rgba(${holo.cyan},.07)`);gr.addColorStop(.5,`rgba(${holo.blue},.03)`);gr.addColorStop(1,`rgba(${holo.blue},0)`);a.fillStyle=gr;a.fillRect(-1.25,-1.3,2.5,2.5);
    Object.assign(layers,{key:Math.round(k),ears,head:H,face:F,body:B,headBloom,bodyBloom:bloomOf(B,k),ambient:A})}
  // Partículas, ordenadas por grupo (color × brillo) para dibujar cada grupo de una vez. Cada una trae su ruido propio, su
  // posición de partida para la materialización y cuánto la mueven la mandíbula, el labio, las cejas y las mejillas.
  const particleGroups=[];
  const particles=(()=>{const probe=document.createElement('canvas').getContext('2d'),on=(path,x,y)=>probe.isPointInPath(path,x,y),list=[],r=Math.random;
    const add=(x,y,c,size,o={})=>{const a=r()*6.28,d=.3+.6*r();list.push({x,y,c,size,t:o.t??(r()<.22?1:0),z:o.z??r()-.5,h:!!o.h,face:!!o.face,edge:!!o.edge,scatter:o.scatter||0,
      f1:.3+r()*.5,f2:.5+r()*.7,ph1:r()*6.28,ph2:r()*6.28,sx:Math.cos(a)*d+x*.4,sy:Math.sin(a)*d,delay:.04+.34*(1-(y+.9)/1.9),jw:0,uw:0,bw:0,cw:0,lift:y<.5?1:Math.max(0,1-(y-.5)/.5),
      // Profundidad en la cabeza (elipsoide más la nariz) para girarla en 3D; cuánto siguen el cuello a la cabeza, los hombros a
      // su elevación y las partículas sueltas a la inercia del cuerpo.
      d:o.h?.4*Math.sqrt(Math.max(0,1-(x/.31)**2-((y-HEAD_C)/.44)**2))+.06*Math.exp(-(x*x/.0008+(y+.38)**2/.0072)):0,
      nk:o.h?0:smooth(.06,-.16,y),sw:o.h?0:smooth(.18,.45,Math.abs(x))*(1-smooth(.3,.65,y)),lag:o.h?(o.edge?.035:0):o.edge?.03:(o.scatter||0)*.08})};
    const fill=(n,x0,x1,y0,y1,test,chance,make)=>{let guard=0;const start=list.length;while(list.length<start+n&&guard++<n*80){const x=x0+r()*(x1-x0),y=y0+r()*(y1-y0);if(test(x,y)&&r()<chance(x,y))make(x,y)}};
    const g=(x,y,cx,cy,sx,sy)=>Math.exp(-((x-cx)**2/(2*sx*sx)+(y-cy)**2/(2*sy*sy)));
    const face=(x,y)=>{let v=.3+.1*g(x,y,0,-.63,.12,.035)+.12*(g(x,y,.1,-.584,.05,.01)+g(x,y,-.1,-.584,.05,.01))+.3*(g(x,y,.14,-.4,.07,.05)+g(x,y,-.14,-.4,.07,.05))+.45*g(x,y,0,-.42,.016,.06)+.45*g(x,y,0,-.345,.025,.02)+.35*g(x,y,0,-.135,.05,.03)+.15*g(x,y,0,-.27,.06,.015)+.22*g(x,y,0,-.222,.04,.012)+.1*(g(x,y,.19,-.22,.04,.06)+g(x,y,-.19,-.22,.04,.06))
      -.15*(g(x,y,.1,-.495,.07,.04)+g(x,y,-.1,-.495,.07,.04))-.18*g(x,y,0,-.31,.035,.01)-.15*g(x,y,0,-.2,.04,.01)-.06*(g(x,y,.17,-.33,.045,.04)+g(x,y,-.17,-.33,.045,.04));v*=1-.45*Math.pow(Math.min(1,Math.abs(x)/.26),3);return Math.max(0,Math.min(1,v))};
    const inFace=(x,y)=>on(robotFace,x,y)&&!on(robotEyes,x,y)&&y>hairline(x),tone=v=>v>.55?3:v>.35?(r()<.5?2:1):r()<.6?1:0;
    const fade=y=>y<.3?1:Math.pow(Math.max(0,1-(y-.3)/.62),1.4),lat=(x,y)=>1-.85*smooth(.4,.9,y)*smooth(.5,.8,Math.abs(x));
    // Rostro denso según la luz y la profundidad; aún más denso en nariz, labios, contorno de los ojos y cejas.
    fill(2500,-.27,.27,-.76,-.07,inFace,(x,y)=>.3+.7*face(x,y),(x,y)=>{const v=face(x,y);add(x,y,tone(v),.22+r()*.38,{h:true,face:true,z:v-.5,t:v<.3&&r()<.5?1:0})});
    fill(400,-.05,.05,-.5,-.32,inFace,(x,y)=>.25+face(x,y)*.75,(x,y)=>{const v=face(x,y);add(x,y,tone(v),.18+r()*.3,{h:true,face:true,z:.2+v*.3,t:0})});
    fill(380,-.09,.09,-.27,-.2,(x,y)=>inFace(x,y)&&(x/.08)**2+((y+.238)/.03)**2<1,()=>.8,(x,y)=>add(x,y,r()<.35?3:r()<.7?2:1,.18+r()*.3,{h:true,face:true,z:.15,t:r()<.3?1:0}));
    for(const side of [-1,1])fill(230,side*.1-.09,side*.1+.09,-.55,-.43,(x,y)=>inFace(x,y)&&((x-side*.1)/.085)**2+((y-eyeY(side))/.052)**2<1,()=>.85,(x,y)=>{const v=face(x,y);add(x,y,tone(v+.1),.18+r()*.32,{h:true,face:true,z:v-.4})});
    fill(200,-.19,.19,-.59,-.53,(x,y)=>{const ax=Math.abs(x);return inFace(x,y)&&ax>.045&&ax<.18&&Math.abs(y-browArch(ax))<.0065*(1-.45*(ax-.045)/.135)},()=>1,(x,y)=>add(x,y,r()<.6?2:1,.18+r()*.28,{h:true,face:true,t:r()<.5?1:0}));
    fill(560,-.31,.31,-.87,-.07,(x,y)=>on(robotHead,x,y)&&(!on(robotFace,x,y)||y<hairline(x)),(x,y)=>.22+.5*smooth(-.86,-.62,y),(x,y)=>{const top=1-smooth(-.84,-.66,y);add(x,y,r()<.25*(1-top)?3:r()<.55?1:0,.26+r()*.42,{h:true,t:r()<.3+.5*top?1:0})});
    fill(200,-.3,.3,-.73,-.56,(x,y)=>on(robotFace,x,y)&&Math.abs(y-hairline(x)+.01)<.03,(x,y)=>Math.exp(-(((y-hairline(x)+.01)/.016)**2)),(x,y)=>add(x,y,r()<.3?2:1,.16+r()*.28,{h:true,face:true,t:r()<.55?1:0}));
    for(const pts of strands)for(let j=0;j<32;j++){const t=r(),f=t*(pts.length-1),a=pts[Math.floor(f)],b=pts[Math.min(pts.length-1,Math.floor(f)+1)],w=f%1,x=a[0]+(b[0]-a[0])*w+(r()-.5)*.003,y=a[1]+(b[1]-a[1])*w+(r()-.5)*.003;if(on(robotHead,x,y)&&r()<1-.55*t)add(x,y,t<.3?2:1,.16+r()*.26,{h:true,face:true,t:t>.45?1:0})}
    for(const side of [-1,1])for(let j=0;j<60;j++){const t=r(),u=1-t,x=u*u*side*.035+2*u*t*side*.1+t*t*side*.185+(r()-.5)*.004,y=u*u*-.558+2*u*t*-.603+t*t*-.57+(r()-.5)*.004;add(x,y,r()<.4?2:1,.16+r()*.26,{h:true,face:true,t:r()<.6?1:0});list[list.length-1].bw=1}
    // Cuello y hombros con densidad intermedia; hacia abajo y hacia los costados, cada vez menos, más tenues y dispersas hacia afuera.
    fill(380,-.21,.21,-.16,.05,(x,y)=>on(robotNeck,x,y)&&!on(robotHead,x,y),(x,y)=>.45+.3*g(x,y,0,-.04,.05,.06),(x,y)=>add(x,y,r()<.5?1:0,.3+r()*.45));
    const torso=(x,y)=>(.2+.35*(g(x,y,-.6,.2,.13,.08)+g(x,y,.6,.2,.13,.08))+.16*(g(x,y,-.25,.28,.15,.08)+g(x,y,.25,.28,.15,.08))+.2*(g(x,y,-.25,.1,.1,.03)+g(x,y,.25,.1,.1,.03)))*fade(y)*lat(x,y);
    fill(1900,-.82,.82,-.02,1,(x,y)=>on(robotBody,x,y)&&!on(robotNeck,x,y),torso,(x,y)=>{const sc=Math.max(smooth(.35,1,y),.8*smooth(.4,.9,y)*smooth(.55,.8,Math.abs(x))),v=torso(x,y);add(x,y,v>.45?3:r()<.6?1:0,(.3+r()*.55)*(1-.4*sc),{scatter:sc,t:r()<.15+.7*sc?1:0})});
    // Contornos (Fresnel suave): menos blancos que antes para no quemar los bordes.
    const edgeOf=(path,x,y,d=.012)=>!on(path,x+d,y)||!on(path,x-d,y)||!on(path,x,y-d)||!on(path,x,y+d);
    // Orejas con el mismo sistema de partículas: más densas y claras en el hélix y el lóbulo, pocas en la concha; profundidad
    // detrás del rostro (`ear` = lado) para que sigan los giros de la cabeza.
    const earAdd=(x,y,c,size,side,t)=>{add(x,y,c,size,{h:true,t});Object.assign(list[list.length-1],{ear:side,d:EAR_D})};
    for(const side of [-1,1]){const path=earPath[side<0?0:1],out=(x,y)=>on(path,x,y)&&!on(robotHead,x,y),bright=side<0?.12:0,cup=(x,y)=>Math.exp(-(((Math.abs(x)-.314)/.013)**2+((y+.46)/.035)**2));
      fill(110,side<0?-.35:.28,side<0?-.28:.35,-.58,-.33,out,(x,y)=>.7-.62*cup(x,y),(x,y)=>{const v=.3+bright+.3*Math.exp(-(((y+.352)/.015)**2))+.25*smooth(.33,.345,Math.abs(x))-.3*cup(x,y);earAdd(x,y,v>.55?2:v>.3?1:0,.16+r()*.28,side,v<.3?1:0)});
      fill(60,side<0?-.36:.28,side<0?-.28:.36,-.58,-.33,(x,y)=>out(x,y)&&edgeOf(path,x,y,.006),()=>1,(x,y)=>earAdd(x,y,r()<.45+bright?3:2,.2+r()*.3,side,r()<.3?1:0));
      for(let j=0;j<26;j++){const t=r(),u=1-t,x=side*(u*u*.33+2*u*t*.326+t*t*.32)+(r()-.5)*.003,y=u*u*-.53+2*u*t*-.47+t*t*-.405;if(out(x,y))earAdd(x,y,2,.16+r()*.24,side,0)}}
    fill(320,-.32,.32,-.88,-.06,(x,y)=>on(robotHead,x,y)&&edgeOf(robotHead,x,y,.01),(x,y)=>.4+.6*smooth(-.86,-.7,y),(x,y)=>add(x,y,r()<.6?2:1,.35+r()*.55,{h:true,edge:true,t:r()<.35?1:0}));
    fill(480,-.84,.84,-.15,.8,(x,y)=>on(robotTorso,x,y)&&!on(robotHead,x,y)&&edgeOf(robotTorso,x,y),(x,y)=>fade(y)*lat(x,y),(x,y)=>add(x,y,r()<.5?2:1,.4+r()*.7,{edge:true,t:r()<.35?1:0}));
    for(const p of list){if(!p.face)continue;const ax=Math.abs(p.x);
      if(p.y>-.24)p.jw=Math.min(1,(p.y+.24)/.03)*Math.max(0,Math.min(1,1-(ax-.11)/.11));
      if(p.y>-.27&&p.y<=-.24&&ax<.08)p.uw=1;if(p.y>-.59&&p.y<-.52&&ax>.035&&ax<.19)p.bw=1;if(p.y>-.42&&p.y<-.24&&ax>.12)p.cw=Math.min(1,(ax-.12)/.1)}
    for(let i=list.length-1;i>0;i--){const j=Math.floor(r()*(i+1));[list[i],list[j]]=[list[j],list[i]]}list.sort((a,b)=>(a.c*2+a.t)-(b.c*2+b.t));
    for(let gi=0;gi<8;gi++){const start=list.findIndex(p=>p.c*2+p.t===gi);let len=0;if(start>=0)while(start+len<list.length&&list[start+len].c*2+list[start+len].t===gi)len++;particleGroups.push({start:Math.max(0,start),len})}
    return list})();particleCount=particles.length;
  // Chispas: de vez en cuando una partícula se desprende del cuerpo y se apaga, u otra llega de afuera y se reintegra.
  const sparkPool=particles.map((p,i)=>!p.face&&(p.edge||p.scatter>.15)?i:-1).filter(i=>i>=0);
  function respawnSpark(sp,e){const i=sparkPool[Math.floor(Math.random()*sparkPool.length)],p=particles[i];const d=Math.hypot(p.x,p.y-.15)||1,dist=.05+Math.random()*.1;Object.assign(sp,{i,dx:p.x/d*dist+(Math.random()-.5)*.03,dy:(p.y-.15)/d*dist-.02,dur:2+Math.random()*1.8,t0:e+Math.random()*2,mode:Math.random()<.5?0:1})}
  const sparks=Array.from({length:30},()=>{const sp={};respawnSpark(sp,2.4);return sp});
  // Motas flotantes alrededor de la silueta (a .04–.18 de su borde): suben despacio y aparecen y se apagan solas.
  const motes=(()=>{const probe=document.createElement('canvas').getContext('2d'),list=[];let guard=0;while(list.length<70&&guard++<20000){const x=(Math.random()-.5)*2,y=-1+Math.random()*1.75;if(probe.isPointInPath(robotShell,x,y))continue;const dx=-x,dy=.1-y,d=Math.hypot(dx,dy)||1,near=.04+Math.random()*.14;if(!probe.isPointInPath(robotShell,x+dx/d*near,y+dy/d*near))continue;list.push({x,y,ph:Math.random(),f:.5+Math.random(),size:.5+Math.random()*.7})}return list})();
  const sky=Array.from({length:56},()=>({x:Math.random(),y:Math.random(),r:Math.random()*.6+.25,a:Math.random()*.10+.04}));
  let pointer={x:-1,y:-1};
  const glow=document.createElement('canvas');glow.width=glow.height=256;const gc=glow.getContext('2d');
  function buildGlow(){const g=gc.createRadialGradient(128,128,0,128,128,128);g.addColorStop(0,'rgba(232,246,255,1)');g.addColorStop(.025,'rgba(190,228,255,1)');g.addColorStop(.09,`rgba(${holo.blue},.7)`);g.addColorStop(.27,`rgba(${holo.deep},.18)`);g.addColorStop(.62,`rgba(${holo.blue},.035)`);g.addColorStop(1,`rgba(${holo.blue},0)`);gc.clearRect(0,0,256,256);gc.fillStyle=g;gc.fillRect(0,0,256,256)}buildGlow();
  function resize(){const b=canvas.getBoundingClientRect();width=b.width;height=b.height;ratio=Math.min(devicePixelRatio||1,1.6);canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);starCanvas.width=Math.round(innerWidth*ratio);starCanvas.height=Math.round(innerHeight*ratio);starCanvas.style.width=innerWidth+'px';starCanvas.style.height=innerHeight+'px';drawStars();if(reduced.matches)render(performance.now(),true)}
  function drawStars(){stars.setTransform(ratio,0,0,ratio,0,0);stars.clearRect(0,0,innerWidth,innerHeight);for(const s of sky){stars.fillStyle=`rgba(174,198,214,${s.a})`;stars.beginPath();stars.arc(s.x*innerWidth,s.y*innerHeight,s.r,0,Math.PI*2);stars.fill()}}
  // Partículas orbitales discretas alrededor de la cabeza y del pecho (más rápidas al pensar).
  const orbitals=Array.from({length:16},(_,i)=>({r:.4+Math.random()*.42,tilt:(Math.random()-.5)*.7,ph:Math.random()*6.28,sp:(.12+Math.random()*.16)*(Math.random()<.5?-1:1),oy:i%3===0?.18:-.42,fl:.16+Math.random()*.12,size:.6+Math.random()*.6}));
  function render(now,force=false){raf=0;if(!focused&&!force)return;const active=state!=='idle';const interval=active?1000/60:1000/30;if(!force&&now-lastFrame<interval-1){raf=requestAnimationFrame(render);return}const costStart=performance.now();const dt=Math.min(.08,(now-lastFrame)/1000||.016);lastFrame=now;elapsed+=dt;const lerp=1-Math.exp(-dt/.19);for(const key of Object.keys(motion))motion[key]+=(target[key]-motion[key])*lerp;displayLevel+=(audioLevel-displayLevel)*(1-Math.exp(-dt/.085));phase+=reduced.matches?0:dt*motion.speed;
    ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,width,height);const base=Math.min(width*.42,height*.9,380);const size=Math.min(height*.47,base*1.05);const cx=width*.5,cy=height*.5+size*.04;const level=(state==='listening'||state==='speaking')?displayLevel:0;const still=reduced.matches;const scale=size*motion.radius;const flare=state==='error'&&!still?.35*Math.max(0,1-(now-transitionAt)/900):0;
    if(Math.round(size*ratio)!==layers.key)buildLayers(size*ratio);
    const e=elapsed,talk=state==='speaking'&&!still,ease=tau=>still?1:1-Math.exp(-dt/tau);if(life.born<0)life.born=now;
    // Materialización (solo al abrir y sin movimiento reducido): partículas dispersas que convergen en el torso, el cuello y el
    // rostro; las capas aparecen, sube una onda de energía y al final se encienden los ojos.
    const m=still||skipIntro?1:Math.min(1,(now-life.born)/2200),shown=smooth(.35,.95,m),eyeOn=smooth(.82,1,m);
    stage.cx=cx;stage.cy=cy;stage.scale=scale;animate(dt,e,now,level,still,m);
    // Pose por regiones. Torso: gira hasta 3° sobre la cadera (0, .9), se desplaza (peso), se inclina hacia adelante y respira;
    // hombros: elevación propia de cada lado; cuello: mezcla torso y cabeza; cabeza: anclada al torso, con giro, cabeceo e
    // inclinación (el rostro, más adelante que el contorno, se desplaza más al girar: proyección por profundidad).
    const P=pose,pa=profile.particles,yaw=P.yaw.x,pitch=P.pitch.x,ys=Math.sin(yaw),yc=Math.cos(yaw),ps=Math.sin(pitch),pc=Math.cos(pitch);
    const tr=P.tRot.x,tc=Math.cos(tr),tsn=Math.sin(tr),tx0=P.tShift.x,lean=1+P.lean.x*.014,lift=life.lift,sL=P.shL.x+life.shBreath,sR=P.shR.x+life.shBreath,shAvg=(sL+sR)*.3;
    const ax=tx0-lean*(PIVOT_Y-.9)*tsn,ay=.9+lean*(PIVOT_Y-.9)*tc-lift-shAvg;head.x=ax+P.hx.x;head.y=ay+P.hy.x;head.a=P.roll.x+tr*.35;head.s=1+P.fwd.x;
    // Inercia: velocidad del cuerpo y de la cabeza (las partículas sueltas y los bordes se quedan un poco atrás).
    if(!still&&dt>0){const k=ease(.12);life.vx+=((ax-life.pax)/dt-life.vx)*k;life.vy+=((ay-life.pay)/dt-life.vy)*k;const hx=head.x+ys*.34,hy=head.y+ps*.2;life.hvx+=((hx-life.hpx)/dt-life.hvx)*k;life.hvy+=((hy-life.hpy)/dt-life.hvy)*k;life.hpx=hx;life.hpy=hy}life.pax=ax;life.pay=ay;
    const litT=state==='error'?[255,120,110]:state==='thinking'?holo.ice:holo.cyan;let k=ease(.25);for(let i=0;i<3;i++)life.lit[i]+=(litT[i]-life.lit[i])*k;const lit=life.lit.map(Math.round).join(',');
    const flick=still?1:.975+.025*Math.sin(e*23)*Math.sin(e*7.3),bright=flick*(1+(still?0:.04*noise(e*.6,9)))*(1+level*.28);
    const drawLayer=L=>ctx.drawImage(L.c,L.x0*scale,L.y0*scale,L.w*scale,L.h*scale);
    const headSpace=(H=head)=>{ctx.translate(H.x*scale,H.y*scale);ctx.rotate(H.a);ctx.scale(H.s,H.s);ctx.translate(0,-PIVOT_Y*scale)};
    // Al cabecear, el mentón está más atrás que los ojos: la profundidad vertical es el 60 % de la horizontal.
    const plane=(dep,S=ys,C=yc,PS=ps,PC=pc)=>{ctx.translate(dep*S*scale,(HEAD_C+dep*.6*PS)*scale);ctx.scale(C,PC);ctx.translate(0,-HEAD_C*scale)};
    const earSpace=side=>{const ax=side*EAR_X;ctx.translate((ax*yc+EAR_D*ys)*scale,(HEAD_C+EAR_D*.6*ps)*scale);ctx.scale((1-side*ys*2.5)*yc,pc);ctx.translate(-ax*scale,-HEAD_C*scale)};
    const torsoSpace=()=>{ctx.translate(tx0*scale,(.9-lift-shAvg)*scale);ctx.rotate(tr);ctx.scale(lean,lean);ctx.transform(1,(sL-sR)*.5/.6,0,1,0,0);ctx.translate(0,-.9*scale)};
    const headSpeed=Math.hypot(life.hvx,life.hvy);trail.push({x:head.x,y:head.y,a:head.a,s:head.s,ys,yc,ps,pc});if(trail.length>7)trail.shift();
    ctx.save();ctx.translate(cx,cy);
    ctx.globalAlpha=Math.min(1,shown*(.8+level*.4+flare));drawLayer(layers.ambient);
    const gsize=scale*(1.3+level*.3);ctx.globalAlpha=Math.min(1,(motion.glow*.2+level*.2+flare)*shown);ctx.drawImage(glow,head.x*scale-gsize/2,(head.y-.37)*scale-scale*.05-gsize/2,gsize,gsize);
    ctx.globalAlpha=flick*shown;ctx.save();torsoSpace();drawLayer(layers.body);ctx.restore();
    for(const side of [-1,1]){ctx.save();headSpace();earSpace(side);drawLayer(layers.ears[side<0?0:1]);ctx.restore()}
    ctx.save();headSpace();ctx.save();plane(.1);drawLayer(layers.head);ctx.restore();plane(.34);drawLayer(layers.face);ctx.restore();
    ctx.globalCompositeOperation='lighter';ctx.globalAlpha=Math.min(1,(.2+motion.glow*.16+level*.3+flare)*flick*shown);ctx.save();torsoSpace();drawLayer(layers.bodyBloom);ctx.restore();ctx.save();headSpace();plane(.2);drawLayer(layers.headBloom);ctx.restore();
    // Estela de luz: en los movimientos rápidos de la cabeza queda un eco tenue de su resplandor.
    const trailA=still||trail.length<7?0:Math.min(.3,Math.max(0,headSpeed-.05)*2.2)*pa*shown;if(trailA>.01){const T=trail[0];ctx.globalAlpha=trailA;ctx.save();headSpace(T);plane(.2,T.ys,T.yc,T.ps,T.pc);drawLayer(layers.headBloom);ctx.restore()}ctx.globalAlpha=1;
    // Energía: la onda de la materialización; ondas que suben del núcleo del pecho a la cabeza (al pensar, seguidas) y anillos
    // de luz que salen del núcleo, recortados por el cuerpo.
    if(!still){ctx.save();torsoSpace();ctx.scale(scale,scale);ctx.clip(robotShell);
      const band=(y,a,h=.06)=>{const gr=ctx.createLinearGradient(0,y-h,0,y+h);gr.addColorStop(0,`rgba(${holo.cyan},0)`);gr.addColorStop(.5,`rgba(${holo.cyan},${a.toFixed(3)})`);gr.addColorStop(1,`rgba(${holo.cyan},0)`);ctx.fillStyle=gr;ctx.fillRect(-1,y-h,2,h*2)};
      if(m<1&&m>.5)band(1-smooth(.5,1,m)*2,.22);
      for(const w of life.waves){const u=(e-w.t0)/w.dur;if(u<0||u>1)continue;band(.3-1.25*(1-(1-u)**2),Math.min(.12,.09*w.a*pa)*bump(u),.04+.03*u)}
      ctx.lineWidth=1.2/scale;for(const q of life.pulses){const u=(e-q.t0)/1.6;if(u<0||u>1)continue;ctx.strokeStyle=`rgba(${lit},${(Math.min(1,q.a*pa)*.4*(1-u)**1.5).toFixed(3)})`;ctx.beginPath();ctx.ellipse(0,.3,.03+u*.55,(.03+u*.55)*.8,0,0,Math.PI*2);ctx.stroke()}
      ctx.restore()}
    // Partículas por grupo. Ruido propio (muy poco en el rostro); al pensar, más actividad y una onda coordinada en el cuerpo;
    // hacia abajo se dispersan hacia afuera; mandíbula, labio, cejas y mejillas mueven las del rostro; luego cada una toma la
    // pose de su región (cabeza en 3D, cuello, hombros, torso) con un poco de inercia; durante la materialización convergen.
    const colors=[holo.deep,holo.blue,holo.cyan,holo.ice],hc=Math.cos(head.a),hs=Math.sin(head.a),frac=particleCount/particles.length,jaw=expr.open*.012,upper=expr.open*.0025,cheek=expr.open*.003,cheekUp=P.cheek.x*.005,brow=P.brow.x,browA=P.browA.x*.004,wave=life.think>.02&&!still,amp0=1+life.think*.8*pa,nx=head.x-ax,ny=head.y-ay;
    let PX=0,PY=0;
    const place=(p,x,y)=>{if(p.h){if(p.ear)x=p.ear*EAR_X+(x-p.ear*EAR_X)*(1-p.ear*ys*2.5);const hy=y-HEAD_C;x=x*yc+p.d*ys;y=HEAD_C+hy*pc+p.d*.6*ps;const dx=x,dy=y-PIVOT_Y;PX=head.x+head.s*(dx*hc-dy*hs);PY=head.y+head.s*(dx*hs+dy*hc);if(p.lag){PX-=life.hvx*p.lag;PY-=life.hvy*p.lag}}
      else{y-=p.sw*(p.x<0?sL:sR);const dy=y-.9;PX=tx0+lean*(x*tc-dy*tsn);PY=.9+lean*(x*tsn+dy*tc)-lift*p.lift-shAvg;if(p.nk){PX+=p.nk*nx;PY+=p.nk*ny*.6}if(p.lag){PX-=life.vx*p.lag;PY-=life.vy*p.lag}}};
    for(let gi=0;gi<8;gi++){const G=particleGroups[gi];if(!G.len)continue;const c=gi>>1;ctx.fillStyle=`rgba(${colors[c]},${Math.min(1,((gi&1)?.32:c===0?.7:.58)*bright*(.35+.65*m)).toFixed(3)})`;ctx.beginPath();
      for(let i=G.start,end=G.start+Math.round(G.len*frac);i<end;i++){const p=particles[i];let x=p.x,y=p.y;
        if(!still){const amp=p.face||p.ear?.0012:(p.edge?.003:.0024)*amp0;x+=(Math.sin(e*p.f1+p.ph1)+.5*Math.sin(e*p.f2+p.ph2))*amp;y+=(Math.cos(e*p.f2+p.ph1)+.5*Math.sin(e*p.f1*.7+p.ph2))*amp;
          if(p.scatter){x+=(p.x<0?-1:1)*p.scatter*(.02+.015*Math.sin(e*.23+p.ph1))+Math.sin(e*.19+p.ph2)*.02*p.scatter;y+=Math.cos(e*.17+p.ph1)*.018*p.scatter}
          if(wave&&!p.face)x+=.004*life.think*pa*Math.sin(y*14-e*4)}
        if(level>0&&p.edge){const dx=x,dy=y+.3,dist=Math.hypot(dx,dy)||1,push=level*.015*(talk?.55+.45*Math.sin(e*9-dist*14):1);x+=dx/dist*push;y+=dy/dist*push}
        if(p.h){if(p.jw)y+=p.jw*jaw;if(p.uw)y-=upper;if(p.bw)y-=brow+(p.x<0?browA:0);if(p.cw){x+=(p.x<0?-1:1)*p.cw*cheek;y-=p.cw*cheekUp}}
        place(p,x,y);x=PX;y=PY;
        if(m<1){const q=Math.min(1,Math.max(0,(m-p.delay)/.55)),u=1-(1-q)**3;x+=p.sx*(1-u);y+=p.sy*(1-u)}
        const s=p.size*(.78+.22*Math.sin(e*p.f1*1.7+p.ph2));ctx.rect(x*scale,y*scale,s,s)}ctx.fill()}
    // Calidad adaptable: si el equipo no alcanza (ya se quitaron partículas), tampoco hay chispas, motas ni órbitas.
    if(!still&&m>=1&&frac>.75){
      for(const sp of sparks){const t=(e-sp.t0)/sp.dur;if(t>1){respawnSpark(sp,e);continue}if(t<0)continue;const p=particles[sp.i],q=sp.mode?1-t:t,f=q*q*(3-2*q);place(p,p.x+sp.dx*f,p.y+sp.dy*f);const s=1+(1-t)*.5;ctx.fillStyle=`rgba(${holo.ice},${(Math.sin(Math.PI*t)*.55*bright).toFixed(3)})`;ctx.fillRect(PX*scale-s/2,PY*scale-s/2,s,s)}
      for(const mo of motes){const cyc=(e*.02*mo.f+mo.ph)%1;ctx.fillStyle=`rgba(${holo.cyan},${(.22*Math.sin(Math.PI*cyc)*bright).toFixed(3)})`;ctx.fillRect((mo.x+tx0+Math.sin(e*.3*mo.f+mo.ph*6)*.01)*scale,(mo.y+.05-cyc*.1)*scale,mo.size,mo.size)}
      const count=Math.min(orbitals.length,Math.round(10*pa+6*life.think));for(let j=0;j<count;j++){const o=orbitals[j],ct=Math.cos(o.tilt),st=Math.sin(o.tilt),ox=o.oy<0?head.x:tx0,oy=o.oy<0?head.y-.37:o.oy-lift;
        for(let t=0;t<3;t++){const th=o.ph+e*o.sp*(1+1.6*life.think)-t*.06*Math.sign(o.sp),x0=Math.cos(th)*o.r,y0=Math.sin(th)*o.r*o.fl,front=.5+.5*Math.sin(th);
          ctx.fillStyle=`rgba(${holo.ice},${(.26*(.3+.7*front)*(1-t*.33)*bright*Math.min(1,pa)).toFixed(3)})`;const s=o.size*(t?.7:1);ctx.fillRect((ox+x0*ct-y0*st)*scale-s/2,(oy+x0*st+y0*ct)*scale-s/2,s,s)}}}
    // Rostro vivo (en el espacio de la cabeza; cada pieza en su plano de profundidad).
    ctx.save();headSpace();ctx.lineCap='round';ctx.globalAlpha=shown;
    if(wave){ctx.save();plane(.12);ctx.scale(scale,scale);ctx.setLineDash([.007,.06]);ctx.lineDashOffset=-e*.1;ctx.lineWidth=1.1/scale;ctx.strokeStyle=`rgba(${holo.ice},${(.5*life.think).toFixed(3)})`;ctx.shadowColor=`rgba(${holo.cyan},.8)`;ctx.shadowBlur=4;ctx.stroke(robotCircuits);ctx.stroke(robotStrands);ctx.restore();
      ctx.save();plane(.3);ctx.scale(scale,scale);ctx.setLineDash([.007,.06]);ctx.lineDashOffset=-e*.1;ctx.lineWidth=1.1/scale;ctx.strokeStyle=`rgba(${holo.ice},${(.5*life.think).toFixed(3)})`;ctx.shadowColor=`rgba(${holo.cyan},.8)`;ctx.shadowBlur=4;ctx.stroke(robotFace);ctx.restore()}
    // Sensores cyan dentro de cada oreja (en la concha): pequeños; al escuchar laten con la voz y emiten un anillo que se
    // expande; al pensar gira un arco corto. Siguen la transformación de su oreja.
    const sensor=Math.min(1,.35+life.listen*(.3+level*.6)+(talk?level*.25:0)+flare);
    for(const side of [-1,1]){ctx.save();earSpace(side);ctx.scale(scale,scale);const sx=side*EAR_SENSOR[0],sy=EAR_SENSOR[1];ctx.strokeStyle=ctx.fillStyle=`rgba(${lit},${sensor.toFixed(3)})`;
      ctx.lineWidth=.9/scale;ctx.beginPath();ctx.arc(sx,sy,.0125,0,Math.PI*2);ctx.stroke();ctx.shadowColor=`rgba(${lit},.9)`;ctx.shadowBlur=3+life.listen*(3+level*6);ctx.beginPath();ctx.arc(sx,sy,.0045+.0015*life.listen*level,0,Math.PI*2);ctx.fill();ctx.shadowBlur=0;
      if(!still&&life.listen>.02)for(let j=0;j<2;j++){const u=(e*.9+j*.5)%1;ctx.globalAlpha=shown*life.listen*(1-u)*(.35+level*.5);ctx.lineWidth=.7/scale;ctx.beginPath();ctx.arc(sx,sy,.013+u*.02,0,Math.PI*2);ctx.stroke()}
      if(wave){const a=e*2.4*side;ctx.globalAlpha=shown*life.think;ctx.lineWidth=1/scale;ctx.beginPath();ctx.arc(sx,sy,.019,a,a+1.6);ctx.stroke()}ctx.globalAlpha=shown;ctx.restore()}
    plane(.34);ctx.scale(scale,scale);
    // Cejas: partículas tenues en arco suave (el extremo interior nunca baja más que el exterior: sin gesto de enojo), más
    // gruesas al inicio y finas en la cola; suben con la atención y los acentos, cada una con su propio movimiento (curiosidad,
    // ruido lento); al concentrarse el interior baja apenas y, al comprender (error), sube.
    ctx.globalCompositeOperation='source-over';ctx.fillStyle=`rgba(${holo.ice},.085)`;ctx.beginPath();
    for(const side of [-1,1]){const l=brow+(side<0?browA:0)+(still?0:.0008*noise(e*.4,side+40)),c=.0025*P.browIn.x;
      for(let j=0;j<=10;j++){const ax=.045+j*.0135,w=1-j/10;ctx[j?'lineTo':'moveTo'](side*ax,browArch(ax)-l*(.6+.4*w)+c*w-.003*(.4+.6*w))}
      for(let j=10;j>=0;j--){const ax=.045+j*.0135,w=1-j/10;ctx.lineTo(side*ax,browArch(ax)-l*(.6+.4*w)+c*w+.0025*(.4+.6*w))}ctx.closePath()}ctx.fill();
    // Ojos cálidos: brillo un 65 % menor; esclerótica tenue (no un hueco oscuro), iris turquesa con pupila oscura y dos reflejos
    // pequeños; párpado superior relajado (abre un 7 % menos) y sin contorno blanco; al sonreír sube el párpado inferior. La
    // mirada (que se adelanta a la cabeza) mueve el iris; el párpado superior sube al mirar arriba y baja al mirar abajo.
    const blinkT=(e-eyes.blinkAt)/.15,blink=still||blinkT<0||blinkT>1?0:Math.sin(blinkT*Math.PI),gx=eyes.x+P.lookX.x*.017,gy=eyes.y+P.lookY.x*.008,lidLift=Math.max(0,-gy)*3,smileEye=Math.max(0,P.cheek.x)*.05,
      open=Math.max(.04,(1-blink*.96)*(.93*P.eye.x+lidLift-smileEye)*(1-Math.max(0,gy)*7)),eg=eyes.glow*.35,ia=Math.min(.95,.72+.2*eyes.glow).toFixed(3);
    for(const side of [-1,1]){ctx.save();ctx.translate(side*EYE_X,eyeY(side));const halo=ctx.createRadialGradient(0,0,0,0,0,.055);halo.addColorStop(0,`rgba(${lit},${(.28*eg*(1-blink)).toFixed(3)})`);halo.addColorStop(1,`rgba(${lit},0)`);ctx.globalCompositeOperation='lighter';ctx.fillStyle=halo;ctx.fillRect(-.06,-.06,.12,.12);
      ctx.translate(0,.011);ctx.scale(side,open);ctx.translate(0,-.011);ctx.globalCompositeOperation='source-over';
      const sclera=ctx.createLinearGradient(0,-.026,0,.016);sclera.addColorStop(0,`rgba(${dark},.32)`);sclera.addColorStop(.45,`rgba(${holo.ice},.21)`);sclera.addColorStop(1,`rgba(${holo.ice},.13)`);ctx.fillStyle=sclera;ctx.fill(eyeShape);ctx.save();ctx.clip(eyeShape);
      const ix=gx*side+(still?0:.0005*Math.sin(e*9.1)),iy=gy,iris=ctx.createRadialGradient(ix,iy-.002,0,ix,iy,.019);iris.addColorStop(0,`rgba(150,236,236,${ia})`);iris.addColorStop(.38,`rgba(62,202,212,${ia})`);iris.addColorStop(.78,`rgba(30,140,172,${ia})`);iris.addColorStop(1,`rgba(18,74,112,${ia})`);
      ctx.fillStyle=iris;ctx.shadowColor=`rgba(${lit},.3)`;ctx.shadowBlur=2+level*2+flare*4;ctx.beginPath();ctx.arc(ix,iy,.019,0,Math.PI*2);ctx.fill();ctx.shadowBlur=0;
      ctx.strokeStyle=`rgba(${holo.ice},.12)`;ctx.lineWidth=.5/scale;ctx.beginPath();for(let j=0;j<16;j++){const a=j*Math.PI/8+.2;ctx.moveTo(ix+Math.cos(a)*.0078,iy+Math.sin(a)*.0078);ctx.lineTo(ix+Math.cos(a)*.0165,iy+Math.sin(a)*.0165)}ctx.stroke();
      ctx.strokeStyle='rgba(14,52,86,.5)';ctx.lineWidth=.8/scale;ctx.beginPath();ctx.arc(ix,iy,.0185,0,Math.PI*2);ctx.stroke();
      ctx.fillStyle=`rgba(${dark},.85)`;ctx.beginPath();ctx.arc(ix,iy,.006+.0008*life.listen,0,Math.PI*2);ctx.fill();
      ctx.fillStyle='rgba(255,255,255,.55)';ctx.beginPath();ctx.arc(ix-.006*side,iy-.006,.0024,0,Math.PI*2);ctx.fill();ctx.fillStyle='rgba(255,255,255,.22)';ctx.beginPath();ctx.arc(ix+.005*side,iy+.004,.0011,0,Math.PI*2);ctx.fill();
      const lid=ctx.createLinearGradient(0,-.026,0,.002);lid.addColorStop(0,`rgba(${dark},.45)`);lid.addColorStop(1,`rgba(${dark},0)`);ctx.fillStyle=lid;ctx.fillRect(-.06,-.03,.12,.032);ctx.restore();
      ctx.strokeStyle=`rgba(${holo.ice},.34)`;ctx.lineWidth=1.1/scale;ctx.beginPath();ctx.moveTo(-.057,.004);ctx.bezierCurveTo(-.038,-.02,.018,-.027,.058,-.004);ctx.stroke();ctx.strokeStyle=`rgba(${holo.ice},.13)`;ctx.lineWidth=.7/scale;ctx.beginPath();ctx.moveTo(-.052,.006);ctx.bezierCurveTo(-.025,.016,.03,.014,.054,-.002);ctx.stroke();ctx.restore()}
    // Mejillas: suben y toman un poco de luz con la sonrisa.
    if(P.cheek.x>.02)for(const side of [-1,1]){const cg=ctx.createRadialGradient(side*.14,-.385,0,side*.14,-.385,.06);cg.addColorStop(0,`rgba(${holo.ice},${(.07*Math.min(1.5,P.cheek.x)).toFixed(3)})`);cg.addColorStop(1,`rgba(${holo.ice},0)`);ctx.fillStyle=cg;ctx.fillRect(side*.14-.06,-.445,.12,.12)}
    // Labios naturales, cerrados en reposo: el superior más fino con arco de Cupido suave, el inferior un poco más lleno;
    // comisuras apenas elevadas (sonrisa sutil que crece con la expresión, nunca fija); la mandíbula baja con la voz y el
    // ancho cambia con la sonrisa y con los ataques de la voz.
    const o=expr.open,sm=.0032+P.smile.x,sr=sm+.0005,up=o*.003,jw=o*.012,W=.064;ctx.save();ctx.translate(0,-.24);ctx.scale(1+Math.max(-.1,Math.min(.18,P.wide.x)),1);ctx.translate(0,.24);
    ctx.fillStyle=`rgba(${holo.ice},.2)`;ctx.beginPath();ctx.moveTo(-W,-.2405-sm);ctx.bezierCurveTo(-.045,-.246,-.026,-.257-up,-.01,-.2545-up);ctx.quadraticCurveTo(0,-.251-up,.01,-.2545-up);ctx.bezierCurveTo(.026,-.257-up,.045,-.246,W,-.2405-sr);ctx.quadraticCurveTo(0,-.2375,-W,-.2405-sm);ctx.fill();
    ctx.strokeStyle=`rgba(${holo.ice},.2)`;ctx.lineWidth=.8/scale;ctx.beginPath();ctx.moveTo(-W*.92,-.243-sm);ctx.bezierCurveTo(-.045,-.247,-.026,-.257-up,-.01,-.2545-up);ctx.quadraticCurveTo(0,-.251-up,.01,-.2545-up);ctx.bezierCurveTo(.026,-.257-up,.045,-.247,W*.92,-.243-sr);ctx.stroke();
    if(o>.02){ctx.fillStyle=`rgba(${dark},.55)`;ctx.beginPath();ctx.ellipse(0,-.2385+jw*.45,.044,.0015+jw*.42,0,0,Math.PI*2);ctx.fill()}
    ctx.fillStyle=`rgba(${holo.ice},.27)`;ctx.beginPath();ctx.moveTo(-W*.9,-.2385-sm*.7+jw*.8);ctx.quadraticCurveTo(0,-.236+jw,W*.9,-.2385-sr*.7+jw*.8);ctx.bezierCurveTo(.038,-.213+jw,-.038,-.213+jw,-W*.9,-.2385-sm*.7+jw*.8);ctx.fill();
    const shine=ctx.createRadialGradient(-.004,-.224+jw,0,-.004,-.224+jw,.028);shine.addColorStop(0,`rgba(${holo.ice},.18)`);shine.addColorStop(1,`rgba(${holo.ice},0)`);ctx.fillStyle=shine;ctx.fillRect(-.032,-.236+jw,.064,.022);
    ctx.lineCap='round';for(const side of [-1,1]){const y0=-.2405-(side<0?sm:sr);ctx.fillStyle=`rgba(${dark},.16)`;ctx.beginPath();ctx.arc(side*(W+.002),y0+.001,.003,0,Math.PI*2);ctx.fill();
      const lift=Math.min(.2,Math.max(0,P.smile.x)*30);if(lift>.01){ctx.strokeStyle=`rgba(${holo.ice},${lift.toFixed(3)})`;ctx.lineWidth=.7/scale;ctx.beginPath();ctx.moveTo(side*W,y0);ctx.quadraticCurveTo(side*(W+.006),y0-.001,side*(W+.008),y0-.005);ctx.stroke()}}
    ctx.strokeStyle=`rgba(${holo.ice},.36)`;ctx.lineWidth=.9/scale;ctx.beginPath();ctx.moveTo(-W,-.2405-sm);ctx.quadraticCurveTo(0,-.2378+jw*.3,W,-.2405-sr);ctx.stroke();
    ctx.globalCompositeOperation='lighter';ctx.strokeStyle=`rgba(${lit},${Math.min(1,.1+o*.5+flare).toFixed(3)})`;ctx.lineWidth=1/scale;ctx.beginPath();ctx.moveTo(-W,-.2405-sm);ctx.quadraticCurveTo(0,-.2378+jw*.3,W,-.2405-sr);ctx.stroke();ctx.restore();ctx.restore();
    // Cuerpo vivo: flujos por el cuello y las clavículas al pensar; el núcleo del pecho late (más al pensar y con cada pulso).
    ctx.save();torsoSpace();ctx.scale(scale,scale);ctx.globalAlpha=shown;
    if(wave){ctx.setLineDash([.009,.07]);ctx.lineDashOffset=-e*.12;ctx.lineWidth=1.1/scale;ctx.strokeStyle=`rgba(${holo.ice},${(.45*life.think).toFixed(3)})`;ctx.shadowColor=`rgba(${holo.cyan},.8)`;ctx.shadowBlur=4;ctx.stroke(bodyLines);ctx.setLineDash([]);ctx.shadowBlur=0}
    let kick=0;for(const q of life.pulses){const u=(e-q.t0)/.5;if(u>=0&&u<1)kick=Math.max(kick,q.a*(1-u))}
    const beat=still?0:(.5+.5*Math.sin(e*(1.3+1.7*life.think)))*(.12+.3*life.think)+kick*.35,coreA=Math.min(1,.42+motion.glow*.22+level*.45+beat+flare),cr=.024*(1+level*.2+beat*.3),cg=ctx.createRadialGradient(0,.3,0,0,.3,cr*3);cg.addColorStop(0,`rgba(${holo.ice},${coreA.toFixed(3)})`);cg.addColorStop(.25,`rgba(${lit},${(coreA*.7).toFixed(3)})`);cg.addColorStop(1,`rgba(${lit},0)`);ctx.fillStyle=cg;ctx.beginPath();ctx.arc(0,.3,cr*3,0,Math.PI*2);ctx.fill();
    ctx.strokeStyle=`rgba(${lit},${(coreA*.7).toFixed(3)})`;ctx.lineWidth=1/scale;ctx.beginPath();ctx.arc(0,.3,cr*1.5,0,Math.PI*2);ctx.stroke();ctx.restore();ctx.restore();
    if((state==='listening'||state==='speaking')&&!still){const hy=cy+(head.y-.37)*scale,hx=cx+head.x*scale;for(let j=0;j<3;j++){const progress=(elapsed*.43+j/3)%1;ctx.strokeStyle=`rgba(${state==='listening'?holo.cyan:holo.blue},${(1-progress)*(.06+level*.28)})`;ctx.lineWidth=.8;ctx.beginPath();ctx.ellipse(hx,hy,scale*(.4+progress*.6),scale*(.5+progress*.6),0,0,Math.PI*2);ctx.stroke()}}
    if(flare>0){ctx.fillStyle=`rgba(233,133,105,${flare*.08})`;ctx.fillRect(0,0,width,height)}
    renderCount++;renderCost+=performance.now()-costStart;if(now-statsAt>1500){$('render-stats').textContent=`${Math.round(renderCount*1000/(now-statsAt))} fps · ${particleCount} partículas · ${(renderCost/renderCount).toFixed(1)} ms/dibujo`;if(renderCost/renderCount>14&&particleCount>particles.length*.6)particleCount-=200;renderCount=0;renderCost=0;statsAt=now}if(!reduced.matches&&focused)raf=requestAnimationFrame(render)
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

  // Medio ancho del centro (antes, radio de la galaxia): la silueta de render() cabe dentro.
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
  // Desplaza el escenario lo justo para que silueta e indicador no queden bajo el panel,
  // sin sacar por la izquierda la silueta ni la barra de entrada. En ventanas anchas es leve.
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
  // En pausa el backend apaga el modelo; aquí se congela la silueta (igual que sin foco)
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
  // El holograma reacciona al cursor, a la escritura, al envío y al micrófono (solo la animación; nada de la conversación).
  document.addEventListener('pointermove',e=>{pointer={x:e.clientX,y:e.clientY};life.pointerAt=performance.now()});
  $('message-input').addEventListener('input',e=>{const r=e.target.getBoundingClientRect();life.typeX=r.left+Math.min(r.width-24,24+e.target.value.length*7);life.typeY=r.top+r.height/2;life.typingAt=performance.now()});
  $('composer').addEventListener('submit',()=>{if($('message-input').value.trim())cue('enviar')},true);$('listen-button').addEventListener('click',()=>cue('microfono'));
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
  window.HelioUI={setState:window.setState,setAudioLevel:window.setAudioLevel,addMessage,receive:showSnapshot,debug:simulate,demo:runDemo,toggleHistory,closePanel,power,togglePowerMenu,toggleOptionsMenu,restoreSession,splitSubtitles:splitSentences,setMotionProfile:name=>{if(!MOTION_PROFILES[name])return profileName;profileName=name;profile=MOTION_PROFILES[name];try{localStorage.setItem('helio.movimiento',name)}catch{}return name},getMetrics:()=>({motion:profileName,gesture:act&&elapsed-act.t0<act.dur?act.name:beh?.name||'',pose:Object.fromEntries(Object.entries(pose).map(([k,v])=>[k,+v.x.toFixed(4)])),scale:Math.round(stage.scale),power:suspendedUI?'suspended':'on',core:$('core-state').textContent,state,particles:particleCount,focused,reducedMotion:reduced.matches,simulation,palette:document.documentElement.dataset.palette,panel:openPanel?.id||null,subtitles:copy.dataset.view,shown:exchange?.shown??0,sentences:exchange?.sentences.length??0,render:$('render-stats').textContent})};
  resize();layoutCore();startRendering();
})();
