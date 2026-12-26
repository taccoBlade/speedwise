/* Original axonometric concept illustrations. Coordinates are drawing units only. */
function treatmentDiagramSvg(id) {
  const night = id === "T9";
  const ink = "#18344b", white = "#fffdf2", amber = "#ffc637";
  const iso = (x,y,z=0) => [35+x+y*.83, 115-x*.324+y*.56-z];
  const path = a => a.map(p => iso(...p).map(n => +n.toFixed(2)).join(",")).join(" ");
  let g = `<svg viewBox="0 -30 420 243" role="img" aria-label="${id} conceptual road layout" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <pattern id="mesh${id}" patternUnits="userSpaceOnUse" width="20" height="20"><path d="M0 20V0H20" fill="none" stroke="${night?"#adc5dd":"#7498ab"}" stroke-width=".65" opacity=".28"/></pattern>
      <pattern id="stone${id}" patternUnits="userSpaceOnUse" width="8" height="8"><path d="M1 5h2M5 3h1" stroke="#fbf6e4" stroke-width="1" opacity=".23"/></pattern>
      <filter id="roadShadow${id}" x="-15%" y="-20%" width="140%" height="150%"><feDropShadow dx="4" dy="8" stdDeviation="5" flood-color="#061832" flood-opacity=".23"/></filter>
      <linearGradient id="pave${id}" x1="0" y1="0" x2=".85" y2="1"><stop stop-color="${night ? "#14263c" : "#344656"}"/><stop offset="1" stop-color="${night ? "#334458" : "#63788a"}"/></linearGradient>
      <radialGradient id="light${id}"><stop stop-color="#fff6be" stop-opacity=".8"/><stop offset="1" stop-color="#ffdf6e" stop-opacity="0"/></radialGradient>
    </defs>
    <rect y="-30" width="420" height="243" fill="${night ? "#182d46" : "#edf3f6"}"/>
    <rect y="-30" width="420" height="243" fill="url(#mesh${id})"/>`;
  function face(points,fill) { g += `<polygon points="${path(points)}" fill="${fill}"/>`; }
  function line(points,stroke,width=1.5) { g += `<polyline points="${path(points)}" stroke="${stroke}" stroke-width="${width}" stroke-linecap="round" fill="none"/>`; }
  function plate(x,y,w,d,c,h=0) {
    face([[x,y,h],[x+w,y,h],[x+w,y+d,h],[x,y+d,h]],c);
  }
  function block(x,y,w,d,h,c,side="#667780") {
    face([[x,y],[x,y+d],[x,y+d,h],[x,y,h]],side);
    face([[x,y+d],[x+w,y+d],[x+w,y+d,h],[x,y+d,h]],side);
    plate(x,y,w,d,c,h);
  }
  function oval(x,y,z,w,h,c) {
    const [cx,cy]=iso(x,y,z);
    g+=`<ellipse cx="${cx}" cy="${cy}" rx="${w}" ry="${h}" fill="${c}"/>`;
  }
  function upright(x,y,height) {
    line([[x,y],[x+37,y+2]],"#112d463d",3);
    line([[x,y],[x,y,height]],ink,3.6);
    line([[x-1,y],[x-1,y,height]],"#bec9c8",1.4);
  }
  function plateSign(x,y,z,w,h,c) { face([[x,y,z],[x,y+w,z],[x,y+w,z+h],[x,y,z+h]],c); }
  // x increases from the near approach. Drivers on that approach keep to y < 56.
  // The sign faces look toward x=0. Show only the back of opposing signs.
  function hazard(x,y,leftObstacle,z=5) {
    const [a,b]=iso(x,y,z);
    const slope=leftObstacle ? 1 : -1;
    const code=leftObstacle?"left":"right";
    g+=`<g data-hazard="${code}" transform="matrix(.84 .27 0 1 ${a} ${b})">
      <rect x="-1.4" y="-9" width="2.8" height="9" fill="#444e52"/>
      <rect x="-5.4" y="-35" width="10.8" height="31" fill="#141b24"/>
      <g transform="scale(${slope} 1)" fill="#ffdb38">
        <path d="M-5-35h5l5 5v5zM-5-30l10 10v5l-10-10zM-5-20l10 10v5L-5-15zM-5-10l5 5h-5z"/>
      </g></g>`;
  }
  function keepLeft(x,y,back=false) {
    const [a,b]=iso(x,y,5);
    g+=`<g data-sign="${back?"rear":"keep-left"}" transform="matrix(.88 .23 0 1 ${a} ${b})">
      <rect x="-1.8" width="3.6" y="-37" height="37" fill="#344356"/>
      <circle cy="-40" r="11.5" fill="${back?"#9ba9b7":"#114fa5"}" stroke="${back?"#687888":"white"}" stroke-width="1.3"/>
      ${back?'<path d="M-8-44H8M-8-36H8M0-49v48" stroke="#596677" stroke-width="2.6"/>':
      '<path d="M3-48 8-43 -1-37 -1-34 -7.5-32.5 -6-39 -3-39Z" fill="#fff"/>'}
    </g>`;
    if (!back) {
      // The marker below a keep-left board falls toward the usable (left) side.
      const [u,v] = iso(x,y,6);
      g+=`<g transform="matrix(.86 .23 0 1 ${u} ${v})"><rect x="-4.5" y="-26" width="9" height="25" fill="#101b26"/><path d="M-4-21l5-5h3v2l-8 8zm0 10 8-8v5l-8 8zm2 10 6-8v5L1-1z" fill="#ffdd4b"/></g>`;
    }
  }
  function arrow(x,y,d) {
    const pts=[[0,-1.6],[20,-1.6],[18,-5],[33,0],[18,5],[20,1.6],[0,1.6]];
    g+=`<g data-flow="${d===1?"approach":"departure"}">`;
    face(pts.map(([dx,dy])=>[x+d*dx,y+dy]),white);
    g+="</g>";
  }
  function crossing(x,z) {
    for(let y=9;y<104;y+=11) plate(x,y,33,6,white,z);
  }
  function island(points) {
    const raised=points.map(([x,y])=>[x,y,5]);
    face(points,"#273848");
    for(let i=0;i<points.length;i++){
      const j=(i+1)%points.length;
      face([points[i],points[j],raised[j],raised[i]],i%2?"#66717c":"#a3aeb3");
    }
    face(raised,"#ced2c5");
    line([...raised,raised[0]],white,1.7);
  }
  function gatewayFootways() {
    for(const y of [-16,112]) {
      block(70,y,120,16,5,"#c2c5c0","#7f8a8b");
      for(let x=70;x<190;x+=10) plate(x,y+12,10,4,(x/10)%2?white:ink,5.2);
    }
  }
  function checker(x,dir) {
    for(let row=0;row<2;row++) for(let i=0;i<16;i++)
      plate(x+(row+(dir<0?1:0))*dir*6,5+i*6.375,6,6.4,(i+row)%2?white:"#16202c");
  }
  const turf = night ? "#345451" : "#9eaf9a";
  g+=`<g class="road-context" filter="url(#roadShadow${id})">`;
  block(0,-18,260,148,-10,turf,night ? "#102036" : "#688579");
  plate(0,-18,260,148,turf);
  plate(0,-5,260,122,night ? "#485568" : "#c6bb9d");
  plate(0,0,260,112,`url(#pave${id})`);
  face([[0,0],[0,112],[0,112,-6],[0,0,-6]],night ? "#142436" : "#344354");
  face([[0,0],[0,112],[0,112,-2],[0,0,-2]],"#172c3b");
  face([[0,0,-6],[0,112,-6],[0,112,-9],[0,0,-9]],"#afa797");
  face([[0,130,-3],[260,130,-3],[260,130,-10],[0,130,-10]],"#928977");
  face([[0,130,-3],[260,130,-3],[260,130,-10],[0,130,-10]],`url(#stone${id})`);
  for(const y of [-11,123]) for(const x of [19,58,208,247]){
    line([[x,y],[x+9,y+1]],"#1b344344",2.5);
    line([[x,y],[x,y,13]],"#384654",3);
    line([[x,y,6],[x,y,13]],white,3);
    line([[x,y,9],[x,y,11]],amber,2.8);
  }
  if(id!=="T2" && !night) for (const y of [4,106]) plate(0,y,260,2,white);
  for(let x=6;x<259;x+=27) {
    if (["T2","T8","T4"].includes(id)) continue;
    if (["T1","T3","T7"].includes(id) && x>52 && x<197) continue;
    if (night && x>68 && x<185) continue;
    plate(x,55,14,2,white);
  }
  if(id!=="T4") { arrow(13,29,1); arrow(247,83,-1); }
  g+="</g>";
  if (id==="T1") {
    gatewayFootways();
    checker(94,1); checker(166,-1);
    // Circular profile, with the triangular faces confined to their respective approaches.
    const ridge=(x,y)=>[x,y,Math.sqrt(60*60-(x-130)**2)-Math.sqrt(60*60-24**2)];
    for(let x=106;x<154;x+=2){
      face([ridge(x,5),ridge(x,107),ridge(x+2,107),ridge(x+2,5)],x<128?"#28394a":"#1b2938");
      face([ridge(x,107),ridge(x+2,107),[x+2,107],[x,107]],ink);
      for(const y of [17,40,72,95]){
        const width=j=>Math.max(0,6*(y<56?130-j:j-130)/24);
        if (width(x)+width(x+2)) face([ridge(x,y-width(x)),ridge(x,y+width(x)),ridge(x+2,y+width(x+2)),ridge(x+2,y-width(x+2))],white);
      }
    }
  } else if(id==="T2") {
    // IRC:99 Fig. 3.8, two flank islands and a protected central deflection.
    line([[0,5],[24,5],[65,25],[93,25],[132,5],[260,5]],white,2);
    line([[0,107],[128,107],[167,87],[195,87],[236,107],[260,107]],white,2);
    for(let i=1;i<=5;i++){
      line([[26+i*6,5],[26+i*6+6,6+i*3]],white,1.5);
      line([[234-i*6,107],[228-i*6,106-i*3]],white,1.5);
    }
    line([[0,56],[43,56],[87,64],[152,41],[172,36],[219,56],[260,56]],white,1.8);
    line([[43,56],[87,76],[108,71],[173,48],[219,56]],white,1.8);
    for(let i=1;i<5;i++){
      line([[49+7*i,57+1.25*i],[55+7*i,60+3*i]],white,1.4);
      line([[211-7*i,55-1.25*i],[205-7*i,52-3*i]],white,1.4);
    }
    island([[54,0],[114,0],[94,18],[85,21],[68,21],[61,16]]);
    island([[88,68],[151,46],[168,41],[172,45],[109,67],[92,72]]);
    island([[146,112],[166,94],[175,91],[192,91],[199,96],[206,112]]);
    hazard(65,13,true);
    keepLeft(163,45,true);
    keepLeft(96,68);
    hazard(166,99,false);
  } else if (id==="T3") {
    gatewayFootways();
    face([[87,5],[87,107],[108,107,6],[108,5,6]],"#744b44");
    face([[152,5,6],[152,107,6],[173,107],[173,5]],"#89554a");
    face([[87,107],[108,107,6],[152,107,6],[173,107]],"#663e36");
    plate(108,5,44,102,"#b95c42",6);
    crossing(114,6);
    for(const y of [15,37]){
      face([[87,y],[87,y+11],[107,y+5.5,6]],white);
      face([[173,112-y],[173,101-y],[153,106.5-y,6]],white);
    }
    plate(77,6,4,49,white); plate(179,57,4,49,white);
  } else if(id==="T4") {
    // Two schematic sets, each with six bars and uniform clear spacing.
    plate(0,55,260,2,white);
    for(const start of [52,157]) for(let i=0;i<6;i++) plate(start+i*9,5,3,102,"#ffdc40");
    arrow(10,29,1); arrow(250,83,-1);
  } else if (id==="T5") {
    // A pedestrian crossing warning assembly, without an invented speed limit.
    upright(135,-9,60);
    const [x,y]=iso(135,-9,50);
    g+=`<g transform="matrix(.91 .26 0 1 ${x} ${y})" stroke-linejoin="round">
      <path d="M-23 14 0-26 23 14Z" fill="#fff" stroke="#cf2925" stroke-width="4"/>
      <circle cx="-1" cy="-9" r="2.6" fill="#111c29"/>
      <path d="M0-5 -2 1 -7 8M-2 1 4 3 6 8M-7 0 -3-4 1-5 5-1 6 2" fill="none" stroke="#111c29" stroke-width="2.8" stroke-linecap="round"/>
      <path d="M-14 10h5m2 0h5m2 0h5m2 0h6" stroke="#111c29" stroke-width="1.8"/>
      <rect x="-21" y="20" width="42" height="16" rx="1" fill="#fff" stroke="#182b40" stroke-width="1.4"/>
      <text x="0" y="31.5" font-size="9.5" font-weight="760" text-anchor="middle" fill="#142633">AHEAD</text>
      </g>`;
    upright(135,120,60);
    const rear=iso(135,120,50);
    g+=`<g transform="matrix(.91 .26 0 1 ${rear[0]} ${rear[1]})" fill="#9aabb4" stroke="#657885">
      <path d="M-23 14 0-26 23 14Z"/><rect x="-21" y="20" width="42" height="16"/><path d="M0-18V46M-14 6H14M-8-5H8M-18 26H18" stroke-width="2.5"/></g>`;
  } else if (id==="T6") {
    for(const y of [6,56,104]) for(let x=16;x<250;x+=32) {
      block(x,y,5,3.5,1.4,"#cdd7d9","#515c64");
      line([[x,y,1],[x,y+3.5,1]],y===6?"#ff593d":white,2);
    }
    upright(113,-8,58);
    plateSign(113,-17,19,19,34,ink);
    for(const z of [27,43]) oval(113,-8,z,5.5,6.4,"#ffb700");
    plate(101,-18,27,20,ink,58);
    plate(101,-18,27,20,"#335782",60);
    for(let i=0;i<=4;i++) line([[101+i*6.7,-18,61],[101+i*6.7,2,61]],"#daeafa",.75);
  } else if (id==="T7") {
    for(let i=0;i<6;i++) {
      const x=88+i*16;
      block(x,-5,4.4,122,2.2,"#d9dbce","#243341");
      plate(x,-5,1.3,122,white,2.3);
    }
  } else if (id==="T8") {
    for(const y of [10,20,30,72,82,92]) plate(113,y,34,6,white);
    for(const x of [0,196]) plate(x,55,64,2,white);
    line([[36,56],[79,41],[181,41],[224,56],[181,71],[79,71],[36,56]],white,1.7);
    for(let i=1;i<=4;i++){
      line([[40+i*7,56-i*2],[46+i*7,56+i*2.7]],white,1.6);
      line([[220-i*7,56+i*2],[214-i*7,56-i*2.7]],white,1.6);
    }
    island([[74,56],[82,45],[110,45],[110,67],[82,67]]);
    island([[150,45],[178,45],[186,56],[178,67],[150,67]]);
    plate(110,45,40,22,"#c7c5b4");
    for (const y of [45,63]) block(110,y,40,4,.7,"#f0bb43");
    for(const y of [41,71]) plate(110,y-1.3,40,2.6,"#506274");
    keepLeft(174,56,true);
    keepLeft(85,56);
    plate(64,7,3.4,34,white); plate(193,71,3.4,34,white);
  } else if (id==="T9") {
    // Keep the edge line open across the joining road.
    plate(93,-60,74,62,"#344356");
    plate(97,-60,66,68,"#22384f");
    for(const x of [99,159]) plate(x,-60,2,64,white);
    plate(129,-60,2,18,white);
    plate(129,-34,2,17,white);
    plate(101,-11,28,3,white);
    plate(0,4,99,2.5,white); plate(161,4,99,2.5,white);
    plate(0,105,260,2.5,white);
    for(const x of [56,194]) {
      upright(x,-9,66);
      line([[x,-9,65],[x,0,70],[x,30,70]],"#a0b7ce",3);
      line([[x,22,70],[x,39,70]],"#fff3bc",5);
      face([[x,22,70],[x,39,70],[x+32,83],[x-34,16]],"#fff8be24");
      oval(x,48,0,62,32,`url(#light${id})`);
      oval(x,30,70,20,10,`url(#light${id})`);
    }
  }
  return g + "</svg>";
}
