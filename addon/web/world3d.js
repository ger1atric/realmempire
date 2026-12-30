/* Realm Empires -- turns the game's own map state into the tilted map: land, water,
   rivers, borders, roads, and the models from models3d.js.
   The map is cut into blocks of 4x4 tiles. Each block remembers what it was built from
   and is rebuilt only when that changes, a few milliseconds at a time (work()).
   There are two builds of a block: the full one, and a plainer one for the zoomed-out map
   (level()). Each is made when first needed; until then the other stands in.
   The building is done beside the page, in a worker running these same files (M3.serve), so
   the map keeps moving meanwhile. Without one, the page builds them itself in small pieces.
   Unexplored land is a bank of cloud: nothing about it reaches the picture.
   On a looping map (0.69+) the tiles by the join are kept twice: a hidden copy stands past each
   end, so everything built there finds its neighbours where they'd be. Only the real ones are
   drawn, wherever the camera is nearest them (map3d's shift). */
(function(){
var M3=window.M3;if(!M3||!M3.u)return;
var shade=M3.shade,lerp=M3.u.lerp,mixc=M3.u.mixc,rng=M3.u.rng,hex=M3.u.hex,Q3=Math.sqrt(3),B4=4;
function ss(a,b,x){x=Math.max(0,Math.min(1,(x-a)/(b-a)));return x*x*(3-2*x)}
function hh(x,y){var s=Math.sin(x*127.1+y*311.7)*43758.5453;return s-Math.floor(s)}
function vn(x,y){var i=Math.floor(x),j=Math.floor(y),f=x-i,g=y-j;f=f*f*(3-2*f);g=g*g*(3-2*g);return lerp(lerp(hh(i,j),hh(i+1,j),f),lerp(hh(i,j+1),hh(i+1,j+1),f),g)}
M3.u.ss=ss;M3.u.hh=hh;M3.u.vn=vn;
/* terrain: height, colour, bumpiness */
var TER={ocean:[-.62,"#3a5f6b",0],coast:[-.27,"#c9b98a",0],grassland:[.06,"#648f3a",.035],plains:[.06,"#9c9a49",.035],desert:[.07,"#cfae6c",.07],tundra:[.09,"#8c9670",.05],savanna:[.06,"#a89244",.035],
 badlands:[.12,"#c07a4c",.16],marsh:[.01,"#5b8046",.035],forest:[.08,"#4a7030",.035],hills:[.15,"#76993f",.12],highland:[.2,"#978a58",.1],mountain:[.34,"#827d74",.2]};
for(var k in TER)TER[k][1]=hex(TER[k][1]);
var WOODS={jungle:[.08,hex("#2f6a30"),.035],birch:[.08,hex("#6c8c3c"),.035],autumn:[.08,hex("#85803a"),.035],snow:[.08,hex("#7d9274"),.035]};
var FOG=[0,[206,216,228],0],STONE=[168,152,128],SNOW=[240,244,250],ROCK=[128,124,120],ROCKD=[96,92,92],DIRT=[158,128,88],FAR=32,SIDE=[[1,2],[0,1],[5,0],[4,5],[3,4],[2,3]];/* side E NE NW W SW SE -> its corners */
function corner(t,i){var a=(i*60-90)*Math.PI/180;return[t.x+Math.cos(a),t.z+Math.sin(a)]}

M3.World=function(R){
 var GH=6,g0=0,lap=0;/* hidden columns past each end, and how far round; both 0 on a map with edges */
 var recs=[],by={},grid=[],gw=0,gh=0,blocks=[],queue=[],st=null,W={tiles:by,built:0},far=0;
 var G=new M3.Mesh(),ter=new M3.Mesh(),clo=new M3.Mesh(),wat=new M3.Mesh(),bor=new M3.Mesh(),sma=new M3.Mesh(),glo=new M3.Mesh();
 function at(c,r){return c<-g0||r<0||c>=gw+g0||r>=gh?undefined:grid[r*(gw+2*g0)+c+g0]}

 /* a new map: one record per tile */
 W.setMap=function(map){R.clear();if(R.lands)R.lands(map);W.edge=null;R.level={};recs=[];by=W.tiles={};gw=map.width;gh=map.height;g0=0;for(var k in map.tiles){if(map.tiles[k].q>=500)g0=GH;break}lap=R.wide=g0?Q3*gw:0;grid=new Array((gw+2*g0)*gh);blocks=[];queue=[];job=null;st=null;turn++;fly=[];got=[];
  function rec(k,t,c){var o={k:k,t:t,x:Q3*(c+.5*(t.row&1)),z:1.5*t.row,sh:null,pv:0,col:t.col,row:t.row,at:c,gh:c!==t.col,r:[],p:[],ko:0,v:1,u:0,s:FOG};recs.push(o);return grid[t.row*(gw+2*g0)+c+g0]=o}
  for(k in map.tiles){var t=map.tiles[k];by[k]=rec(k,t,t.col)}
  if(g0)for(k in map.tiles){t=map.tiles[k];if(t.col<g0){by[k].hi=rec(k,t,t.col+gw);by[k].hi.lo=by[k]}if(t.col>=gw-g0){by[k].lo=rec(k,t,t.col-gw);by[k].lo.hi=by[k]}}
  recs.forEach(function(o){var d=o.row&1,c=o.at,r=o.row;o.n=[at(c+1,r),at(c+d,r-1),at(c+d-1,r-1),at(c-1,r),at(c+d-1,r+1),at(c+d,r+1)];o.L=[o].concat(o.n.filter(Boolean))});
  var bw=Math.ceil(gw/B4),bh=Math.ceil(gh/B4);for(var i=0;i<bw*bh;i++)blocks.push({id:i,t:[],sig:[null,null],cs:null,bs:null,ball:[0,0,0,0]});
  recs.forEach(function(o){if(!o.gh)blocks[(o.row/B4|0)*bw+(o.col/B4|0)].t.push(o)});blocks=blocks.filter(function(b){return b.t.length});
  blocks.forEach(function(b){var x0=1e9,x1=-1e9,z0=1e9,z1=-1e9;b.t.forEach(function(o){x0=Math.min(x0,o.x);x1=Math.max(x1,o.x);z0=Math.min(z0,o.z);z1=Math.max(z1,o.z)});b.ball=[(x0+x1)/2,.5,(z0+z1)/2,Math.hypot((x1-x0)/2+1.1,(z1-z0)/2+1.2,2.2)]});
  crew={};W.w=lap||Q3*(gw+.5);W.d=1.5*gh;scenery();if(lap)ice();if(ask)ask({turn:turn,map:map})};
 /* ---------- looks that follow from the map alone: which kind of forest grows where, where the
    beaches are, and the few odd things to come across. None of it means anything to the rules. */
 function scenery(){var LOW={grassland:1,plains:1,savanna:1,desert:1},DRY={desert:1,savanna:1,badlands:1},pick={};
  recs.forEach(function(o){if(o.gh)return;var y=o.t.terrain,lat=Math.abs(2*o.row/Math.max(1,gh-1)-1)+(vn(o.x*.16+5,o.z*.16)-.5)*.3,wet=0,dry=0,ice=0,shore=0;o.lat=lat;o.sea=y==="ocean"||y==="coast";
   o.n.forEach(function(n){[n].concat(n?n.n:[]).forEach(function(m){if(!m)return;var e=m.t.terrain;if(DRY[e])dry++;else if(e==="tundra")ice++;else if(e==="coast"||e==="marsh"||e==="forest"||m.t.river)wet++});if(n&&(n.t.terrain==="coast"||n.t.terrain==="ocean"))shore++});
   /* one kind to a wood, near enough: neighbours mostly agree */
   var w=vn(o.x*.22+30,o.z*.22+9);o.wood=lat>.84||ice>1?"snow":lat>.62?(w<.5?"pine":"birch"):lat>.46?(w<.42?"autumn":w<.72?"mixed":"birch"):lat<.4&&wet>=dry*2+5&&w>.3?"jungle":"mixed";
   o.warm=lat<.55;o.cold=lat>.86;o.be=LOW[y]&&shore&&!o.t.floodplain&&vn(o.x*.33+70,o.z*.33)>.4?1:0;o.shore=shore;
   o.sb=null;o.rf=0;if(y==="coast"&&!o.t.resource&&!o.t.natural_wonder&&!o.cold){var c1=hh(o.col*5.3+2,o.row*3.9+gw),r1=rng("sb"+o.k),a1=r1()*3.14,X1=o.x+(r1()-.5)*.3,Z1=o.z+(r1()-.5)*.3;/* a reef here and there, more often bare sand: from a small spit to a long bank, now and then with a smaller one beside it */
    var shoal=o.warm&&vn(o.x*.3+17,o.z*.3+3)>.66,z1=.3+.62*Math.pow(r1(),1.4),l1=1.5+r1()*1.7;if(shoal&&c1<.17){o.rf=1;o.sb=[[X1,Z1,.38+r1()*.36,-.1,Math.cos(a1),Math.sin(a1),2.1]]}
    else if(shoal?c1<.38:c1>.95&&shore<5){o.sb=[[X1,Z1,z1,.004+z1*.016,Math.cos(a1),Math.sin(a1),l1]];if(r1()<.4){var a2=a1+1.2+r1();o.sb.push([X1+Math.cos(a2)*(.3+z1*.35),Z1+Math.sin(a2)*(.3+z1*.35),.2+r1()*.16,.006,Math.cos(a1+.4),Math.sin(a1+.4),1.7])}}}
   if(o.t.resource||o.t.river||o.t.volcano||o.t.natural_wonder||o.t.near_wonder||o.t.volcanic_soil||o.t.ash_ring)return;
   var kind=y==="desert"||y==="badlands"?"arch":y==="grassland"&&!shore?"tree":y==="highland"&&!shore?"stones":y==="coast"&&shore<6&&o.n.some(function(n){return n&&LOW[n.t.terrain]&&!n.t.river})&&!o.cold?"wreck":null,v=hh(o.col*3.1+gw,o.row*7.7+gh);
   o.lm=null;if(kind&&(!pick[kind]||v>pick[kind][0]))pick[kind]=[v,o]});for(var k in pick)pick[k][1].lm=k;
  recs.forEach(function(o){if(!o.gh)return;var q=by[o.k];['lat','wood','warm','cold','be','shore','rf','sea','lm'].forEach(function(n){o[n]=q[n]});o.sb=q.sb&&q.sb.map(function(b){b=b.slice();b[0]+=o.x-q.x;return b})})}

 /* the state now: works out what each tile shows and queues the blocks that differ.
    s: {land(uid) -> its country,known,live,city,bld,won,damaged,roads,villages,forts,owner(k)->{c,kind}|null,color(uid),river,
        naturals,scorched,pillaged,fertile,ashfall,ashSoil,volcanoes,outposts} */
 W.update=function(s){st=s;var i,o;
  recs.forEach(function(o){var t=o.t,k=o.k;o.ko=s.known[k]?1:0;o.v=o.ko?(s.live[k]?1:0):1;o.dq=undefined;o.c=s.city[k]||null;o.b=o.c?null:s.bld[k]||null;o.w=o.c||o.b?null:s.won[k]||null;
   /* top: built on a mountain. The mountain stays, with a small level summit to build on */o.top=o.ko&&t.terrain==="mountain"&&!t.volcano&&!t.natural_wonder&&(o.b||o.w&&!D.OPEN[o.w.id])?1:0;o.u=o.ko&&!o.top&&(o.c||o.b||o.w)?1:0;o.op=o.u&&o.w&&D.OPEN[o.w.id]||null;o.pv=o.u&&!o.op?1:0;o.vol=o.ko&&t.volcano?1:0;o.nat=o.ko&&t.natural_wonder||null;o.sea=o.ko&&(t.terrain==="ocean"||t.terrain==="coast");o.s=o.ko?t.terrain==="forest"&&WOODS[o.wood]||TER[t.terrain]||TER.plains:FOG;o.cf=o.ko&&!o.u&&!o.nat&&!o.vol&&(t.terrain==="hills"||t.terrain==="highland")&&(!s.cliffs||s.cliffs[k])&&o.n.some(function(n){return n&&s.known[n.k]&&(n.t.terrain==="coast"||n.t.terrain==="ocean")})?1:0;
   o.g=null;if(o.ko){if(t.volcanic_soil&&s.scorched[k])o.g=[[62,52,50],.86];else if(t.ash_ring&&s.ashfall[k])o.g=[[136,134,134],.72];else if(t.volcanic_soil)o.g=[[92,70,52],s.fertile[k]?.5:.34];else if(t.ash_ring&&s.ashSoil[k])o.g=[[108,92,74],.34];else if(!o.sea&&s.flooded&&s.flooded[k])o.g=[[112,104,76],.55];else if(t.near_wonder&&!o.sea)o.g=[[96,214,190],.13];else if(!o.sea&&s.silt&&s.silt[k])o.g=[[58,108,40],t.terrain==="desert"?.8:.62];else if(t.floodplain)o.g=[[74,128,46],t.terrain==="desert"?.72:.5];/* floodplain: green, low ground by a river */if(o.op)o.g=o.op.g}
   o.col3=o.g?mixc(o.s[1],o.g[0],o.g[1]):o.s[1];o.r=[];o.p=[];
   /* hills are round grassy mounds; highland (o.hl) is a moor on higher ground with rocks along its rim */
   o.kn=null;o.hl=o.ko&&!o.u&&!o.nat&&!o.vol&&t.terrain==="highland"?1:0;if(o.ko&&!o.u&&!o.nat&&!o.vol&&t.terrain==="hills"){var kr=rng("kn"+k),ka=kr()*6.28,kh=o.v&&t.improvement||s.busy[k]?.5:1;o.kn=[0,1,2].map(function(j){var a=ka+j*2.09+(kr()-.5)*.5,d=.42+kr()*.12;return[o.x+Math.cos(a)*d,o.z+Math.sin(a)*d,.5+kr()*.14,(j?.2:.3)*(.85+kr()*.3)*kh]})}
   /* dunes, pools and snow, on land nothing has been built on */
   var wild=o.ko&&!o.u&&!o.nat&&!(o.v&&t.improvement)&&!s.busy[k];o.du=wild&&t.terrain==="desert"&&!t.resource?1:0;o.po=wild&&t.terrain==="marsh"&&!t.resource&&!s.roads[k]?1:0;o.fl=o.ko&&s.flooded&&s.flooded[k]&&!o.u&&!o.sea&&!o.nat&&!o.vol?1:0;if(o.fl)o.po=1;o.sn=o.ko&&t.terrain==="tundra"&&!o.u?1:0;o.oz=o.ko&&t.resource==="oasis"&&!o.u&&!o.nat&&!(o.v&&t.improvement)?1:0});
  rivers(s.river);shapes(s.naturals);peaks();R.vol=[];recs.forEach(function(o){if(o.vol&&!o.gh&&R.vol.length<24){var e=s.volcanoes[o.k];R.vol.push(o.x,o.z,e&&e.last?1:0)}});
  recs.forEach(function(o){o.core=o.ko?[o.t.terrain,o.v,o.u+o.top*2,o.pv,o.nat&&o.sh?o.sh.key:"",o.vol,o.nat?1:0,o.g?o.g[0][0]+":"+o.g[1]:"",o.rk,o.pk,o.du,o.po,o.fl,o.oz,o.cf,o.hl,s.roads[k]&&(o.hl||o.n.some(function(n){return n&&n.hl}))?1:0,o.kn?o.kn[0][3]:0,o.sea&&o.t.terrain==="ocean"?deep(o):0].join():""});
  recs.forEach(function(o){var a=o.ko?o.core:"";for(var i=0;i<6;i++){var n=o.n[i];a+="|"+(n&&n.ko?n.core:"")}
   if(o.ko){var t=o.t,k=o.k,f=o.v;a+="/"+(o.c?"c"+o.c.uid+o.c.pop+o.c.land+o.c.cap:o.b?"b"+o.b.id+o.b.done+(o.b.step||0)+o.b.uid+s.land(o.b.uid)+(o.b.wings?"W":""):o.w?"w"+o.w.id+o.w.done+(o.w.step||0)+o.w.uid+s.land(o.w.uid):"")+[t.resource,f&&t.improvement,f&&t.upgraded,f&&t.chopped,f&&s.villages[k]?1:0,f&&s.scorched[k]?1:0,f&&s.pillaged[k]?1:0,s.damaged[k]?1:0,s.fertile[k]?1:0,s.ashfall[k]?1:0,s.flooded&&s.flooded[k]?1:0,s.forts[k]||"",s.busy[k]?1:0,s.outposts[k]||"",s.stations&&s.stations[k]?1:0].join();
    if(o.vol){var vi=s.volcanoes[k];a+="v"+(vi&&vi.last?1:0)}if(s.wall&&s.wall[k])a+="W"+o.n.map(function(n){return wl(n)}).join("");if(s.roads[k])a+=(s.rails?"R":"r")+o.n.map(function(n){return n&&n.ko&&s.roads[n.k]?n.c||n.b||n.w?2:1:0}).join("")}
   o.sig=s.lamps&&o.ko?a+"L":s.inked&&o.ko&&s.roads[o.k]?a+"I":a});
  recs.forEach(function(o){o.nw=o.rm=o.rw=null});s.naturals.forEach(function(w){known(w).forEach(function(L){var g=L[0].sh;L[0].nw={g:g,v:L.some(function(q){return q.v})?1:0};L[0].sig+="n"+g.key+L[0].nw.v})});
  recs.forEach(function(o){if(o.gh)o.own=o.ko?s.owner(o.k):null});
  blocks.forEach(function(b){var g="",e="";b.t.forEach(function(o){g+=o.sig+";";o.own=o.ko?s.owner(o.k):null});b.want=g});
  blocks.forEach(function(b){var e="";b.t.forEach(function(o){if(!o.ko)return;var w=o.own;e+=(w?w.c+w.kind:"")+(o.nat?"n":"")+","+o.n.map(function(n){return n&&n.own?n.own.c:n&&n.nat&&o.nat?"n":""}).join()+";"});b.wantB=e+(b.want===b.cs?"":"*")});
  tell(s);var ek=recs.map(function(o){return o.ko&&(!lap&&(o.col<1||o.col>gw-2)||o.row<1||o.row>gh-2)?1:0}).join("");if(ek!==W.edge){W.edge=ek;beyond()}
  line()};
 function line(){queue=blocks.filter(function(b){return b.want!==b.sig[far]||b.wantB!==b.bs});show()}
 function show(){blocks.forEach(function(b){R.level[b.id]=b.sig[far]===null?b.sig[1-far]===null?far:1-far:far})}
 /* close up or far away: a little slack, so a zoom resting on the line doesn't flip back and forth */
 W.level=function(dist){var n=dist>(far?FAR-3:FAR)?1:0;if(n===far)return;far=n;if(st)line()};

 /* builds queued blocks, nearest to x,z first, until ms have passed. True when some are left.
    seen: only the blocks on screen, for while the map moves. */
 W.work=function(ms,x,z,seen){if(ask&&ms<100)return haul(ms,x,z);if(!queue.length)return false;var t0=performance.now(),b;function go(){do{b=queue[queue.length-1];if(seen&&!R.sees(b.ball))return;if(step(b))queue.pop()}while(queue.length&&performance.now()-t0<ms)}
  function away(b){return Math.hypot(b.ball[0]+R.lap(b.ball[0])-x,b.ball[2]-z+2)+(R.sees(b.ball)?0:1e3)}var d=new Map();queue.forEach(function(q){d.set(q,job&&job.b===q&&job.far===far&&(!seen||R.sees(q.ball))?-1:away(q))});queue.sort(function(a,b){return d.get(b)-d.get(a)});
  go();return queue.length>0};
 W.left=function(){return queue.length};

 /* ---------- the worker's side of it ----------
    The page asks for a block by number; the finished meshes come back ready for the graphics card. */
 var ask=null,said=0,turn=0,fly=[],got=[];/* turn: which map; fly: blocks asked for; got: come back, not yet on the card */
 W.help=function(post,map){ask=post;said=0;fly=[];got=[];job=null;G.n=0;recs.forEach(function(o){o.told=null});if(ask&&map&&st){ask({turn:turn,map:map});tell(st)}};
 /* the state, as plain tables. A tile goes along again only when it looks different */
 function tell(s){if(!ask)return;var p={},k,own={},T={},land={},cols={},city={};for(k in s)if(typeof s[k]!=="function"&&k!=="city")p[k]=s[k];
  for(k in s.city){var c=s.city[k];city[k]={uid:c.uid,pop:c.pop,land:c.land,cap:c.cap}}[city,s.bld,s.won].forEach(function(m){for(var i in m){land[m[i].uid]=s.land(m[i].uid);cols[m[i].uid]=s.color(m[i].uid)}});
  recs.forEach(function(o){if(o.own)own[o.k]=o.own;if(o.told!==o.sig){o.told=o.sig;T[o.k]=o.t}});p.city=city;said++;blocks.forEach(function(b){b.own=0});ask({turn:turn,tiles:T,st:p,own:own,land:land,cols:cols})}
 function flat(e){return e.replace("*","")}
 function want(L,f){for(var i=0;i<L.length&&fly.length<3;i++){var b=L[i];if(fly.some(function(q){return q.id===b.id&&q.f===f}))continue;fly.push({id:b.id,f:f});ask({turn:turn,id:b.id,f:f,land:b.want!==b.sig[f],clo:b.want!==b.cs,bor:b.wantB!==b.bs})}}
 function haul(ms,x,z){var t0=performance.now();fit(ms);if(queue.length&&fly.length<3){var d=new Map();queue.forEach(function(b){d.set(b,Math.hypot(b.ball[0]+R.lap(b.ball[0])-x,b.ball[2]-z+2)+(R.sees(b.ball)?0:1e3))});want(queue.filter(function(b){return!b.own}).sort(function(a,b){return d.get(a)-d.get(b)}),far);
   /* one the worker sees differently is built here (it shouldn't happen) */if(!fly.length&&queue[queue.length-1].own){do if(step(queue[queue.length-1]))queue.pop();while(queue.length&&performance.now()-t0<ms);return queue.length>0}}return got.length>0}
 /* a finished block arrives. True when it's one for the view on screen */
 W.take=function(m){if(m.turn!==turn)return false;fly=fly.filter(function(q){return q.id!==m.id||q.f!==m.f});got.push(m);return m.f===far};
 function fit(ms){var t0=performance.now(),n=0;while(got.length&&(!n++||performance.now()-t0<ms)){var m=got.shift(),b=blocks.filter(function(q){return q.id===m.id})[0],F=m.f?"F":"",O=m.f?"":"F";if(!b)continue;
   if(m.want!==b.want){if(m.n===said)b.own=1;continue}/* the state has moved on since: it's asked for again */
   m.sets.forEach(function(q){R.set(q.l,b.id,q.m,b.ball)});
   if(m.land){b.sig[m.f]=b.want;if(b.sig[1-m.f]!==null&&b.sig[1-m.f]!==b.want){["land","water","things","small","glow"].forEach(function(n){R.set(n+O,b.id,null)});b.sig[1-m.f]=null}}
   if(m.clo){b.t.forEach(function(t){t.rg=null});b.cs=b.want}if(m.bor&&m.wantB===flat(b.wantB))b.bs=b.wantB=m.wantB;else if(m.bor&&m.n===said)b.own=1}
  if(n){queue=queue.filter(function(b){return b.want!==b.sig[far]||b.wantB!==b.bs});show()}}
 /* in the worker: builds one block, whatever it built before */
 W.one=function(m){var b=blocks.filter(function(q){return q.id===m.id})[0];far=m.f;b.sig=[null,null];if(!m.land)b.sig[far]=b.want;b.cs=m.clo?null:b.want;if(m.bor)b.bs=null;else b.bs=b.wantB;build(b);return{want:b.want,wantB:flat(b.wantB)}};
 /* while nothing else is going on: the blocks of the other view, so zooming finds them ready. True when some are left */
 W.ahead=function(ms){if(!st||queue.length)return false;if(ask){fit(ms);var N=blocks.filter(function(b){return b.want!==b.sig[1-far]&&!b.own});want(N,1-far);return N.length>0}var t0=performance.now(),L=blocks.filter(function(b){return b.want!==b.sig[1-far]});
  far=1-far;try{if(job&&job.far===far&&L.indexOf(job.b)>=0){L.splice(L.indexOf(job.b),1);L.push(job.b)}while(L.length&&performance.now()-t0<ms)if(step(L[L.length-1]))L.pop()}finally{far=1-far;show()}return L.length>0};

 /* ---------- rivers: strips of water cut into the land, through known tiles only ----------
    A river starts as a brook and widens with every tile of water that joins it. It winds
    across open tiles, but goes round a city, building or wonder along the tile's border.
    Each piece is [from, to, half its width at from, half at to]. */
 function rivers(rl){if(rl.sides)return along(rl.sides);var sum={};
  function flow(k,deep){if(sum[k]!==undefined)return sum[k];sum[k]=1;var n=1;if(deep<60)(rl.inflow[k]||[]).forEach(function(q){n+=flow(q,deep+1)});return sum[k]=n}
  function wide(k){return .036+.078*Math.min(1,Math.sqrt((flow(k,0)-1)/11))}
  function seg(t,a,b,w0,w1){var s=[a,b,w0,w1];t.r.push(s);t.n.forEach(function(n){if(n&&n.ko)n.r.push(s)})}
  function bend(t,a,m,b,w0,w1){var p=a,v=w0;for(var i=1;i<=6;i++){var u=i/6,q=[(1-u)*(1-u)*a[0]+2*u*(1-u)*m[0]+u*u*b[0],(1-u)*(1-u)*a[1]+2*u*(1-u)*m[1]+u*u*b[1]],w=lerp(w0,w1,u);seg(t,p,q,v,w);p=q;v=w}}
  function round(t,i,j,w0,w1){/* from the middle of side i to the middle of side j, the short way round, corners softened */
   var d=(j-i+6)%6,s=d<=3?1:-1,n=d<=3?d:6-d,P=[mid(t,i)];if(d===3&&t.n[(i+1)%6]&&!t.n[(i+1)%6].ko)s=-1;
   for(var a=0;a<n;a++){var x=(i+s*a+6)%6,y=(x+s+6)%6,m=mid(t,x),e=mid(t,y),c=shared(t,x,y);[.3,.7].forEach(function(u){P.push([(1-u)*(1-u)*m[0]+2*u*(1-u)*c[0]+u*u*e[0],(1-u)*(1-u)*m[1]+2*u*(1-u)*c[1]+u*u*e[1]])});P.push(e)}
   for(a=0;a<P.length-1;a++)seg(t,P[a],P[a+1],lerp(w0,w1,a/(P.length-1)),lerp(w0,w1,(a+1)/(P.length-1)))}
  function mid(t,i){var a=corner(t,SIDE[i][0]),b=corner(t,SIDE[i][1]);return[(a[0]+b[0])/2,(a[1]+b[1])/2]}
  function shared(t,i,j){var c=SIDE[i].filter(function(k){return SIDE[j].indexOf(k)>=0})[0];return corner(t,c)}
  function side(t,k){return t.n.indexOf(by[k])}
  recs.forEach(function(o){o.rk="";if(!o.ko||!o.t.river||o.sea)return;var k=o.k,r=rng("rv"+k),c=o.nat?[o.x-.05,o.z+.62]:[o.x+(r()-.5)*.5,o.z+(r()-.5)*.5],I=rl.inflow[k]||[],O=rl.outflow[k]||[],w1=wide(k);
   o.rk="r"+I.join("+")+">"+O.join("+")+":"+flow(k,0);
   if(o.u&&!o.nat){if(O.length)O.forEach(function(q){var j=side(o,q);if(j<0)return;if(I.length)I.forEach(function(p){var i=side(o,p);if(i>=0)round(o,i,j,wide(p),w1)});else round(o,(j+1)%6,j,.03,w1)});else I.forEach(function(p){var i=side(o,p);if(i>=0)round(o,i,(i+1)%6,wide(p),w1*.6)});return}
   function edge(q){return[(o.x+by[q].x)/2,(o.z+by[q].z)/2]}
   if(!O.length&&I.length)I.forEach(function(q){var e=edge(q);bend(o,e,[(e[0]+c[0])/2,(e[1]+c[1])/2],c,wide(q),w1*.5)});
   else O.forEach(function(q){var e=edge(q),mo=by[q].sea?w1*1.35:w1;if(I.length)I.forEach(function(p){bend(o,edge(p),c,e,wide(p),mo)});else bend(o,c,[(e[0]+c[0])/2,(e[1]+c[1])/2],e,.03,mo)})});
  recs.forEach(function(o){o.fine=o.ko&&o.r.some(function(s){return Math.hypot((s[0][0]+s[1][0])/2-o.x,(s[0][1]+s[1][1])/2-o.z)<1.12})})}
 /* 0.57+ maps: rivers between tiles. L is [tile, tile, water] for each side with one; the
    stretch at a corner with the most water carries the others on, so it needs no direction. */
 function along(L){var at={};recs.forEach(function(o){o.rk="";o.fa=null;o.mo=null;o.mb=null});
  function wide(f){return .03+.058*Math.min(1,Math.sqrt((f-1)/22))}
  function spot(p){var q=[Math.round(p[0]*50),Math.round(p[1]*50)].join(),id=lap?(Math.round(p[0]/Q3*2)%(2*gw)+2*gw)%(2*gw)+"_"+Math.round(p[1]*2):q,r=rng("rc"+id);return at[q]||(at[q]={id:id,p:[p[0]+(r()-.5)*.13,p[1]+(r()-.5)*.13],e:[]})}
  var pairs=[];L.forEach(function(s){var a=by[s[0]],b=by[s[1]];if(!lap)return pairs.push([a,b,s]);[a,a&&a.lo,a&&a.hi].forEach(function(o){if(o)pairs.push([o,o.n.filter(function(n){return n&&n.k===s[1]})[0],s])})});
  pairs.forEach(function(e){var a=e[0],b=e[1],s=e[2];if(!a||!b||!a.ko&&!b.ko)return;var j=a.n.indexOf(b);if(j<0)return;var u=spot(corner(a,SIDE[j][0])),v=spot(corner(a,SIDE[j][1])),r=rng("rs"+s[0]+s[1]),
    e={a:a,b:b,f:s[2],w:wide(s[2]),m:[(u.p[0]+v.p[0])/2+(r()-.5)*.1,(u.p[1]+v.p[1])/2+(r()-.5)*.1]};u.e.push(e);v.e.push(e);a.rk+="s"+j+":"+s[2];b.rk+="s"+b.n.indexOf(a)+":"+s[2]});
  function put(T,a,b,w0,w1){var s=[a,b,w0,w1];T.forEach(function(t){t.r.push(s)})}
  function bend(e,g,a,m,b,w0,w1){var T=[];[e.a,e.b,g.a,g.b].forEach(function(t){[t].concat(t.n).forEach(function(n){if(n&&n.ko&&T.indexOf(n)<0)T.push(n)})});
   var p=a,v=w0;for(var i=1;i<=5;i++){var u=i/5,q=[(1-u)*(1-u)*a[0]+2*u*(1-u)*m[0]+u*u*b[0],(1-u)*(1-u)*a[1]+2*u*(1-u)*m[1]+u*u*b[1]],w=lerp(w0,w1,u);put(T,p,q,v,w);p=q;v=w}}
  for(var q in at){var c=at[q],E=c.e.sort(function(x,y){return y.f-x.f}),o=E[0];if(!o)continue;
   if(E.length>1)for(var i=1;i<E.length;i++)bend(E[i],o,E[i].m,c.p,o.m,E[i].w,o.w);
   else{var sea=[o.a,o.b].concat(o.a.n).some(function(t){return t&&t.sea&&Math.hypot(t.x-c.p[0],t.z-c.p[1])<1.2});bend(o,o,o.m,[(o.m[0]+c.p[0])/2,(o.m[1]+c.p[1])/2],c.p,o.w,sea?o.w*1.5:.02);
    var by3=[];[o.a,o.b].concat(o.a.n,o.b.n).forEach(function(t){if(t&&by3.indexOf(t)<0&&Math.hypot(t.x-c.p[0],t.z-c.p[1])<1.25)by3.push(t)});
    if(sea)mouth(o,c.p,by3,lap?c.id:c.p.join());else{/* it rises on high ground: a cascade comes down to it from the nearest height */var T=null,rank={mountain:2,hills:1};by3.forEach(function(t){var v=rank[t.t.terrain];if(v&&t.ko&&!t.u&&!t.nat&&!t.vol&&(!T||v>rank[T.t.terrain]))T=t});if(T){(T.fa=T.fa||[]).push([c.p[0],c.p[1],Math.max(.062,o.w*1.5),rank[T.t.terrain]]);T.rk+="f"}}}}
  /* a grown river drops its sand as it meets the sea: low banks, with channels between them */
  function mouth(e,p,T,id){if(e.f<4)return;var dx=p[0]-e.m[0],dz=p[1]-e.m[1],l=Math.hypot(dx,dz)||1,k=Math.min(1.25,.8+e.f*.03),r=rng("mo"+id),B;dx/=l;dz/=l;
   B=[[.12,.34,.4],[.16,-.36,.36],[.62,.05,.42],[.6,.52,.26],[.52,-.55,.24]].slice(0,e.f>9?5:3).map(function(b){var u=(b[0]+(r()-.5)*.1)*k,v=(b[1]+(r()-.5)*.08)*k,a=b[1]*1.1,c=dx*Math.cos(a)-dz*Math.sin(a),d=dz*Math.cos(a)+dx*Math.sin(a);return[p[0]+dx*u-dz*v,p[1]+dz*u+dx*v,b[2]*k,.018,c,d]});
   var L=[];T.forEach(function(t){t.mo=p;[t].concat(t.n).forEach(function(n){if(n&&n.ko&&L.indexOf(n)<0)L.push(n)})});L.forEach(function(t){t.mb=(t.mb||[]).concat(B);t.rk+="m"+B.length})}
  recs.forEach(function(o){o.fine=o.ko&&o.r.some(function(s){return Math.hypot((s[0][0]+s[1][0])/2-o.x,(s[0][1]+s[1][1])/2-o.z)<1.2})})}
 /* how far a point is from the nearest river's bank; less than 0 is in the water */
 function rd(t,x,z){var m=9;for(var i=0;i<t.r.length;i++){var s=t.r[i],a=s[0],b=s[1],dx=b[0]-a[0],dz=b[1]-a[1],l=dx*dx+dz*dz,u=l?Math.max(0,Math.min(1,((x-a[0])*dx+(z-a[1])*dz)/l)):0,ex=x-a[0]-dx*u,ez=z-a[1]-dz*u,d=Math.sqrt(ex*ex+ez*ez)-s[2]-(s[3]-s[2])*u;if(d<m)m=d}return m}

 /* ---------- natural wonders: one shape in the land over the tiles you know of each ---------- */
 /* the known tiles of one, together; on a looping map, once for each place it can be seen from */
 function known(w){var L=w.keys.filter(function(k){return by[k]&&by[k].ko}).map(function(k){return by[k]}),a=L[0];if(!a||!lap)return a?[L]:[];
  return[a,a.lo,a.hi].filter(Boolean).map(function(a){return L.map(function(q){return[q,q.lo,q.hi].filter(function(o){return o&&Math.abs(o.x-a.x)<lap/3})[0]}).filter(Boolean)})}
 function shapes(list){recs.forEach(function(o){o.sh=null});list.forEach(function(w){known(w).forEach(function(L){var S=D.SHAPE[w.id];if(!S)return;var x=0,z=0;L.forEach(function(q){x+=q.x;z+=q.z});x/=L.length;z/=L.length;
   var b=L[1]||null,ax=b?[b.x-L[0].x,b.z-L[0].z]:[1,0],l=Math.hypot(ax[0],ax[1]),g={id:w.id,x:x,z:z,n:L.length,S:S,key:w.id+L.map(function(q){return q.k}).join("+"),tiles:L.map(function(q){return[q.x-x,q.z-z]}),ax:[ax[0]/l,ax[1]/l]};if(g.ax[0]<0)g.ax=[-g.ax[0],-g.ax[1]];
   g.river=function(u,v){var t=near(x+u,z+v);return t&&t.r.length?rd(t,x+u,z+v)+.1:9};
   D.plan(g);if(g.stream){/* its stream joins the nearest point of the river */var a=[x+g.stream[0],z+g.stream[1]],best=null;L.forEach(function(t){t.r.forEach(function(s){[0,.5,1].forEach(function(u){var p=[lerp(s[0][0],s[1][0],u),lerp(s[0][1],s[1][1],u)],d=Math.hypot(p[0]-a[0],p[1]-a[1]);if(!best||d<best[0])best=[d,p]})})});if(best){var T=near(a[0],a[1])||L[0];var s=[a,best[1],.05,.045];T.r.push(s);T.n.forEach(function(n){if(n&&n.ko)n.r.push(s)})}}
   L.forEach(function(t){t.L.forEach(function(q){if(q.ko)q.sh=g})})})})}

 /* ---------- mountains: sharp peaks, joined into ranges with known neighbours ---------- */
 function high(o){return o&&o.ko&&o.t.terrain==="mountain"&&!o.nat&&!o.vol}
 function peaks(){recs.forEach(function(t){t.pk="";if(t.vol){t.p.push([t.x,t.z,1.3,1.12,rng("vo"+t.k)()*6,1]);return}if(!high(t))return;var r=rng("mt"+t.k),m=t.u?.45:1;
  if(t.top){t.p.push([t.x,t.z,1+r()*.2,1,r()*6,0,.25]);for(var j=0;j<4;j++){var b=r()*6.28;t.p.push([t.x+Math.cos(b)*.58,t.z+Math.sin(b)*.58,.35+r()*.35,.52,r()*6,0])}}else{
  t.p.push([t.x+(r()-.5)*.3,t.z+(r()-.5)*.3,(1.15+r()*.6)*m,.98,r()*6,0]);for(var i=0;i<4;i++){var a=r()*6.28;t.p.push([t.x+Math.cos(a)*.52,t.z+Math.sin(a)*.52,(.5+r()*.55)*m,.6,r()*6,0])}}
  t.n.forEach(function(n,i){if(!high(n))return;t.pk+=i;var q=rng("rg"+t.k+i);if(q()<.45)t.p.push([t.x*.55+n.x*.45,t.z*.55+n.z*.45,.75+q()*.45,.7,q()*6,0])})})}

 /* ---------- the shape of the land at a point ---------- */
 function near(x,z){var r=Math.round(z/1.5),b=null,bd=1.05;for(var j=r-1;j<=r+1;j++){var c=Math.round(x/Q3-.5*(j&1));for(var i=c-1;i<=c+1;i++){var t=at(i,j);if(t){var dx=x-t.x,dz=z-t.z,d=dx*dx+dz*dz;if(d<bd){bd=d;b=t}}}}return b}
 /* any x to the same place on the drawn stretch of a looping map */
 function home(x){return lap?x-lap*Math.floor((x+SEAM)/lap):x}
 W.near=function(x,z){var t=near(home(x),z);return t&&by[t.k]};
 var out={sn:0,h:0,c:null,v:1,rv:9,u:0,mt:0,vol:0,sea:0,fog:0};
 /* open sea is darker the more sea there is around it */
 function deep(q){if(q.dq===undefined){var n=0;q.n.forEach(function(o){if(!o||!o.ko||o.t.terrain==="ocean")n++});q.dq=.62+.38*n/6}return q.dq}
 /* a volcano's height d of the way out in the direction c,n: steep at the top, spreading at the foot, cut by
    gullies; a crater with a ragged rim, broken low on the side toward you */
 function cone(p,d,c,n){var rim=.19,k=p[4]*3,u,gl,h,e=1+(vn(c*2.6+k+9,n*2.6)-.5)*.16-.17*ss(.72,.98,n+c*.25)-.05*ss(.6,1,-n);
  if(d<rim)return p[2]*(lerp(.74,e*.985,ss(.42,1,d/rim)));u=(d-rim)/(1-rim);h=p[2]*(Math.pow(1-u,1.75)*lerp(e,1,ss(0,.3,u))*.86+.14*(1-u)*(1-u*.4)*e);
  gl=1-Math.abs(vn(c*3.4+k+d*1.1,n*3.4+k)*2-1)-.5+(vn(c*8+k,n*8+d*3)-.5)*.6;return Math.max(0,h+gl*.2*ss(0,.22,u)*(1-u)*(1-u*.35)+(vn(p[0]+c*d*7,p[1]+n*d*7)-.5)*.07*(1-u))}
 /* the bumps in the ground follow from x and z, so on a looping map they wouldn't meet where its ends do.
    Over the last few tiles they turn into those just before the beginning. */
 var SEAM=1.3,FADE=5,tmp={};
 function samp(t,x,z,nocol){if(!lap)return samp0(t,x,z,nocol);var e=lap-SEAM,q,k,u;if(x>=e){if(q=t.lo){q.wt=t.wt;t=q;x-=lap}}else if(x<-SEAM){if(q=t.hi){q.wt=t.wt;t=q;x+=lap}}
  if(x<=e-FADE||!t.lo)return samp0(t,x,z,nocol);samp0(t,x,z,nocol);for(k in out)tmp[k]=out[k];q=t.lo;q.wt=t.wt;samp0(q,x-lap,z,nocol);u=ss(e-FADE,e,x);
  for(k in out)if(typeof out[k]==="number")out[k]=lerp(tmp[k],out[k],u);if(!nocol)out.c=mixc(tmp.c,out.c,u);return out}
 function samp0(t,x,z,nocol){var h=0,ws=0,ns=0,pv=0,cr=0,cg=0,cb=0,cw=0,v=0,rough=0,sea=0,u=0,fog=0,ri=0,mt=0,du=0,po=0,fl=0,cf=0,be=0,hs=0,hl=0,kn=0,sn=0,sd=0,ld=0,kw=0,wx,wz,L=t.L,jx,jz;
  if(!nocol){jx=x+(vn(x*3.3,z*3.3)-.5)*.34;jz=z+(vn(x*3.3+40,z*3.3)-.5)*.34;wx=x+(vn(x*1.3+60,z*1.3)-.5)*1.1;wz=z+(vn(x*1.3,z*1.3+60)-.5)*1.1}
  for(var i=0;i<L.length;i++){var q=L[i],ax=x-q.x,az=z-q.z,d2=(ax*ax+az*az)/2.56;if(d2<1){var w=(1-d2)*(1-d2);w*=w;ws+=w;h+=w*(q.u?.07:q.nat?Math.min(.1,q.s[0]):q.ko&&q.t.floodplain?Math.min(.015,q.s[0]):q.s[0]);v+=w*q.v;if(q.cf)cf+=w;if(q.hl)hl+=w;if(q.kn)for(var g=0;g<3;g++){var kq=q.kn[g],kx0=x-kq[0],kz0=z-kq[1],kd=(kx0*kx0+kz0*kz0)/(kq[2]*kq[2]);if(kd<1){kd=1-kd;kd*=kd*kq[3];kn=Math.max(kn,kd)+Math.min(kn,kd)*.35}}if(q.be&&q.ko&&!q.u)be+=w;if(q.sea){sea+=w;hs+=w*q.s[0]}else if(q.du)du+=w;else if(q.fl)fl+=w;else if(q.po)po+=w;if(!q.ko)fog+=w;pv+=w*q.pv;if(t.sh&&q.nat===t.sh.id)ns+=w;if(q.u)u+=w;else rough+=w*(q.nat?.03:q.s[2])}
   if(!nocol&&t.wt){var kx=wx-q.x,kz=wz-q.z,k2=(kx*kx+kz*kz)/3.3;if(k2<1){k2=(1-k2)*(1-k2);kw+=k2;if(!q.ko)sd+=k2*.5;else if(!q.sea)ld+=k2;else sd+=k2*(q.t.terrain==="ocean"?deep(q):.2)}}
   if(!nocol){var bx=jx-q.x,bz=jz-q.z,e2=(bx*bx+bz*bz)/2.56;if(e2<1){var y=Math.pow(1-e2,7),c=q.col3;cw+=y;cr+=y*c[0];cg+=y*c[1];cb+=y*c[2];if(q.sn)sn+=y}}
   for(var j=0;j<q.p.length;j++){var p=q.p[j],dx=x-p[0],dz=z-p[1],dd=dx*dx+dz*dz;if(dd>p[3]*p[3]*1.75)continue;var a=Math.atan2(dz,dx),rr=p[3]*(p[5]?1+.05*Math.sin(a*3+p[4])+.04*Math.sin(a*5+p[4]*2):1+.2*Math.sin(a*3+p[4])+.12*Math.sin(a*5+p[4]*2)),d=Math.sqrt(dd)/rr;if(p[6])d=Math.max(0,(Math.sqrt(dd)-p[6])/(rr-p[6]));if(d<1){var m;
     if(p[5]){m=cone(p,d,Math.cos(a),Math.sin(a));ri=Math.max(ri,1-d)}else{/* sharp ridges running down between gullies */var rg=1-Math.abs(vn(x*2.7+p[4],z*2.7)*2-1);m=p[2]*Math.pow(1-d,1.12)+((rg-.55)*.4+(vn(x*5.5,z*5.5)-.5)*.2)*(1-d)*Math.min(1,d*3.2)}if(m>mt)mt=m}}}
  out.cf=0;out.be=0;if(sea>0&&(cf>0||be>0)){var se=sea/ws,lw=1-se;if(lw>.02){/* a cliff: the land keeps its height to the edge, then drops */if(cf>0){var ck=ss(.25,.7,cf/ws/lw)*(t.r.length?ss(.08,.45,rd(t,x,z)):1),en=se+(vn(x*3.1+4,z*3.1)-.5)*.17+(vn(x*8,z*8+2)-.5)*.05;if(ck>0){h=lerp(h,ws*lerp(Math.max((h-hs)/ws/lw,.27)+.05*vn(x*2,z*2),Math.min(hs/sea,-.2),ss(.45,.54,en)),ck*ss(.02,.2,se));out.cf=ck*ss(.2,.4,se)}}
   out.be=be/ws/lw*(1-out.cf)*ss(.05,.13,se+(vn(x*2.4,z*2.4+8)-.5)*.05)}}
  h/=ws;v/=ws;out.sd=kw?sd/kw:0;out.ld=kw?ld/kw:0;sea/=ws;fog/=ws;u/=ws;rough/=ws;if(rough>.001)h+=(vn(x*1.9,z*1.9)*.65+vn(x*4.3+7,z*4.3)*.35-.35)*rough*(1-ss(0,.5,u));
  if(kn>0)h+=kn*(1-ss(0,.45,sea))*(1-ss(0,.45,u));
  out.sp=0;if(hl>.01){hl/=ws;var hs1=ss(.22,.86,hl+(vn(x*1.7+5,z*1.7)-.5)*.42+(vn(x*4.3,z*4.3+5)-.5)*.16),hs2=ss(.46,.66,vn(x*.95+11,z*.95)*.8+vn(x*3.1,z*3.1+3)*.2)*ss(.6,.85,hl),hk=(1-ss(0,.4,u))*(1-ss(0,.4,sea));
   if(st&&hk>0){var ro=9;for(i=0;i<L.length;i++)if(st.roads[L[i].k])ro=Math.min(ro,off(L[i],x,z));if(ro<.5){/* a road goes up by a ramp */ro=ss(.16,.5,ro);hs1=lerp(ss(.08,.92,hl),hs1,ro);hs2*=ro;var rsp=ro}}
   h+=(.14*hs1+.08*hs2+(vn(x*5.1+2,z*5.1)-.5)*.07*4*hs1*(1-hs1))*hk;out.sp=Math.max(4*hs1*(1-hs1),4*hs2*(1-hs2))*hk*(rsp===undefined?1:rsp)}
  if(du>.01){du/=ws;var dq=(x*.8+z*.45)*1.15+vn(x*.9+3,z*.9)*1.5,df=dq-Math.floor(dq);h+=du*(1-ss(0,.4,sea/ws))*(.15*(df<.58?ss(0,.58,df):1-ss(.58,1,df))*(.35+.8*vn(x*.8,z*.8+9))-.03)}
  if(po>.01){po/=ws;h-=po*.17*ss(.55,.72,vn(x*2.9+20,z*2.9)*.7+vn(x*6.5,z*6.5+3)*.3)}
  if(fl>.01){/* a river over its banks: shallow water, with the higher ground standing out of it */h=lerp(h,-.13,ss(.12,.6,fl/ws)*ss(.36,.52,vn(x*1.7+31,z*1.7)*.65+vn(x*4.1,z*4.1+13)*.35))}
  if(sea>.01&&sea<.99)h+=(vn(x*2.6,z*2.6)-.5)*.13*(1-Math.abs(sea-.5)*2);
  var bars=t.mb?t.sb?t.sb.concat(t.mb):t.mb:t.sb;if(bars)for(j=0;j<bars.length;j++){/* a sandbar, or the shelf a reef grows on */var sb=bars[j],sq=Math.hypot((x-sb[0])*sb[4]+(z-sb[1])*sb[5],((z-sb[1])*sb[4]-(x-sb[0])*sb[5])*(sb[6]||2.1))/sb[2]*(.8+.4*vn(x*4+9,z*4));if(sq<1)h=lerp(h,Math.max(h,sb[3]),ss(1,.35,sq))}
  h+=mt;var oz=9;if(t.oz){oz=Math.hypot((x-t.x+.02)/1.45,z-t.z-.12)*(1+.1*Math.sin(Math.atan2(z-t.z-.12,x-t.x)*3+1));h=lerp(-.17,Math.max(h,.05*(1-ss(.36,.52,oz))),ss(.27,.47,oz))}out.e=0;if(ns){out.e=ns/=ws;if(t.sh.S.h){out.h=h;out.mt=mt;h=t.sh.S.h(t.sh,x-t.sh.x,z-t.sh.z,ns,out);mt=out.mt}}
  var r=t.r.length?rd(t,x,z):9;out.rv=r;if(t.mo)out.be=Math.max(out.be,1-ss(.2,.62,Math.hypot(x-t.mo[0],z-t.mo[1])+(vn(x*4,z*4)-.5)*.2));if(r<.2)h=lerp(Math.min(h,-.17),h,ss(-.035,.2,r));
  out.h=h;out.sn=cw?sn/cw:0;out.v=v;out.u=u;out.pv=pv/ws;out.mt=mt;out.vol=ri;out.sea=sea;out.fog=fog;if(!nocol)out.c=cw?[cr/cw,cg/cw,cb/cw]:t.col3;if(!nocol&&hl>.3){var hm=out.c[0]>2?1:1/255;out.c=mixc(out.c,[118*hm,92*hm,98*hm],.5*ss(.3,.7,hl)*ss(.5,.66,vn(x*2.2+9,z*2.2)*.7+vn(x*6.3,z*6.3)*.3))}if(!nocol&&oz<.75)out.c=mixc([112,150,66].map(function(v){return v*(out.c[0]>2?1:1/255)}),out.c,ss(.4,.55,oz));return out}
 function H(x,z){var t=near(x,z);return t?samp(t,x,z,true).h:0}
 W.height=function(x,z){return H(home(x),z)};

 /* ---------- models stand on the land ---------- */
 /* a built tile's own turn: the building, its yard and the houses round it stand turned by V.a and, half the time, the other way round */
 var V=null;
 function vx(x,z){x*=V.m;return[x*V.c+z*V.s,-x*V.s+z*V.c]}
 function put(t,x,z,rot,k){if(!V)return put0(t,x,z,rot,k);var p=vx(x,z),g=put0(t,p[0],p[1],(rot||0)*V.m+V.a,(k||1)*(V.k||1));G.mir=V.m<0;return g}
 function put0(t,x,z,rot,k){var X=t.x+x,Z=t.z+z;G.lit=t.v;G.m=0;return G.at(X,samp(near(X,Z)||t,X,Z,true).h-.01,Z,rot,k)}
 function wet(t,x,z,y){if(V){var p=vx(x,z);x=p[0];z=p[1]}var X=t.x+x,Z=t.z+z,q=near(X,Z);if(!q||!q.ko)return true;var o=samp(q,X,Z,true);y=y||0;return o.h<(y>.003&&o.sea<.06?.003:y)||o.rv<.12}/* a flood plain is low but dry: only near the sea is a little more height asked for */
 var D=M3.models(G,put,function(t,x,z,y){var p=V?vx(x,z):[x,z];return wet(t,x,z,y)||off(t,t.x+p[0],t.z+p[1])<(t.c||t.b||t.w?.15:.16)}),rock=D.rock;

 /* a block is built a tile at a time (step), so no frame waits for a whole one. job: the one under way */
 var job=null;
 function build(b){while(!step(b));}
 function step(b){var F=far?"F":"",O=far?"":"F",i;
  if(!job||job.b!==b||job.far!==far||job.want!==b.want){dusk(!!st.lamps);ter.n=wat.n=sma.n=glo.n=G.n=0;W.built++;job={b:b,far:far,want:b.want,i:0};b.t.forEach(function(t){t.rw=null;t.n.forEach(function(n){if(n)n.rw=null})})}
  if(b.want!==b.sig[far]){if(job.i<b.t.length){var t=b.t[job.i++];G.far=!!far;try{land(t);if(t.ko)dress(t)}finally{G.far=false}return false}
   R.set("land"+F,b.id,ter,b.ball);R.set("water"+F,b.id,wat,b.ball);R.set("things"+F,b.id,G,b.ball);R.set("small"+F,b.id,sma,b.ball);R.set("glow"+F,b.id,glo,b.ball);b.sig[far]=b.want;
   if(b.sig[1-far]!==null&&b.sig[1-far]!==b.want){["land","water","things","small","glow"].forEach(function(n){R.set(n+O,b.id,null)});b.sig[1-far]=null}/* out of date */
   R.level[b.id]=far}
  job=null;bor.n=clo.n=0;if(b.want!==b.cs){b.t.forEach(cloud);R.set("clouds",b.id,clo,b.ball);b.t.forEach(function(t){t.rg=null});b.cs=b.want}
  if(b.wantB!==b.bs){b.t.forEach(border);R.set("borders",b.id,bor,b.ball);b.bs=b.wantB=b.wantB.replace("*","")}return true}

 function res(t){if(far)return!t||!t.ko?4:t.vol?13:t.nat&&t.sh?11:t.fine?10:t.sea?t.n.some(function(n){return n&&n.ko&&!n.sea})?6:4:t.p.length||t.n.some(function(n){return n&&(n.sea||n.p.length)})?t.cf?8:6:4;return!t||!t.ko?8:t.vol?24:t.nat&&t.sh?t.sh.n>2&&t.sh.S.fine||18:t.fine||t.p.length||t.po||t.oz||t.cf||(t.hl||t.n.some(function(n){return n&&n.hl}))||t.sb||t.mb||t.sea&&t.n.some(function(n){return n&&n.cf})?12:t.du?10:8}/* land is finer where a river or a wonder shapes it */
 function land(t){var i,j,s,N=res(t),un=!t.ko&&!t.n.some(function(n){return n&&n.ko});
  if(un)return;/* the clouds cover it */
  function P(s,i,j){var a0=(s*60-90)*Math.PI/180,a1=((s+1)*60-90)*Math.PI/180,u=(i-j)/N,v=j/N;return[t.x+Math.cos(a0)*u+Math.cos(a1)*v,t.z+Math.sin(a0)*u+Math.sin(a1)*v]}
  function rk(o){return o&&o.p.length}
  var isR=rk(t)||t.n.some(rk),water=t.sea||t.sh||t.po||t.oz||t.r.length||t.n.some(function(n){return n&&(n.sea||n.po)}),memo={};t.L.forEach(function(q){q.wt=0});t.wt=water;
  function V(p){var key=Math.round((p[0]-t.x)*200)+"_"+Math.round((p[1]-t.z)*200),r=memo[key];if(r)return r;var o=samp(t,p[0],p[1]);r=memo[key]={p:[p[0],o.h,p[1]],c:o.c,v:o.v,m:o.mt,u:o.pv,e:o.e,vol:o.vol,rv:o.rv,f:o.fog,s:o.sn,sd:o.sd,ld:o.ld,cf:o.cf,be:o.be,sp:o.sp};if(!far||!isR||o.e||o.vol){var d=o.vol?.03:.05,a=samp(t,p[0]+d,p[1],true).h,b=samp(t,p[0],p[1]+d,true).h;r.n=M3.v.norm([-(a-r.p[1])/d,1,-(b-r.p[1])/d])}return r}
  function emit(a,b,c){var n=M3.v.norm(M3.v.cross(M3.v.sub(b.p,a.p),M3.v.sub(c.p,a.p)));if(n[1]<0)n=[-n[0],-n[1],-n[2]];
   var m=(a.m+b.m+c.m)/3,y=(a.p[1]+b.p[1]+c.p[1])/3,cx=(a.p[0]+b.p[0]+c.p[0])/3,cz=(a.p[2]+b.p[2]+c.p[2])/3,rk=null,q,i,V3=[a,b,c],fire=false;
   if((a.vol+b.vol+c.vol)>0&&a.n&&b.n&&c.n){/* the shader paints it, over the land's own colour */for(i=0;i<3;i++)ter.raw(V3[i].p,V3[i].n,V3[i].c,V3[i].v,10);rk=1}else{
   if(m>.03){var vol=(a.vol+b.vol+c.vol)/3;rk=mixc(ROCK,ROCKD,hh(cx*9,cz*9));if(vol>0){rk=mixc([92,76,72],[66,56,58],vn(cx*4,cz*4));if(vol>.82){rk=[226,84,16];fire=true}}
    else if(y>1.02+vn(cx*3,cz*3)*.4&&n[1]>.38)rk=vol>0?SNOW:rk;}
   var peak=rk&&!((a.vol+b.vol+c.vol)>0)&&m>.1;/* the shader paints a mountain's stone, grass and snow */if(peak)rk=[134,128,122];
   var ev=(a.e+b.e+c.e)/3,tn=ev>.4&&t.sh.S.tint?t.sh.S.tint(t.sh,cx-t.sh.x,cz-t.sh.z,y,n[1],ev):null;
   if(tn){for(i=0;i<3;i++){q=V3[i];ter.raw(q.p,tn.f||!q.n?n:q.n,mixc(rk&&!tn.f?rk:q.c,tn.c,tn.w),q.v,tn.m||1)}}else
   if(!rk&&(a.cf+b.cf+c.cf)>.9&&n[1]<.8&&y>-.24){/* a cliff's face: beds of stone, darker toward the water */var bed=vn(y*34+vn(cx*2,cz*2)*3,7),cl=mixc([124,112,98],[172,160,140],bed);cl=shade(cl,(.66+.34*ss(-.06,.16,y))*(.9+.2*vn(cx*7,cz*7)));for(i=0;i<3;i++)ter.raw(V3[i].p,n,cl,V3[i].v,2)}else
  for(i=0;i<3;i++){q=V3[i];var col=rk?mixc(q.c,rk,fire?1:ss(.03,.2,q.m)*(1-ss(.3,.6,q.f))):q.c;if(q.s>.05&&!rk)col=mixc(col,SNOW,ss(.47,.6,vn(q.p[0]*1.5,q.p[2]*1.5)*.68+vn(q.p[0]*4.6,q.p[2]*4.6)*.32)*q.s*.92);if(q.u>.42&&!rk)col=mixc(col,STONE,ss(.42,.6,q.u+(vn(q.p[0]*6,q.p[2]*6)-.5)*.16)*.9);if(q.be>0&&!rk)col=mixc(col,[226,206,156],q.be*.95);if(q.rv<.13&&!rk)col=mixc(col,[186,172,122],(1-ss(.02,.12,q.rv))*.85);
    /* bare rock on a highland's rim: beds of stone where the ground is steep */var sp=q.sp>.05&&!rk&&q.n?.45*ss(.3,.8,q.sp)*ss(.9,.74,q.n[1]):0;if(sp>0)col=mixc(col,shade(mixc([112,104,92],[158,148,130],vn(q.p[1]*26+vn(q.p[0]*2,q.p[2]*2)*3,3)),.84+.3*vn(q.p[0]*8,q.p[2]*8)),sp);
    ter.raw(q.p,!q.n?n:rk?M3.v.norm([q.n[0]+n[0]*.3,q.n[1]+n[1]*.3,q.n[2]+n[2]*.3]):q.n,col,q.v,fire?4:peak?6:rk&&q.m>.12?2:q.u>.5&&!rk&&q.rv>.08?3:1)}}
   if(water&&(a.p[1]<.03||b.p[1]<.03||c.p[1]<.03))for(i=0;i<3;i++){q=V3[i];var dep=Math.max(0,-.055-q.p[1]);wat.raw([q.p[0],-.055,q.p[2]],[0,1,0],[Math.min(255,dep*430),(q.sd||0)*255,(q.ld||0)*255],q.v)}}
  for(s=0;s<6;s++){var g=[];for(i=0;i<=N;i++){g[i]=[];for(j=0;j<=i;j++)g[i][j]=V(P(s,i,j))}
   /* meet a plainer neighbour's edge exactly */
   var M=res(t.n[[1,0,5,4,3,2][s]]);if(N>M)for(j=0;j<=N;j++){var f=j*M/N,f0=Math.floor(f+1e-6),fr=f-f0;if(fr<1e-6)continue;var p0=P(s,N,f0*N/M),p1=P(s,N,(f0+1)*N/M),o=Object.assign({},g[N][j]);o.p=[o.p[0],lerp(samp(t,p0[0],p0[1],true).h,samp(t,p1[0],p1[1],true).h,fr),o.p[2]];g[N][j]=o}
   for(i=0;i<N;i++)for(j=0;j<=i;j++){emit(g[i][j],g[i+1][j],g[i+1][j+1]);if(j<i)emit(g[i][j],g[i+1][j+1],g[i][j+1])}}}

 /* ---------- clouds over land you haven't found ----------
    a flat bank of white, thinning out over the last known tiles; the shader draws the billows */
 function hid(c,r){if(lap){/* past the top and bottom: ice where you know the last row, then cloud */if(r<-2||r>gh+1)return true;r=Math.max(0,Math.min(gh-1,r))}var o=at(c,r);return!o||!o.ko}
 var rim=0;/* set by cloudAt: how much of that cloud is past the map's edge, where it settles low like mist */
 function cloudAt(x,z){var r0=Math.round(z/1.5),s=0,w=0,f=0;for(var r=r0-1;r<=r0+1;r++){var c0=Math.round(x/Q3-.5*(r&1));for(var c=c0-1;c<=c0+1;c++){var dx=x-Q3*(c+.5*(r&1)),dz=z-1.5*r,d=(dx*dx+dz*dz)/2.56;if(d<1){d=(1-d)*(1-d);if(!lap&&(c<0||r<0||c>=gw||r>=gh)){d*=8;f+=d}w+=d;if(hid(c,r))s+=d}}}rim=s?f/s:0;return w?s/w:1}
 function cloud(t){cloudHex(t.x,t.z,t.col,t.row)}
 function cloudHex(cx,cz,col,row){var d=row&1,N6=[[1,0],[d,-1],[d-1,-1],[-1,0],[d-1,1],[d,1]],h=hid(col,row),n=N6.filter(function(e){return hid(col+e[0],row+e[1])}).length;if(!h&&!n)return;
  var N=h&&n===6?1:7,up=[0,1,0],white=[255,255,255],i,j,s;function V(s,i,j){var a0=(s*60-90)*Math.PI/180,a1=((s+1)*60-90)*Math.PI/180,u=(i-j)/N,v=j/N,x=cx+Math.cos(a0)*u+Math.cos(a1)*v,z=cz+Math.sin(a0)*u+Math.sin(a1)*v,a=cloudAt(x,z),out=lap?Math.max(0,-z-4,z-W.d-2.5):Math.max(0,-x-.9,-z-1,x-W.w,z-W.d+.6);return[[x,lerp(lerp(.3+.16*a,.0,rim),.46,ss(.3,5,out)),z],N===1?1:a]}
  function T(a,b,c){[a,b,c].forEach(function(p){clo.raw(p[0],up,white,p[1])})}
  for(s=0;s<6;s++)for(i=0;i<N;i++)for(j=0;j<=i;j++){T(V(s,i,j),V(s,i+1,j),V(s,i+1,j+1));if(j<i)T(V(s,i,j),V(s,i+1,j+1),V(s,i,j+1))}}
 /* the same bank carries on past the edges of the map */
 function beyond(){var E=4,F=90,c,r,i;
  if(lap){E=6;for(i=0;i<gw/B4;i++){clo.n=0;for(r=-E;r<gh+E;r++)if(r<0||r>=gh)for(c=i*B4;c<Math.min(gw,i*B4+B4);c++)cloudHex(Q3*(c+.5*(r&1)),1.5*r,c,r);R.set("clouds","rim"+i,clo,[Q3*(i*B4+2),0,W.d/2,W.d/2+14])}
   clo.n=0;[[-E*1.5-F,-E*1.5],[1.5*(gh+E-1),1.5*(gh+E-1)+F]].forEach(function(z){var a=W.w/2-F*2,b=W.w/2+F*2;[[a,z[0]],[a,z[1]],[b,z[1]],[a,z[0]],[b,z[1]],[b,z[0]]].forEach(function(p){clo.raw([p[0],.46,p[1]],[0,1,0],[255,255,255],1)})});R.set("clouds","beyond",clo,[W.w/2,0,W.d/2,1e4]);return}
  clo.n=0;for(r=-E;r<gh+E;r++)for(c=-E;c<gw+E;c++)if(!(c>=0&&r>=0&&c<gw&&r<gh))cloudHex(Q3*(c+.5*(r&1)),1.5*r,c,r);
  var x0=Q3*(-E+.5),x1=Q3*(gw+E-.5),z0=-1.5*E,z1=1.5*(gh+E-1),y=.46;function q(a,b,c,d){[[a,b],[a,d],[c,d],[a,b],[c,d],[c,b]].forEach(function(p){clo.raw([p[0],y,p[1]],[0,1,0],[255,255,255],1)})}
  q(x0-F,z0-F,x1+F,z0);q(x0-F,z1,x1+F,z1+F);q(x0-F,z0,x0,z1);q(x1,z0,x1+F,z1);R.set("clouds","beyond",clo,[W.w/2,0,W.d/2,1e4])}

 /* ---------- the ice that closes off the top and bottom of a looping map ---------- */
 function ice(){var K=22,rows=[0,.05,.3,.6,1,1.5,2.05,2.7,3.4,4.2,5.1,6.2,7.6,9.5],n=Math.ceil(gw/B4),WHITE=[240,245,250],BLUE=[168,204,226];
  /* noise that meets itself after one lap */
  function nz(x,z){var u=ss(lap-5,lap,x),v=u<1?vn(x,z):0;return u?lerp(v,vn(x-lap,z),u):v}
  function edge(x,s){/* how far the shelf reaches over the last row: tongues and bays */var q=nz(x*1,s*40+3),w=nz(x,s*40+50);return .06+.42*ss(.25,.8,q)+.22*w}
  function high(x,v,s){var r=1-Math.abs(2*nz(x,v*1.3+s*70+9)-1),d=1-Math.abs(2*nz(x,v*.8+s*70+30)-1);return .05+ss(0,.5,v)*(.05+.2*Math.pow(r,5)+.12*Math.pow(d,7)+.05*nz(x,v*2+s*70+60))*(1-.5*ss(4,8,v))}
  [0,1].forEach(function(s){var z0=s?W.d-1.5+.46:-.46,dir=s?1:-1;for(var c=0;c<n;c++){var x0=Q3*c*B4,w=Math.min(Q3*B4,lap-x0),M=new M3.Mesh(),i,j,G2=[];
   for(j=0;j<rows.length;j++){G2.push([]);for(i=0;i<=K;i++){var x=x0+w*i/K,v=rows[j],y=j?high(x,v,s):-.22,e=.06,nx=j?(high(x-e,v,s)-high(x+e,v,s))/(2*e):0,nv=j>1?(high(x,v-e,s)-high(x,v+e,s))/(2*e):-1.4,f=j>1?ss(.55,.9,1-Math.abs(2*nz(x,v*1.3+s*70+9)-1)):0;
     G2[j].push({p:[x,y,z0+dir*(v-edge(x,s)*(1-ss(.6,2,v)))],n:M3.v.norm([nx,1,nv*dir]),c:j<2?BLUE:mixc(WHITE,BLUE,Math.min(.75,.42*f+.5*(1-ss(.05,.5,v))+.25*ss(.5,.8,nz(x,v*.7+s*70+90))))})}}
   for(j=0;j<rows.length-1;j++)for(i=0;i<K;i++){var a=G2[j][i],b=G2[j][i+1],d=G2[j+1][i+1],e=G2[j+1][i];(s?[a,e,d,a,d,b]:[a,b,d,a,d,e]).forEach(function(q){M.raw(q.p,q.n,q.c,1,8)})}
   R.set("land","ice"+s+"-"+c,M,[x0+w/2,0,z0+dir*4,9])}})}

 /* ---------- borders: a ribbon just inside each empire's edge ----------
    solid where you can see now; dashed for land as you last saw it */
 function y(x,z,t,up){return Math.max(-.05,samp(near(x,z)||t,x,z,true).h)+(up||.022)}
 function border(t){var w=t.own;if(t.nat&&!t.p.length&&t.nat!=="mount_remembrance")ribbon(t,function(n){return n&&n.nat===t.nat},[96,226,212],.07,false,.4);if(!w)return;
  ribbon(t,function(n){return n&&n.own&&n.own.c===w.c&&n.own.kind!=="old"===(w.kind!=="old")},mixc(hex(w.c),[255,255,255],.06),(t.p.length?.08:.17),w.kind==="old",w.kind==="old"?.6:1)}
 function ribbon(t,same,col,q,dash,a1){var up=[0,1,0];t.n.forEach(function(n,i){if(same(n))return;var a=corner(t,SIDE[i][0]),b=corner(t,SIDE[i][1]),ia=[lerp(a[0],t.x,q),lerp(a[1],t.z,q)],ib=[lerp(b[0],t.x,q),lerp(b[1],t.z,q)];
   for(var s=0;s<8;s++){if(dash&&s%4>1)continue;var u=s/8,v=(s+1)/8,p=function(A,Q,w){var x=lerp(A[0],Q[0],w),z=lerp(A[1],Q[1],w);return[x,y(x,z,t),z]},A=p(a,b,u),Bq=p(a,b,v),C=p(ia,ib,v),E=p(ia,ib,u);bor.raw(A,up,col,a1);bor.raw(Bq,up,col,a1);bor.raw(C,up,col,0);bor.raw(A,up,col,a1);bor.raw(C,up,col,0);bor.raw(E,up,col,0)}
   if(dash)return;/* close the wedge where the border turns away along the next tile */
   [[a,ia],[b,ib]].forEach(function(w){var v=w[0],best=null;t.n.forEach(function(m,j){if(j===i||!same(m))return;var c0=corner(t,SIDE[j][0]),c1=corner(t,SIDE[j][1]);[[c0,c1],[c1,c0]].forEach(function(cc){if(Math.hypot(cc[0][0]-v[0],cc[0][1]-v[1])<.01)best=[lerp(cc[0][0],cc[1][0],q),lerp(cc[0][1],cc[1][1],q)]})});
    if(best){var Y=function(p){return[p[0],y(p[0],p[1],t),p[1]]};bor.raw(Y(v),up,col,a1);bor.raw(Y(w[1]),up,col,0);bor.raw(Y(best),up,col,0)}})})}

/* ---------- roads ----------
    each tile with one has a point near its middle, and the road bends past it from edge to edge.
    it meets the next tile halfway between their two points, so there is never a corner */
 var DUST=[156,126,88],RUT=[112,84,54],GRAVEL=[134,128,118];
 /* where three road tiles all touch, the shortest two links are enough: no little triangles */
 function link(a,b){if(!b||!b.ko||!st.roads[b.k])return false;function w(p,q){var k=p.k<q.k?p.k+"|"+q.k:q.k+"|"+p.k,A=mid(p),B=mid(q);return Math.hypot(A[0]-B[0],A[1]-B[1])+rng("rl"+k)()*.01}var me=w(a,b);return!a.n.some(function(c){return c&&c!==b&&c.ko&&st.roads[c.k]&&b.n.indexOf(c)>=0&&w(a,c)<me&&w(b,c)<me})}
 function mid(t){if(!t.rm){var r=rng("rm"+t.k),k=t.c||t.b||t.w?0:.17;t.rm=[t.x+(r()-.5)*2*k,t.z+(r()-.5)*2*k]}return t.rm}
 function ways(t){if(t.rw)return t.rw;var L=[],m=mid(t),stop=t.c?.40:t.b||t.w?.50:0,E=t.n.filter(function(n){return link(t,n)}).map(function(n){var q=mid(n);return[(m[0]+q[0])/2,(m[1]+q[1])/2]});
  function q2(a,c,b,o){var P=[],n=far?5:12;for(var i=0;i<=n;i++){var u=i/n,v=1-u;P.push([v*v*a[0]+2*u*v*c[0]+u*u*b[0],v*v*a[1]+2*u*v*c[1]+u*u*b[1]])}P.end=o;L.push(P)}
  if(stop)E.forEach(function(e){var d=Math.hypot(e[0]-t.x,e[1]-t.z),f=stop/d,b=[t.x+(e[0]-t.x)*f,t.z+(e[1]-t.z)*f];q2(e,[(e[0]+b[0])/2,(e[1]+b[1])/2],b)});
  else if(!E.length)q2([m[0]-.24,m[1]+.03],m,[m[0]+.24,m[1]-.04],2);
  else if(E.length===1)q2(E[0],[(E[0][0]+m[0])/2,(E[0][1]+m[1])/2],m,1);
  else{/* the two that run straightest make the main way; the rest join it */var best=[2,0,1];for(var i=0;i<E.length;i++)for(var j=i+1;j<E.length;j++){var a=[E[i][0]-m[0],E[i][1]-m[1]],b=[E[j][0]-m[0],E[j][1]-m[1]],c=(a[0]*b[0]+a[1]*b[1])/Math.hypot(a[0],a[1])/Math.hypot(b[0],b[1]);if(c<best[0])best=[c,i,j]}
   var A=E[best[1]],B=E[best[2]],o=[(A[0]+2*m[0]+B[0])/4,(A[1]+2*m[1]+B[1])/4];q2(A,m,B);E.forEach(function(e,i){if(i!==best[1]&&i!==best[2])q2(e,[(e[0]+o[0]*2)/3,(e[1]+o[1]*2)/3],o)})}
  return t.rw=L}
 /* how far a point is from the middle of the nearest road on its tile */
 function off(t,x,z){if(!st||!st.roads[t.k]||!t.ko)return 9;var L=ways(t),m=9;for(var i=0;i<L.length;i++)for(var P=L[i],j=0;j<P.length-1;j++){var a=P[j],b=P[j+1],dx=b[0]-a[0],dz=b[1]-a[1],l=dx*dx+dz*dz,u=l?Math.max(0,Math.min(1,((x-a[0])*dx+(z-a[1])*dz)/l)):0,d=Math.hypot(x-a[0]-dx*u,z-a[1]-dz*u);if(d<m)m=d}return m}
 /* ---------- China's Great Wall ----------
    along the back of each tile it crosses, so what stands there stays in view, and up to the
    city it ends at. A tower on every tile */
 function wl(t){return!t||!t.ko?0:st.wall&&st.wall[t.k]?1:t.c?2:0}
 function wmid(t){return[t.x,t.z-(t.c?0:.38)]}
 function warms(t){var m=wmid(t);return t.n.filter(function(n){return wl(n)&&!(wl(n)===1&&t.n.some(function(c){return c&&c!==n&&wl(c)===1&&n.n.indexOf(c)>=0&&c.k<t.k&&c.k<n.k}))}).map(function(n){var q=wmid(n),f=n.c?.62:.5;return[m,[m[0]+(q[0]-m[0])*f,m[1]+(q[1]-m[1])*f]]})}
 function offwall(t,x,z){if(wl(t)!==1)return 9;var m=9;warms(t).forEach(function(P){var a=P[0],dx=P[1][0]-a[0],dz=P[1][1]-a[1],u=Math.max(0,Math.min(1,((x-a[0])*dx+(z-a[1])*dz)/(dx*dx+dz*dz||1)));m=Math.min(m,Math.hypot(x-a[0]-dx*u,z-a[1]-dz*u))});return m}
 function greatwall(t){var c=[178,164,140],tx=G.tex,m=wmid(t);G.lit=t.v;G.m=0;G.tex=st.lamps?0:7;
  function hh(x,z){return Math.max(samp(near(x,z)||t,x,z,true).h,-.02)}
  warms(t).forEach(function(P){var a=P[0],b=P[1],dx=b[0]-a[0],dz=b[1]-a[1],l=Math.hypot(dx,dz)||1,n=far?4:Math.max(4,Math.round(l/.1)),r=Math.atan2(-dz,dx),w=l/n;
   for(var i=0;i<n;i++){var u=(i+.5)/n,x=a[0]+dx*u,z=a[1]+dz*u,y=Math.max(hh(x-dx/l*w/2,z-dz/l*w/2),hh(x+dx/l*w/2,z+dz/l*w/2));G.at(x,y,z,r,1);G.box(0,-.16,0,w*1.02,.3,.1,c,[196,184,160]);
    if(!far){[-1,1].forEach(function(s){G.box(0,.14,s*.043,w*1.02,.022,.016,M3.shade(c,1.05));G.box(-w*.24,.16,s*.043,w*.42,.026,.016,M3.shade(c,1.1))})}}});
  G.at(m[0],hh(m[0],m[1]),m[1],0,1);G.box(0,-.16,0,.2,.43,.2,M3.shade(c,.97),[200,188,164]);G.box(0,.25,0,.225,.025,.225,M3.shade(c,1.08));if(!far){[-1,1].forEach(function(s){[-1,0,1].forEach(function(q){G.box(q*.088,.275,s*.1,.045,.035,.022,M3.shade(c,1.1));G.box(s*.1,.275,q*.088,.022,.035,.045,M3.shade(c,1.1))});G.box(s*.045,.13,.101,.035,.055,.004,[58,50,44])});G.box(0,.275,0,.11,.06,.11,[190,178,154]);G.cyl(0,.335,0,.7071*.17,.02,.06,4,[96,92,96],Math.PI/4)}
  G.tex=tx}
 function road(t){var rail=st.rails,town=t.c||t.b||t.w,v=Math.max(t.v,far?.6:.4),W1=far?.17:.135,R=far?[-1,-.5,0,.5,1]:[-1,-.7,-.42,-.27,0,.27,.42,.7,1],q=rng("rx"+t.k),up=[0,1,0];
  function deck(rv){return .03+.042*(1-ss(-.07,.16,rv))}
  function tone(d,x,z,g){var n=(vn(x*9,z*9)-.5)*.03,e=1-ss(far?.07:.068,far?.165:.128,d+n);
   if(town&&!rail&&Math.hypot(x-t.x,z-t.z)<.7){var pv=1-ss(.1,.112,d);return[mixc(g,shade(STONE,.93),pv),pv]}
   if(rail)return[mixc(g,far?[96,88,82]:shade(GRAVEL,.9+hh(x*40,z*40)*.2),e),e];
   if(far)return[mixc(g,[140,108,74],e),e];
   var rut=ss(.012,.03,d)*(1-ss(.04,.062,d)),c=mixc(DUST,g,.32*(1-ss(0,.022,d)));c=mixc(c,RUT,rut*(.55+.4*vn(x*7,z*7)));return[mixc(g,c,e),e]}
  ways(t).forEach(function(P){var N=P.length-1,rows=[],len=0,i,j,D0=[];
   for(i=0;i<=N;i++){var a=P[Math.max(0,i-1)],b=P[Math.min(N,i+1)],dx=b[0]-a[0],dz=b[1]-a[1],l=Math.hypot(dx,dz)||1,nx=-dz/l,nz=dx/l,p=P[i],o,h,n0,d=.06;
    o=samp(near(p[0],p[1])||t,p[0],p[1],true);h=o.h;var rv=o.rv;n0=M3.v.norm([-(H(p[0]+d,p[1])-H(p[0]-d,p[1]))/d/2,1,-(H(p[0],p[1]+d)-H(p[0],p[1]-d))/d/2]);
    if(i)len+=Math.hypot(p[0]-P[i-1][0],p[1]-P[i-1][1]);D0.push({p:p,s:len,t:[dx/l,dz/l],n:[nx,nz],h:h,rv:rv});
    rows.push(R.map(function(f){var x=p[0]+nx*W1*f,z=p[1]+nz*W1*f,T=near(x,z)||t,o=samp(T,x,z),y=o.h,uu=o.u,g=mixc(mixc(o.c,STONE,uu>.42?ss(.42,.6,uu)*.9:0),[186,172,122],o.rv<.13?(1-ss(.02,.12,o.rv))*.85:0),dd=Math.min(off(t,x,z),T!==t?off(T,x,z):9);
     if(P.end&&i===N||P.end===2&&!i)dd=1;
     var k=tone(dd,x,z,g);return{r:o.rv,u:uu,p:[x,Math.max(y,-.03)+.006+.016*k[1],z],c:k[0],v:lerp(t.v,v,k[1])}}));
    rows[i].nn=n0;rows[i].w=rv<.03}
   for(i=0;i<N;i++){for(j=0;j<R.length-1;j++){var A=rows[i][j],B=rows[i][j+1],C=rows[i+1][j+1],F=rows[i+1][j],na=rows[i].nn,nb=rows[i+1].nn,m=town&&!rail&&Math.hypot(A.p[0]-t.x,A.p[2]-t.z)<.7||(A.u+C.u)/2>.5?3:1;if(Math.min(A.r,B.r,C.r,F.r)<.035)continue;if(st.inked&&m===1&&Math.abs(R[j])<.75&&Math.abs(R[j+1])<.75)m=2;/* a pen has to know which ground is road */
     [[A,na],[B,na],[C,nb],[A,na],[C,nb],[F,nb]].forEach(function(e){G.raw(e[0].p,e[1],e[0].c,e[0].v,m)})}}
   function spot(s){for(var i=1;i<D0.length-1&&D0[i].s<s;)i++;var a=D0[i-1],b=D0[i],u=(s-a.s)/(b.s-a.s||1),x=lerp(a.p[0],b.p[0],u),z=lerp(a.p[1],b.p[1],u),tx=lerp(a.t[0],b.t[0],u),tz=lerp(a.t[1],b.t[1],u),o=samp(near(x,z)||t,x,z,true);return{x:x,z:z,r:Math.atan2(-tz,tx),h:o.h,rv:o.rv,y:o.rv<.13?Math.max(o.h+.02,deck(o.rv)):o.h+.02}}
   G.lit=v;G.m=0;var tx0=G.tex,w=[134,98,64],s;
   if(far){if(rows.some(function(r){return r.w}))for(s=0;s<len;s+=.05){var e=spot(s);if(e.rv<.1){G.at(e.x,e.y,e.z,e.r,1);G.quad([-.03,0,.1],[.03,0,.1],[.03,0,-.1],[-.03,0,-.1],rail?[96,88,82]:[176,140,96])}}G.tex=tx0;return}
   G.tex=7;
   /* a bridge where it meets water: planks, a rail each side, posts down into the river */
   var st0=.028,cnt=0,K=26,run=[];for(i=0;i<=K;i++)run.push(spot(len*i/K));
   /* a bar that follows the road: k to its side, from y0 to y1, w thick */
   function bar(k,y0,y1,w,col,lo,only){for(var i=0;i<K;i++){var a=run[i],b=run[i+1];if(only&&Math.min(a.rv,b.rv)>.1)continue;function P(e,o,y){return[e.x+Math.sin(e.r)*(k+o),e.y+y,e.z+Math.cos(e.r)*(k+o)]}G.at(0,0,0,0,1);
     G.quad(P(a,w,y1),P(b,w,y1),P(b,-w,y1),P(a,-w,y1),col);G.quad(P(a,w,y0),P(b,w,y0),P(b,w,y1),P(a,w,y1),lo);G.quad(P(b,-w,y0),P(a,-w,y0),P(a,-w,y1),P(b,-w,y1),lo)}}
   if(run.some(function(e){return e.rv<.1})){for(s=st0/2;s<len;s+=st0){var e=spot(s);if(e.rv<.115){var f=spot(Math.min(len,s+.01)),g0=spot(Math.max(0,s-.01));G.at(e.x,e.y,e.z,e.r,1);var pl=shade(w,.88+hh(e.x*50,e.z*50)*.24),sl=(f.y-g0.y)/.02*st0*.47,X=st0*.47;G.quad([-X,-sl,.104],[X,sl,.104],[X,sl,-.104],[-X,-sl,-.104],pl);
      if(cnt++%3===1)[-1,1].forEach(function(k){G.box(0,-.17,k*.1,.014,.232,.014,shade(w,.78))})}}
    [-1,1].forEach(function(k){bar(k*.1,-.026,-.001,.007,shade(w,.8),shade(w,.62),1);bar(k*.1,.05,.061,.0065,shade(w,1.12),shade(w,.8),1)})}
   if(rail){for(s=.024;s<len;s+=.05){var e=spot(s);G.at(e.x,e.y,e.z,e.r,1);G.box(0,-.006,0,.021,.012,.155,shade([104,76,54],.85+hh(e.x*30,e.z*30)*.3))}
    G.tex=9;[-1,1].forEach(function(k){bar(k*.047,.004,.021,.0062,[176,176,182],[96,84,78])})}
   else if(!town){/* stones thrown to the side */G.tex=0;for(i=0;i<9;i++){var e=spot(q()*len),k=(q()<.5?-1:1)*(.095+q()*.05);if(e.rv<.14)continue;G.at(e.x+Math.sin(e.r)*k,e.h,e.z+Math.cos(e.r)*k,q()*6,1);G.m=2;G.blob(0,.002,0,.009+q()*.013,.7,shade([166,156,138],.85+q()*.25),q,.25);G.m=0}}
   G.tex=tx0});G.m=0}

 /* ---------- by night (Settings, Map style) ----------
    lamps along the roads, and a light for each of them and for the lamps in the towns */
 function dusk(on){if(on===!!G.flame)return;if(!on){delete G.flame;delete G.box;delete G.cyl;delete G.raw;G.open=0;return}
  G.flame=function(x,y,z,k){var p=G.w([x,y,z]),a=(k||1)*(G.lit>.5?1:.4);[[-1,-1],[1,-1],[1,1],[-1,-1],[1,1],[-1,1]].forEach(function(q){glo.raw(p,[q[0],q[1],0],[255,176,92],a,1)})};
  /* only what is as big as a house has lit windows: not a pillar, a step or a beam */
  function thin(f,small){return function(){var x=this.tex,a=arguments,k=this.k;if(x===7&&small(a,k))this.tex=0;try{f.apply(this,a)}finally{this.tex=x}}}
  /* nor boats, wonders and places under the open sky */
  var raw=G.raw;G.raw=function(p,n,c,a,m){var x=this.tex;if(x===7&&this.open)this.tex=0;raw.call(this,p,n,c,a,m);this.tex=x};
  G.box=thin(G.box,function(a,k){return a[4]*k<.085||Math.max(a[3],a[5])*k<.09});G.cyl=thin(G.cyl,function(a,k){return a[3]*k<.085||a[5]*k<.085})}
 function lights(t){var iron=[52,54,62],tx=G.tex,n=0;G.lit=t.v;G.m=0;G.tex=0;
  ways(t).forEach(function(P){var L=[0],i,s;for(i=1;i<P.length;i++)L.push(L[i-1]+Math.hypot(P[i][0]-P[i-1][0],P[i][1]-P[i-1][1]));var len=L[L.length-1],c=Math.max(1,Math.round(len/.86));
   for(s=0;s<c;s++){var d=(s+.5)*len/c;for(i=1;i<P.length-1&&L[i]<d;)i++;var a=P[i-1],b=P[i],u=(d-L[i-1])/(L[i]-L[i-1]||1),l=Math.hypot(b[0]-a[0],b[1]-a[1])||1,e=n++%2?1:-1,q=samp(near(lerp(a[0],b[0],u),lerp(a[1],b[1],u))||t,lerp(a[0],b[0],u),lerp(a[1],b[1],u),true),span=q.rv<.13,k=e*(span?.1:.15),nx=-(b[1]-a[1])/l,nz=(b[0]-a[0])/l,x=lerp(a[0],b[0],u)+nx*k,z=lerp(a[1],b[1],u)+nz*k,g=samp(near(x,z)||t,x,z,true);
    if(!span&&(g.h<-.02||g.rv<.05||off(t,x,z)<.11)||st.busy[t.k]&&Math.hypot(x-t.x,z-t.z-.12)<.24)continue;
    var h=span?Math.max(q.h+.02,.03+.042*(1-ss(-.07,.16,q.rv))):g.h;/* on a bridge they stand on its rail */
    G.at(x,h,z,Math.atan2(nx*e,nz*e),1);/* its arm reaches over the road */
    if(!far){G.cyl(0,-.03,0,.011,.008,.05,6,iron);G.cyl(0,.0,0,.0065,.005,.2,5,iron);G.box(0,.196,-.026,.007,.007,.06,iron);G.cyl(0,.178,-.05,.017,.004,.016,5,iron);G.m=4;G.box(0,.152,-.05,.018,.026,.018,[255,214,140]);G.m=0}
    G.flame(0,.16,-.05,1)}});G.tex=tx}

 /* a trade route over water: a line of pale dashes on the surface, from edge to edge */
 function lane(t){var c=[236,244,246],w=far?.03:.019,step=.2,d=.1;G.lit=Math.max(t.v,.6);G.m=0;var tx=G.tex;G.tex=0;
  ways(t).forEach(function(P){var L=[0],i,s;for(i=1;i<P.length;i++)L.push(L[i-1]+Math.hypot(P[i][0]-P[i-1][0],P[i][1]-P[i-1][1]));var len=L[L.length-1],n=Math.max(1,Math.round(len/step)),g=len/n;
   function at(s){for(i=1;i<P.length-1&&L[i]<s;)i++;var u=(s-L[i-1])/(L[i]-L[i-1]||1);return[lerp(P[i-1][0],P[i][0],u),lerp(P[i-1][1],P[i][1],u)]}
   for(s=0;s<n;s++){var a=at((s+.5)*g-d/2),b=at((s+.5)*g+d/2),x=(a[0]+b[0])/2,z=(a[1]+b[1])/2;if(samp(near(x,z)||t,x,z,true).h>-.02)continue;G.at(x,-.044,z,Math.atan2(-(b[1]-a[1]),b[0]-a[0]),1);G.quad([-d/2,0,w],[d/2,0,w],[d/2,0,-w],[-d/2,0,-w],c)}});G.tex=tx}

 /* ---------- what stands on each tile you know ---------- */
 /* stone and roofs in other colours: any shade of a building's own roof or wall colour becomes the same shade of the new one */
 function dyes(R){return function(c){for(var i=0;i<R.length;i++){var f=R[i][0],k=(c[0]+c[1]+c[2])/(f[0]+f[1]+f[2]);if(k>.3&&k<1.35&&Math.abs(c[0]-f[0]*k)<3&&Math.abs(c[1]-f[1]*k)<3&&Math.abs(c[2]-f[2]*k)<3){var o=R[i][1];return[o[0]*k,o[1]*k,o[2]*k]}}return c}}
 /* roof colours, then wall colours, that may change */
 var OWN={library:[[[84,120,150]],[[238,234,224],[232,224,206]]],museum:[[[178,92,66]],[[232,222,200],[226,214,190]]],archive:[[[128,92,66]],[[210,192,156]]],hall_of_records:[[[92,108,132]],[[224,214,192]]],monument:[[],[[222,212,190],[214,204,184]]],
   granary:[[[196,154,84],[208,168,96],[186,142,76],[202,164,92]],[]],market:[[[176,92,62]],[]],workshop:[[[190,92,56],[86,92,106]],[[226,212,184],[172,164,152]]],aqueduct:[[],[[212,198,168]]],bank:[[[84,128,116]],[[228,222,208]]],stock_exchange:[[[78,92,120]],[[236,228,210]]],mint:[[[92,108,132]],[[226,214,190]]],
   observatory:[[[104,146,150],[92,112,138]],[[232,224,206]]],walls:[[[150,84,62]],[[196,188,172]]],watchtower:[[[196,90,58],[206,96,60],[186,90,60]],[[214,202,178]]],survey_office:[[[104,120,140]],[[232,226,212]]],consulate:[[[104,126,146]],[[238,232,218]]],amphitheater:[[],[[214,198,164]]],opera_house:[[[86,146,130]],[[238,224,200]]],royal_gallery:[[[150,62,54]],[[238,226,200]]],healing_temple:[[[196,92,66]],[]]},
  ROOFS=[[178,84,56],[84,104,136],[92,142,122],[116,82,64],[82,86,100],[150,66,54]],THATCH=[[196,154,84],[176,136,78],[156,104,66],[178,84,56]],WALLS=[[236,228,210],[224,192,142],[186,112,84],[202,196,186],[232,206,164]];
 /* the same on every computer: it all comes from where the tile is and what stands there */
 function own(t,id,most){/* how this tile's building stands and looks */var q=rng(id+t.col*7+"own"+t.row*13+"x"+t.k+t.k),n;for(n=0;n<9;n++)q();n=Math.floor(q()*4),a=[-.62,-.3,.3,.62][n]*(most||1);V={a:a,c:Math.cos(a),s:Math.sin(a),m:q()<.5?-1:1,yard:Math.floor(q()*4),alt:q()<.5};
  var o=OWN[id];if(o&&q()<.75){var w=WALLS[Math.floor(q()*(id==="walls"||id==="amphitheater"||id==="aqueduct"?2:5))],f=id==="granary"?THATCH[Math.floor(q()*4)]:ROOFS[Math.floor(q()*6)];V.dye=dyes(o[0].map(function(c){return[c,f]}).concat(o[1].map(function(c){return[c,w]})))}}
 function dress(t){V=null;var k=t.k,T=t.t,s=st,r=rng("t"+k),i,q=T.terrain,live=t.v,a,d;
  function sc(n,f,rad){for(var i=0;i<n;i++){a=r()*6.28;d=Math.sqrt(r())*(rad||.86);f(Math.cos(a)*d,Math.sin(a)*d)}}
  /* trees keep clear of a unit standing here and of the road */
  if(s.lamps){G.open=t.sea||t.w||t.b&&/^(amphitheater|walls|monument|aqueduct|station)$/.test(t.b.id)?1:0;if(t.w&&!t.sea&&t.w.done)[[-.5,.5],[.5,.5],[0,.72]].forEach(function(p){put(t,p[0],p[1],0,1);G.flame(0,.10,0,.9)})}
  var way=s.roads[k],lab=s.stations&&s.stations[k]&&!t.sea&&!t.u&&!t.top&&!t.nat&&!t.vol?live&&T.improvement?2:1:0;
  var field=T.resource&&!t.sea&&!(live&&T.improvement);/* a resource in the open: trees stand behind or beside it, grass stays out */
  function tree(t,x,z,g,r,kind){if(field){var fz=z-.1,fd=Math.hypot(x,fz)||.01,fr=.6;if(fd<fr){x=x/fd*(fr+fd*.2);z=.1+fz/fd*(fr+fd*.2);}if(z>.1&&Math.abs(x)<.62){z=-.52-.3*Math.min(1,z);x*=.8}}if(s.busy[k]&&Math.hypot(x,z-.12)<.5)return;if(lab&&(lab===1?Math.hypot(x-.02,z+.3)<.36:Math.hypot(x-.6,z+.48)<.24))return;if(way&&off(t,t.x+x,t.z+z)<.2||offwall(t,t.x+x,t.z+z)<.17)return;D.tree(t,x,z,g,r,kind)}
  function boulder(t,x,z,g,r,c){if(!(way&&off(t,t.x+x,t.z+z)<.24))rock(t,x,z,g,r,c)}
  function clear(x,z){return!(field&&Math.hypot(x,z-.1)<.5)&&!(s.busy[k]&&Math.hypot(x,z-.12)<.3)&&!(way&&off(t,t.x+x,t.z+z)<.115)&&!wet(t,x,z)&&!(t.be&&out.be>.3)}
  /* small things that only a close view shows: their own source of chance, so the plain build can skip them */
  var few=D.seq(r());
  function small(n,rad,f,big){if(far)return;var from=G.n;for(var i=0;i<n;i++){var a=few()*6.28,d=Math.sqrt(few())*rad,x=Math.cos(a)*d,z=Math.sin(a)*d;if(clear(x,z)){put(t,x,z,few()*6,1);f(x,z)}}if(!big)sma.take(G,from)}
  function grass(n,c,h,w){if(far){sc(n,function(x,z){if(!(field&&Math.hypot(x,z-.1)<.44)&&!wet(t,x,z)){put(t,x,z,r()*3,1);G.cyl(0,-.01,0,w||.03,0,h||.07,4,c)}});return}
   for(var i=0;i<n;i++){r();r();r()}small(n*2.2,.92,function(x,z){D.tuft(1.15,(h||.07)*(.75+few()*.6),shade(mixc(c,t.col3,.35),.9+few()*.25),few)})}
  function shrubs(n,rad,size,cs){small(n,rad,function(){D.bush(0,.012,0,size*(.7+few()*.6),shade(cs[Math.floor(few()*cs.length)],.9+few()*.2),few)},size>.03)}
  function stones(n,c){small(n,.92,function(){G.m=2;G.blob(0,.002,0,.014+few()*.022,.7,shade(c,.88+few()*.24),few,.28);G.m=0})}
  function flowers(n,cs){if(far)return;var from=G.n;for(var j=0;j<n;j++){var a=few()*6.28,d=Math.sqrt(few())*.75,cx=Math.cos(a)*d,cz=Math.sin(a)*d,c=cs[Math.floor(few()*cs.length)];for(var i=0;i<9;i++){var x=cx+(few()-.5)*.3,z=cz+(few()-.5)*.24;if(clear(x,z)){put(t,x,z,few()*6,1);D.flower(c,few)}}}sma.take(G,from)}
  if(s.roads[k]){if(!t.sea){road(t);if(st.lamps)lights(t)}else if(!(live&&T.improvement==='polder'))lane(t)}
  if(wl(t)===1)greatwall(t);
  if(t.nw&&D.NAT[t.nw.g.id]){G.tex=8;var w=t.nw,g=w.g,ph=function(x,z){return H(g.x+x,g.z+z)},pp=function(x,z,rot,kk,dy){var h=dy!==undefined?dy+.12:ph(x,z)-.01;pp.y=h;G.lit=w.v;G.m=0;G.at(g.x+x,h,g.z+z,rot,kk)};pp.h=ph;D.NAT[g.id](pp,g);G.m=0;G.tex=0}
  G.tex=t.c||t.w||t.b||live&&(s.villages[k]||T.improvement)?7:0;/* what's built has the look of its stone, brick, timber and tiles */
  if(t.c){D.city(t,hex(s.color(t.c.uid)),{pop:t.c.pop||1,land:t.c.land,cap:t.c.cap,river:st.river.sides&&t.rk})}
  else if(t.w||t.b){var e=t.w||t.b,sp=!t.w&&e.sp&&D.B[e.sp];if(t.b)own(t,t.b.id);if(sp){V.a=V.s=0;V.c=V.m=1;V.alt=false;V.dye=null;e={id:e.sp,uid:e.uid,done:e.done,step:e.step}}/* a country's own building stands as it was drawn */if(t.top){V=V||{a:0,c:1,s:0,m:1,yard:0};V.c*=.62;V.s*=.62;V.k=.62}var oc=hex(s.color(e.uid)),set=t.w?D.WON:D.B;var two=V&&V.alt&&D.B2[e.id],md=two||set[e.id]||set.other||D.B.other;if(!e.done)D.rise(t,r,oc,md,((e.step===undefined?2:e.step)+.5)/5,!two&&e.id==="market");else{G.dye=V&&V.dye||null;md(t,r,oc);G.dye=null}G.m=0;if(V&&!t.top&&e.done&&e.id!=='monument'&&e.id!=='healing_temple')yard(t,r);
   var mono=e.id==="monument",hall=e.id==="healing_temple";if(t.top){V=null;sc(9,function(x,z){if(Math.hypot(x,z)>.6&&samp(t,t.x+x,t.z+z,true).h<.42)tree(t,x,z,.8,r,"pine")},.95)}else{if(t.op)sc(t.op.trees,function(x,z){if(Math.hypot(x,z)>.7)tree(t,x,z,.9,r,t.op.kind)},.92);else D.houses(t,r,t.w||hall?7:mono?17:V?[13,8,10,9][V.yard]:13,t.w||hall?[.74,.93]:[mono?.36:.57,.9],s.land(e.uid),0,0,V&&V.yard===2?.56:.44);sc(t.op?0:t.w?6:4,function(x,z){if(Math.hypot(x,z)>(t.w?.74:.62)&&!(z>.1&&Math.abs(x)<.48))tree(t,x,z,.75,r,t.w?"olive":"round")})}
   if(s.damaged[k]||(live&&s.pillaged[k]))ruin(t,r);V=null}
  else if(t.nat){}
  else if(t.vol){volcano(t,r)}
  else if(live&&s.villages[k]){[[-.22,-.1],[.2,-.16],[.02,.24],[-.32,.28],[.36,.22]].forEach(function(p){put(t,p[0],p[1],0,1.1);G.cyl(0,-.02,0,.09,.09,.09,9,[206,176,130]);G.cyl(0,.07,0,.13,0,.13,9,[190,136,74]);G.box(0,-.0,.088,.04,.06,.01,[84,58,40])});put(t,-.03,.02,0,1);D.flame(0,0,0,.9);sc(5,function(x,z){if(Math.hypot(x,z)>.6)tree(t,x,z,.8,r,"round")})}
  else if(live&&T.improvement&&D.IMP[T.improvement]){var im=T.improvement;own(t,im,im==='mine'?.35:T.resource?.5:im==='farm'||im==='fishing'||im==='heritage'?1.5:1);if(im==='terrace'||im==='polder'){V.a=V.s=0;V.c=V.m=1}var rs=im!=='mine'&&T.resource,P=rs&&!t.sea&&D.PLOT[im]?D.PLOT[im][V.alt&&!(im==='camp'&&T.upgraded)?1:0]:null;if(P)settle(t,P);else if(rs){V.a=V.s=0;V.c=V.m=1}D.plotted(P);(V.alt&&D.I2[im]||D.IMP[im])(t,r,T.upgraded,rs);D.plotted(null);G.m=0;if(P)stock(t,r,rs,P);else if(rs==='fish'&&im==='fishing')netted(t);G.m=0;if(s.pillaged[k])ruin(t,r)}
  else if(T.volcanic_soil&&s.scorched[k])scorch(t,r);
  else if(t.lm&&!T.resource&&!s.busy[k]&&!way&&t.lm!=="wreck"&&!s.forts[k]&&!s.outposts[k]){landmark(t)}
  else if(!t.sea){var f=s.busy[k]?.5:1;
   if(q==="forest")sc(live&&T.chopped?6:Math.round(30*f),function(x,z){var g=1.08+r()*.52,v=r(),wd=t.wood;tree(t,x,z,wd==="jungle"?g*1.06:g,r,wd==="snow"?"snowpine":wd==="pine"?(v<.8?"pine":"birch"):wd==="birch"?(v<.7?"birch":v<.85?"autumn":"pine"):wd==="autumn"?(v<.62?"autumn":v<.84?"round":"pine"):wd==="jungle"?(v<.7?"jungle":v<.86?"palm":"round"):v<.22?"pine":"round")},.94),shrubs(9,.95,.04,t.wood==="jungle"?[[44,104,42],[70,128,46],[36,86,40]]:t.wood==="autumn"?[[150,96,44],[128,122,52],[92,118,50]]:[[70,112,44],[92,132,54],[58,98,46]]),small(14,.95,function(){D.tuft(1.6,.07,[84,128,48],few,7)}),small(2,.8,function(){D.bar([-.09,.012,0],[.09,.018,0],.014,[104,80,60])});
   else if(q==="grassland"){var n=r()<.45?9:4,cx=(r()-.5)*.7,cz=(r()-.5)*.7;for(i=0;i<n;i++)tree(t,cx+(r()-.5)*.55,cz+(r()-.5)*.55,.75+r()*.45,r,"round");for(i=0;i<6;i++){var fx=cx-.4+(r()-.5)*.5,fz=-cz+(r()-.5)*.5;if(Math.hypot(fx,fz)<.8&&!wet(t,fx,fz)){put(t,fx,fz,0,1);if(far)G.cyl(0,0,0,.018,.01,.03,4,[[240,236,220],[236,196,84],[214,110,120]][T.col%3])}}grass(22,[112,150,58],.055,.032);shrubs(3,.85,.035,[[92,136,54],[110,146,60]]);flowers(2,[[[244,240,226],[238,200,84],[218,112,130]][T.col%3],[[150,120,206],[244,240,226],[238,200,84]][T.row%3]]);stones(4,[158,152,140])}
   else if(q==="plains"){sc(3,function(x,z){if(r()<.5)tree(t,x,z,.8,r,"olive")});grass(34,[196,178,84],.075);shrubs(2,.85,.03,[[136,142,66],[158,150,76]]);flowers(1,[[232,120,72],[238,204,96]]);stones(5,[168,156,130])}
   else if(q==="savanna"){sc(5,function(x,z){tree(t,x,z,1.1,r,"acacia")});grass(38,[200,168,78],.095);shrubs(3,.85,.034,[[132,134,62],[150,136,66]]);small(3,.85,function(){if(few()<.5)D.tree(t,few()*.1,few()*.1,.9,few,'dead')});if(few()<.4)small(1,.6,function(){G.m=2;G.cyl(0,-.02,0,.04,.022,.09,7,[164,104,66]);G.cyl(.028,-.02,.012,.024,.01,.055,6,[172,112,72]);G.m=0});stones(4,[176,146,104])}
   else if(q==="desert"){sc(3,function(x,z){if(r()<.7)tree(t,x,z,1,r,r()<.4?"palm":"cactus")});sc(2,function(x,z){boulder(t,x,z,.6,r,[200,164,110])});stones(12,[196,164,116]);shrubs(3,.85,.022,[[150,142,84],[132,136,86]]);small(4,.85,function(x,z){D.tree(t,x,z,.8,few,'dead')});small(7,.88,function(){D.tuft(1,.055,[190,168,98],few,5)})}
   else if(q==="badlands"){sc(4,function(x,z){var bd=Math.hypot(x,z)||.01;if(field){/* clear of the resource, and never in front of it */x=x/bd*.68;z=z/bd*.68;if(z>-.1&&Math.abs(x)<.6)z=-.6}else if(bd>.62||s.busy[k])return;if(way&&off(t,t.x+x,t.z+z)<.3)return;put(t,x,z,r()*3,1);var h=.2+r()*.3,w=.16+r()*.09;D.mesa(h,w,D.seq(r()))});sc(4,function(x,z){boulder(t,x,z,.5,r,[184,108,70])});stones(14,[186,112,74]);shrubs(3,.88,.024,[[136,132,78],[150,138,84]]);small(3,.88,function(x,z){D.tree(t,x,z,.8,few,'dead')})}
   else if(q==="tundra"){sc(5,function(x,z){tree(t,x,z,.72+r()*.3,r,"snowpine")});sc(2,function(x,z){boulder(t,x,z,.7,r)});stones(8,[150,146,138]);shrubs(6,.9,.024,[[142,84,58],[156,120,66],[104,116,68]]);small(18,.92,function(){D.tuft(1,.05,[150,148,92],few,5)})}
   else if(q==="marsh"){if(far)sc(20,function(x,z){put(t,x,z,r()*3,1);G.cyl(0,-.03,0,.02,0,.16,4,[122,146,70])});else{for(i=0;i<60;i++)r();var from=G.n;
     for(i=0;i<95;i++){/* cattails by the pools, lily pads on them */var ra=few()*6.28,rd0=Math.sqrt(few())*.93,rx=Math.cos(ra)*rd0,rz=Math.sin(ra)*rd0,qh=H(t.x+rx,t.z+rz);if(s.busy[k]&&Math.hypot(rx,rz)<.35)continue;
      if(qh<-.075){if(i%2){G.lit=t.v;G.at(t.x+rx,-.05,t.z+rz,few()*6,1);var pr=.018+few()*.014;G.cyl(0,0,0,pr,pr,.003,7,[96,146,66],.4,1,1,[118,164,78]);if(few()<.3)G.cyl(0,.003,0,.004,.012,.012,5,[244,214,226])}}
      else if(qh<.0){put(t,rx,rz,few()*6,1);D.tuft(1.1,.17,[126,150,70],few,5);if(few()<.6){G.cyl(.004,0,0,.003,.003,.15,3,[120,140,70]);G.cyl(.004,.13,0,.008,.008,.035,5,[112,70,42])}}
      else if(i%2){put(t,rx,rz,few()*6,1);D.tuft(1.2,.075,[116,144,62],few,6)}}sma.take(G,from)}
    sc(3,function(x,z){tree(t,x,z,.8,r,"round")});shrubs(4,.9,.035,[[86,124,58],[108,138,66]])}
   else if(q==="hills"){sc(7,function(x,z){tree(t,x,z,.8+r()*.3,r,"round")});sc(1,function(x,z){boulder(t,x,z,.6,r)});grass(22,[122,156,62],.06);shrubs(6,.9,.036,[[96,130,56],[122,142,64]]);stones(8,[160,152,138]);flowers(1,[[244,240,226],[238,200,84]])}
   else if(q==="highland"){t.n.forEach(function(n,i){if(!n||!n.ko||n.hl||n.sea||n.t.terrain==="mountain"||r()<.5)return;var c=Math.atan2(n.z-t.z,n.x-t.x)+(r()-.5)*.6,m=1+Math.floor(r()*3);if(Math.abs(n.x-t.x)>4)return;for(var j=0;j<m;j++){var ra=c+(j-(m-1)/2)*.24,rd0=.66+r()*.16;boulder(t,Math.cos(ra)*rd0,Math.sin(ra)*rd0,.6+r()*.7,r,shade([150,143,130],.9+r()*.2))}});if(T.resource!=="sheep")sc(6,function(x,z){boulder(t,x,z,.7+r()*.6,r)});sc(2,function(x,z){tree(t,x,z,.7,r,"pine")});grass(18,[168,148,92],.055);stones(16,[168,162,152]);shrubs(12,.9,.03,[[126,94,110],[112,86,98],[140,122,76]])}
   else if(q==="mountain")sc(6,function(x,z){if(Math.hypot(x,z)>.62&&H(t.x+x,t.z+z)<.55)tree(t,x,z,.8,r,"pine")},.95),small(16,.98,function(x,z){if(H(t.x+x,t.z+z)<.5){G.m=2;G.blob(0,.004,0,.02+few()*.035,.8,shade([140,134,128],.88+few()*.24),few,.28);G.m=0}});
   if(T.floodplain&&!far&&q!=="marsh"){var ff=G.n;/* reeds along the water of a floodplain */for(i=0;i<150;i++){var fa=few()*6.28,fd=Math.sqrt(few())*.95,fx=Math.cos(fa)*fd,fz=Math.sin(fa)*fd,fs=samp(near(t.x+fx,t.z+fz)||t,t.x+fx,t.z+fz,true);if(fs.rv>.42||fs.rv<.1||fs.h<-.06||(s.busy[k]&&fd<.35))continue;put(t,fx,fz,few()*6,1);D.tuft(1.1,.15+few()*.05,[122,150,66],few,5);if(few()<.5){G.cyl(.004,0,0,.003,.003,.16,3,[120,140,70]);G.cyl(.004,.14,0,.009,.009,.04,5,[112,70,42])}}sma.take(G,ff)}
   if(t.be&&t.warm&&!s.busy[k])sc(9,function(x,z){if(out.be>-1&&!wet(t,x,z)&&out.be>.25&&r()<.6)tree(t,x,z,.95,r,"palm")},.95);
   if(t.fa&&!s.busy[k])t.fa.forEach(function(f,i){cascade(t,f,i)});
   if(live&&T.chopped)sc(9,function(x,z){if(!wet(t,x,z)){put(t,x,z,0,1);G.cyl(0,-.01,0,.032,.028,.045,6,[104,74,50],0,1,1,[206,166,112])}});
   if(live&&s.pillaged[k])ruin(t,r)}
  else if(!T.resource&&!s.busy[k])seaside(t);
  G.tex=0;
  if(lab)D.station(t,r,lab===2);G.m=0;
  if(T.volcanic_soil&&!s.scorched[k]&&s.fertile[k]&&!t.u&&!t.sea)grass(16,[96,178,72],.09,.035);
  if(T.ash_ring&&s.ashfall[k]&&!t.sea)sc(9,function(x,z){if(!wet(t,x,z)){put(t,x,z,r()*3,1);G.blob(0,-.01,0,.09,.26,[150,148,148],r,.2)}});
  if(!V||T.improvement==='mine'){if(!t.u&&!t.nat)resource(t,r)}else if(t.sea&&T.resource&&!(T.resource==='fish'&&T.improvement==='fishing')){V=null;resource(t,r)}V=null;
  if(s.forts[k]&&!t.c)D.wall(t,hex(s.color(s.forts[k])),.9,true);
  if(s.outposts[k]){put(t,-.05,.1,0,1.5);D.banner(hex(s.color(s.outposts[k])),1.2)}}

 /* one of the few odd things to come across: a stone arch, a giant tree, standing stones */
 function landmark(t){var q=D.seq(rng("lm"+t.k)()),y=t.t.terrain,i;put(t,0,-.06,t.lm==="arch"?.35:0,1.25);if(t.lm==="arch")D.LAND.arch(y==="badlands"?[196,112,70]:[206,160,106],q);else D.LAND[t.lm](q);G.m=0;if(far)return;
  var from=G.n;for(i=0;i<70;i++){var a=q()*6.28,d=.3+q()*.6,x=Math.cos(a)*d,z=Math.sin(a)*d;if(wet(t,x,z))continue;put(t,x,z,q()*6,1);if(t.lm==="tree"&&i%7===0)D.flower([[244,240,226],[238,200,84],[218,112,130]][i%3],q);else D.tuft(1.15,.06,y==="desert"?[190,168,98]:y==="badlands"?[150,138,84]:y==="highland"?[150,158,84]:[112,150,58],q,5)}sma.take(G,from);
  for(i=0;i<4;i++){var b=q()*6.28;rock(t,Math.cos(b)*.62,Math.sin(b)*.62,.4,q,y==="desert"?[200,164,110]:y==="badlands"?[184,108,70]:undefined)}}
 /* open water: coral on the shelves, pillars of rock off the cliffs, ice toward the poles, a wreck */
 function seaside(t){var q=D.seq(rng("sea"+t.k)()),i,a,d,x,z,T=t.t.terrain;G.m=0;G.tex=0;
  function free(x,z,y){return samp(t,t.x+x,t.z+z,true).h<(y===undefined?-.1:y)&&t.r.length===0}
  if(t.lm==="wreck"){var L=t.n.filter(function(n){return n&&n.ko&&!n.sea})[0]||t,ex=(L.x-t.x)*.2,ez=(L.z-t.z)*.2;G.lit=t.v;G.at(t.x+ex,-.05,t.z+ez,.5,1.55);D.LAND.wreck();return}
  if(t.cold){var ni=Math.round(5*ss(.84,1.05,t.lat)*(.4+1.2*vn(t.x*.5,t.z*.5)));for(i=0;i<ni;i++){a=q()*6.28;d=Math.sqrt(q())*.8;x=Math.cos(a)*d;z=Math.sin(a)*d;var fw=.07+q()*.13,tall=q()<.07;if(!free(x,z,-.12))continue;G.lit=t.v;G.at(t.x+x,-.05,t.z+z,q()*6,1);D.floe(tall?.13:fw,tall?.16:.014,q)}return}
  if(t.rf&&!t.mb){var S=t.sb[0],rs=S[2]/.62;for(i=0;i<Math.round((far?6:18)*rs*rs);i++){a=q()*6.28;d=Math.sqrt(q())*.5*rs;var u=Math.cos(a)*d,w=Math.sin(a)*d*.55,ca=S[4],sa=S[5];x=S[0]+u*ca-w*sa;z=S[1]+u*sa+w*ca;var kd=Math.floor(q()*3),kk=1+q()*.8;G.lit=t.v;G.at(x,-.066,z,q()*6,kk);if(samp(near(x,z)||t,x,z,true).h<-.055)D.coral(q,kd)}}
  var C=t.n.filter(function(n){return n&&n.cf});if(C.length&&q()<.75){var c=C[Math.floor(q()*C.length)],dx=(c.x-t.x)/Q3,dz=(c.z-t.z)/Q3,n=1+Math.floor(q()*3);for(i=0;i<n;i++){var e=.3-i*.2+q()*.08,o=(q()-.5)*.6;x=dx*e*1.5-dz*o;z=dz*e*1.5+dx*o;if(!free(x,z,-.12))continue;G.lit=t.v;G.at(t.x+x,-.055,t.z+z,q()*6,1);D.stack(.34-i*.09+q()*.08,.095-i*.02+q()*.02,q,[158,146,128]);G.at(t.x+x,-.052,t.z+z,q()*6,1);G.ring(0,0,0,.09,.125,.004,9,[232,242,242])}}}
 /* white water coming down to where a river begins: it follows the slope in steps */
 function cascade(t,f,I){var dx=t.x-f[0],dz=t.z-f[1],l=Math.hypot(dx,dz)||1,P=[],i,n=far?7:18,q=D.seq(rng("fa"+I+t.k)()),len=Math.min(l,.95),top=0;dx/=l;dz/=l;
  for(i=0;i<=n;i++){var s=len*i/n,b=Math.sin(i*.7)*.03*Math.min(1,i/3),x=f[0]+dx*s-dz*b,z=f[1]+dz*s+dx*b,h=samp(near(x,z)||t,x,z,true).h;if(i>2&&h<top-.05)break;top=Math.max(top,h);P.push([x,Math.max(-.05,top)+.022,z]);if(h>(f[3]>1?.85:.4))break}
  if(P.length<4||top<.16)return;G.at(0,0,0,0,1);G.lit=t.v;G.m=0;G.tex=0;function W1(i){return f[2]*(1.05-.45*i/(P.length-1))}
  function strip(o,w,c0,c1,up){for(var i=0;i<P.length-1;i++){var a=P[i],b=P[i+1],wa=W1(i)*w,wb=W1(i+1)*w,oa=W1(i)*o,ob=W1(i+1)*o;D.sheet([a[0]-dz*(oa-wa),a[1]+up,a[2]+dx*(oa-wa)],[a[0]-dz*(oa+wa),a[1]+up,a[2]+dx*(oa+wa)],[b[0]-dz*(ob+wb),b[1]+up,b[2]+dx*(ob+wb)],[b[0]-dz*(ob-wb),b[1]+up,b[2]+dx*(ob-wb)],c1,c0)}}
  strip(0,1.15,[232,243,248],[214,232,241],0);if(far)return;strip(-.45,.16,[180,214,230],[196,224,236],.007);strip(.4,.14,[180,214,230],[196,224,236],.007);
  for(i=0;i<8;i++)G.blob(f[0]+(q()-.5)*.13+dx*.03,-.035+q()*.03,f[1]+(q()-.5)*.13+dz*.03,.026+q()*.022,.7,[244,250,252],q,.12);
  for(i=2;i<P.length;i+=2)[-1,1].forEach(function(k){if(q()<.3)return;var w=W1(i)*1.5+.02;G.m=2;G.blob(P[i][0]-dz*k*w,P[i][1]-.02,P[i][2]+dx*k*w,.03+q()*.025,.8,shade([134,128,120],.85+q()*.25),q,.25);G.m=0})}
 /* turn an improvement so its resource's plot lies on dry ground off the road, if any way round does */
 function settle(t,P){var V0=V,best=null,bw=99,road=st.roads[t.k];[[V0.a,V0.m],[V0.a,-V0.m],[-V0.a,V0.m],[-V0.a,-V0.m],[1.6,1],[-1.6,1]].forEach(function(o){V={a:o[0],c:Math.cos(o[0]),s:Math.sin(o[0]),m:o[1],yard:V0.yard,alt:V0.alt,dye:V0.dye};var n=0;
   [[0,0],[-.8,-.8],[.8,-.8],[-.8,.8],[.8,.8]].forEach(function(e){var x=P[0]+e[0]*P[2],z=P[1]+e[1]*P[3],p=vx(x,z);if(wet(t,x,z))n+=1;else if(road&&off(t,t.x+p[0],t.z+p[1])<.13)n+=.8});if(n<bw){bw=n;best=V}});V=best}
 var HERD=[[238,230,216],[120,78,54],[72,58,52],[176,112,70]];
 function cow(c,r){var l=shade(c,.72),i;if(far){G.box(0,.035,0,.1,.05,.05,c);G.box(.062,.06,0,.04,.04,.036,l);return}
  [[-.036,-.018],[-.032,.018],[.034,-.018],[.038,.018]].forEach(function(q){D.limb([q[0],.05,q[1]],[q[0],0,q[1]],.0095,.0075,l,5)});
  D.limb([-.045,.07,0],[.046,.072,0],.03,.031,c,8);G.blob(-.046,.071,0,.0295,1,c,r,0,1);G.blob(.046,.073,0,.0305,1,c,r,0,1);if(c[0]>200)G.blob(-.008,.084,.014,.022,.9,[84,66,58],r,.1);
  D.limb([.058,.086,0],[.088,.084,0],.018,.017,c,7);D.limb([.086,.086,0],[.112,.07,0],.0165,.0115,c,7);G.blob(.113,.069,0,.0115,.9,[222,186,166],r,0,1);
  [-1,1].forEach(function(e){D.limb([.088,.098,e*.012],[.094,.114,e*.024],.0038,.0015,[236,226,204],5);G.blob(.082,.092,e*.02,.0075,.6,l,r,0)});D.limb([-.074,.08,0],[-.082,.036,0],.0035,.005,l,5)}
 function ewe(w,r){var d=[62,54,52];[[-.028,-.014],[-.028,.014],[.028,-.014],[.028,.014]].forEach(function(q){D.limb([q[0],.04,q[1]],[q[0],0,q[1]],.0065,.0055,d,5)});
  [[0,.06,0,.034],[-.032,.062,.008,.026],[-.03,.056,-.012,.025],[.03,.062,-.01,.026],[.028,.058,.012,.025],[0,.076,0,.027],[-.02,.078,0,.021],[.022,.078,0,.021]].forEach(function(q,j){G.blob(q[0],q[1],q[2],q[3],.92,shade(w,.95+.02*(j%4)),r,.1,1)});
  G.blob(.064,.078,0,.0165,1.15,d,r,0,1);G.blob(.074,.071,0,.011,1,d,r,0,1);G.blob(.056,.092,0,.015,.75,w,r,.1,1);[-1,1].forEach(function(e){G.blob(.058,.082,e*.018,.0075,.6,d,r,0)})}
 function pelt(c){var w=[142,102,66];[-1,1].forEach(function(e){D.limb([e*.085,-.02,0],[e*.076,.215,0],.0085,.007,w,6)});[.028,.2].forEach(function(y){D.limb([-.1,y,.002],[.1,y,.002],.0065,.0065,w,6)});
  /* neck, four legs, belly and tail */var P=[[0,.192],[.024,.176],[.066,.186],[.054,.142],[.044,.11],[.062,.05],[.03,.064],[0,.034],[-.03,.064],[-.062,.05],[-.044,.11],[-.054,.142],[-.066,.186],[-.024,.176]];
  for(var j=0;j<P.length;j++){var A=P[j],B=P[(j+1)%P.length],o=[0,.115,.012],a=[A[0],A[1],.008],b=[B[0],B[1],.008];G.tri(o,b,a,shade(c,1.08),shade(c,.86),shade(c,.86));G.tri(o,a,b,shade(c,1.08),shade(c,.86),shade(c,.86))}
  [[.066,.186],[-.066,.186],[.062,.05],[-.062,.05]].forEach(function(q){D.bar([q[0],q[1],.008],[q[0]*1.24,q[1]>.1?.2:.028,.004],.002,[236,222,196])})}
 function fox(f,r){var l=[70,48,40],w=[246,240,232];[[-.034,-.013],[-.03,.013],[.03,-.013],[.034,.013]].forEach(function(q){D.limb([q[0],.05,q[1]],[q[0],0,q[1]],.0085,.006,l,6)});D.limb([-.036,.062,0],[.034,.066,0],.021,.022,f,9);G.blob(.036,.066,0,.0225,1,f,r,0,1);G.blob(-.036,.062,0,.0215,1,f,r,0,1);G.blob(.05,.06,0,.014,1,w,r,0,1);
  G.blob(.062,.09,0,.0195,.95,f,r,0,1);D.limb([.07,.087,0],[.098,.08,0],.0115,.0045,w,7);G.blob(.099,.081,0,.0055,1,[36,30,30],r,0);[-1,1].forEach(function(e){G.cyl(.054,.101,e*.011,.0075,0,.024,5,l);G.box(.075,.092,e*.0095,.004,.004,.003,[30,24,24])});
  D.limb([-.05,.066,0],[-.092,.058,.006],.01,.02,f,8);D.limb([-.092,.058,.006],[-.128,.066,.012],.02,.006,w,8)}
 function basket(r){G.cyl(0,-.01,0,.05,.068,.06,10,[186,138,82],0,1,1,[120,62,30]);for(var j=0;j<7;j++)G.blob(Math.cos(j*2.4)*.035*(j?1:0),.056+(j?0:.016),Math.sin(j*2.4)*.035,.018,1.1,j%2?[168,84,34]:[132,58,28],r,.05)}
 function sheaf(c){G.cyl(0,-.02,0,.055,.026,.08,7,c);G.cyl(0,.055,0,.03,.03,.012,7,shade(c,.7));G.cyl(0,.06,0,.026,.062,.06,7,shade(c,1.1))}
 function gem(h,w){G.cyl(0,-.02,0,w*.7,w,h*.6,6,[60,188,184]);G.cyl(0,h*.6-.02,0,w,0,h*.5,6,[140,240,230])}
 function reed(h){G.cyl(0,-.05,0,.009,.006,h,4,[142,164,78]);G.cyl(0,h-.07,0,.0155,.0145,.06,6,[122,74,42]);G.cyl(0,h-.01,0,.003,.002,.03,3,[142,164,78])}
 /* a tile's resource where people work the land: a pen, a quarry, a bed of reeds, all inside the plot kept for it */
 function stock(t,r,q,P){var X=P[0],Z=P[1],W=P[2],E=P[3],i,j,wd=[150,110,74];G.tex=7;
  function at(u,v,rot,k,y){var x=X+u*W,z=Z+v*E;if(wet(t,x,z,y))return false;put(t,x,z,rot||0,k||1);return true}
  function pen(stone){[[W,0,0],[W,0,1],[E,1,0],[E,1,1]].forEach(function(s){var n=Math.max(2,Math.round(s[0]*2/(stone?.075:.13))),g=s[0]*2/n;for(i=0;i<n;i++){var a=-1+2*(i+.5)/n,b=s[2]?1:-1;if(!s[1]&&s[2]&&Math.abs(a-.45)<(stone?.16:.2))continue;/* the way in */
    if(!at(s[1]?b:a,s[1]?a:b,s[1]?Math.PI/2:0,1))continue;if(stone)for(j=0;j<3;j++)G.box((j%2)*.02,-.02+j*.03,0,g*.98,.031,.05-j*.007,shade([172,167,156],.84+r()*.26));
    else{G.box(-g/2,-.03,0,.018,.125,.018,wd);G.box(g/2,-.03,0,.018,.125,.018,wd);G.box(0,.026,0,g,.014,.009,shade(wd,1.15));G.box(0,.064,0,g,.014,.009,shade(wd,1.15))}}})}
  function trough(){if(at(-.62,-.62,0,1.1)){G.box(0,-.02,0,.15,.05,.05,shade(wd,.86),[226,192,96])}}
  if(q==="foxglove"){for(i=0;i<(far?9:20);i++){var fa=i*2.399,fd=Math.sqrt((i+.5)/(far?9:20));if(at(Math.cos(fa)*fd*.95,Math.sin(fa)*fd*.95,r()*6,1.55))D.foxglove(.17+r()*.1,i,r)}}
  else if(q==="cattle"){pen();trough();[[-.5,.02,.25],[.1,-.42,2.95],[.62,.0,-.5],[.04,.45,.15]].forEach(function(p,i){if(at(p[0],p[1],p[2],1.5))cow(HERD[i],r)})}
  else if(q==="horses"){pen();trough();[[-.46,.1,.2,[140,88,52],.95],[.62,-.5,2.9,[196,150,98],.95],[.34,.42,.1,[74,56,50],.95]].forEach(function(p){if(at(p[0],p[1],p[2],1.25))D.horse(0,0,p[4],p[3])})}
  else if(q==="sheep"){pen(1);[[-.6,-.1,.3],[-.12,-.45,2.9],[.5,-.3,-.3],[-.2,.35,.1],[.36,.32,2.7],[.75,.2,.6]].forEach(function(p,i){if(at(p[0],p[1],p[2],i===5?1:1.35))ewe(i===3?[92,80,74]:[244,238,224],r)})}
  else if(q==="stone"){/* a small quarry: ledges cut into the rock, blocks squared off and stacked in front, one on the hoist */
   var c=[198,186,164],hi=[222,212,190];if(at(-.12,-.55,0,1)){G.m=2;G.box(0,-.1,-.03,W*1.35,.29,E*.55,shade(c,.93),hi);G.box(W*.12,-.1,E*.4,W*1.12,.19,E*.42,c,hi);G.box(-W*.3,-.1,E*.72,W*.62,.13,E*.3,shade(c,1.04),hi);
     if(!far){[-.42,-.12,.16,.5].forEach(function(u,i){G.box(u*W,-.05,-.03+E*.276,.006,.225,.003,shade(c,.62));G.box((u+.2)*W,-.05,E*.612,.006,.13,.003,shade(c,.66))});G.box(0,.1,-.03+E*.277,W*1.33,.005,.003,shade(c,.66));for(i=0;i<5;i++)G.blob((r()-.5)*W*1.2,.19,-.03+(r()-.5)*E*.4,.02+r()*.02,.7,shade(c,.9+r()*.2),r,.25)}G.m=0}
   [[-.98,-.35,.9],[.66,-.5,1.05],[-.95,.2,.55]].forEach(function(p){if(!wet(t,X+p[0]*W,Z+p[1]*E))rock(t,X+p[0]*W,Z+p[1]*E,p[2],r,shade(c,.92))});
   [[-.72,.62,0,.1],[-.4,.66,0,.3],[-.56,.64,.09,.2],[.0,.72,0,-.2],[.3,.6,0,.5]].forEach(function(p){if(at(p[0],p[1],p[3],1.15))G.box(0,p[2]-.02,0,.105,.085,.08,shade(c,1.02),hi)});
   if(at(.78,.12,0,1.15)){G.m=0;D.bar([-.07,-.03,.05],[0,.3,0],.009,wd);D.bar([.07,-.03,.05],[0,.3,0],.009,wd);D.bar([0,-.03,-.08],[0,.3,0],.009,wd);D.bar([0,.29,0],[0,.13,0],.003,[70,60,52]);G.box(0,.06,0,.07,.065,.06,c,hi)}}
  else if(q==="iron"||q==="gems"){var ore=q==="iron";[[-.55,-.2,1.25],[.12,-.45,1.5],[.6,-.05,1.15],[-.1,.35,1]].forEach(function(p){if(!wet(t,X+p[0]*W,Z+p[1]*E))rock(t,X+p[0]*W,Z+p[1]*E,p[2],r,ore?[166,84,58]:[126,120,120])});
   if(ore)[[-.3,.1],[.3,.2],[.7,.5],[-.75,.4]].forEach(function(p){if(at(p[0],p[1],r()*3,1.2))G.blob(0,.04,0,.045,.9,[120,136,156],r,.2)});
   else[[-.32,-.02,.25,.05],[-.16,.12,.15,.034],[.3,-.12,.28,.056],[.46,.12,.17,.036],[-.74,.3,.14,.032],[.84,.42,.13,.03]].forEach(function(p){if(at(p[0],p[1],r()*3,1))gem(p[2],p[3])})}
  else if(q==="wheat"){D.crops(t,X,Z-E*.16,W*2,E*1.6,0,[232,192,76],r,.1);[[-.78,.86],[-.42,.94],[.72,.88]].forEach(function(p){if(at(p[0],p[1],0,.95))sheaf([222,176,70])})}
  else if(q==="reeds"){/* a bed of reeds standing in their own water, a cut stretch in front, the bundles set up to dry */
   if(at(0,-.3,0,1,-.2)){G.oy=Math.max(G.oy,-.03);G.m=0;G.cyl(0,-.03,0,W*1.02,W*.98,.042,far?8:22,[98,120,72],0,1,E*.72/W,[104,158,164])}
   for(j=0;j<4;j++)for(i=0;i<8;i++){var u=-.8+i*.228+(j%2)*.1+(r()-.5)*.06,v=-.78+j*.3+(r()-.5)*.08;if(u*u+(v+.3)*(v+.3)/.52>.86)continue;if(far&&(i+j)%2)continue;if(at(u,v,r()*6,1.12,-.2)){G.oy=Math.max(G.oy,-.03);reed(.2+r()*.07);if(!far&&(i+j)%2)D.tuft(1,.13,[126,156,70],r,4)}}
   [[-.72,.78,0],[-.3,.92,.4],[.18,.9,0]].forEach(function(p){if(at(p[0],p[1],p[2],1,-.04))sheaf([176,172,92])});
   if(at(.7,.74,.25,1.15,-.04))for(i=0;i<3;i++){var bz=i<2?i*.055-.03:-.003,by=i<2?.012:.056;D.limb([-.1,by,bz],[.09,by,bz],.024,.02,[186,178,100],7);D.limb([.085,by,bz],[.12,by,bz],.021,.026,[128,82,48],7)}}
  else if(q==="dates"){[[-.66,-.4,.4],[.0,-.62,.5],[.62,-.34,.42]].forEach(function(p){if(at(p[0],p[1],0,1.3))D.datepalm(0,0,p[2]*.84)});[[-.34,.4,1.2],[-.04,.62,1],[.42,.5,1.2]].forEach(function(p){if(at(p[0],p[1],0,p[2]))basket(r)})}
  else if(q==="furs"){[[-.56,-.3,.2,[176,96,48]],[.06,-.5,0,[120,84,60]],[.64,-.3,-.2,[214,206,196]]].forEach(function(p){if(at(p[0],p[1],p[2],1.4))pelt(p[3])});if(at(-.1,.55,.3,1.5))fox([218,112,46],r);if(at(.6,.6,2.8,1.4))fox([196,92,40],r)}
  else if(q==="oasis"){if(at(0,.05,0,1)){G.m=0;G.oy+=.02;G.cyl(0,-.09,0,W*.84,W*.78,.105,far?8:22,[206,178,116],0,1,E*.95/W,[70,164,178])}
   [[-.86,-.5,.34],[-.3,-1,.42],[.36,-.96,.38],[.9,-.4,.36]].forEach(function(p){if(at(p[0],p[1],0,1.25))D.palm(0,0,p[2])});for(i=0;i<16;i++){var a=i*.393;if(at(Math.cos(a)*.88,.05+Math.sin(a)*1.02,r()*6,1)){if(i%5===0)D.flower([232,96,120],r);else D.tuft(1.3,.065,i%2?[104,158,66]:[134,176,78],r,5)}}}
  G.tex=0;G.m=0}
 /* a shoal inside the boats' net, or a fish in each pen */
 function netted(t){var c=[[226,104,52],[240,176,72]];if(V.alt)D.PENS.forEach(function(p,i){swim(t,p[0],p[1]+.02,i*2+.4,i===1?.8:0,c[i%2],1.05);if(i!==1)swim(t,p[0]-.02,p[1]-.07,i*2+3.2,0,c[(i+1)%2],.8)});
  else[[-.2,.24,.3,0],[.22,.3,2.7,0],[-.12,.44,-.2,0],[.24,.46,.4,0],[.04,.28,.15,.85]].forEach(function(p,i){swim(t,p[0],p[1],p[2],p[3],c[i%3===2?1:0],1.25)})}
 /* a fish: nose to +x before turning; up: leaping (nose up or down), else half out of the water */
 function swim(t,x,z,turn,up,c,k){var ca=Math.cos(up),sa=Math.sin(up),lit=[255,232,206];G.lit=t.v;G.m=0;G.at(t.x+x,up?.07:-.035,t.z+z,turn,k||1.5);
  function P(a,b,d){return[a*ca-b*sa,a*sa+b*ca,d]}var N=P(.1,0,0),B=P(-.085,0,0),T=P(.015,.042,0),U=P(.015,-.04,0),L=P(.015,0,.03),R=P(.015,0,-.03);
  G.tri(T,L,N,c);G.tri(T,B,L,c);G.tri(T,R,B,c);G.tri(T,N,R,c);G.tri(U,N,L,lit);G.tri(U,L,B,lit);G.tri(U,B,R,lit);G.tri(U,R,N,lit);
  D.sheet(P(-.07,0,0),P(-.135,-.045,.004),P(-.115,0,.004),P(-.135,.045,.004),shade(c,.85));D.sheet(P(.035,.036,0),P(-.03,.03,0),P(-.035,.066,0),P(-.0,.07,0),shade(c,.85));
  if(up){G.at(t.x+x,-.05,t.z+z,0,1.5);G.ring(0,0,0,.062,.078,.004,12,[236,248,250])}}
 /* what stands before a building: nothing much, a garden, a small square, or a walk between trees */
 function yard(t,r){var y=V.yard,i,far=G.far;if(!y)return;function at(x,z,k){if(wet(t,x,z,.02))return false;put(t,x,z,0,k||1.1);return true}
  if(y===1){[[-.56,.1],[-.6,-.22],[.58,.02],[-.4,.5],[.42,.52]].forEach(function(p){D.tree(t,p[0],p[1],.8,r,"round")});if(!far)[[-.3,.42,.2],[.3,.42,.2]].forEach(function(p){if(at(p[0],p[1]))D.hedge(0,0,p[2])})}
  else if(y===2){if(at(.36,.44,1.15))D.fountain(0,0,.085);if(!far){if(at(-.34,.46))D.lamp(0,0);if(at(.12,.52))D.lamp(0,0);if(at(-.42,.36))D.statue(0,0,.02,1.3)}}
  else for(i=0;i<6;i++)D.tree(t,(i%2?1:-1)*.29,.44+(i>>1)*.16,.44,r,"pine")}
 function resource(t,r){var i,open=!(t.v&&t.t.improvement),q=t.t.resource,mine=t.v&&t.t.improvement==="mine";/* at a mine they lie in front and to the sides, clear of the hill and the way in */
  var M=[[.26,.4],[-.63,.22],[.62,.36],[-.42,.56],[.42,.6],[-.66,.46]];
  function px(){return mine?M[i%6][0]+r()*.05:-.35+r()*.7}
  function pz(){return mine?M[i%6][1]+r()*.05:(high(t)||t.vol)&&open?.5+r()*.22:-.25+r()*.65}/* on a mountain: at its foot, not on the summit */
  function some(n,k,c){for(i=0;i<n;i++){var a=px(),b=pz();if(!mine||!wet(t,a,b,.02))rock(t,a,b,k,r,c)}}
  if(q==="foxglove"){/* a drift of tall pink spires */var fn=(open?26:14)*(far?.5:1);for(i=0;i<fn;i++){var fa=i*2.399,fd=Math.sqrt((i+.5)/fn)*.66,fx=mine?px():Math.cos(fa)*fd,fz=mine?pz():(high(t)||t.vol?.5:.06)+Math.sin(fa)*fd*(high(t)||t.vol?.4:.8);if(wet(t,fx,fz,.03))continue;put(t,fx,fz,r()*6,1.75);D.foxglove(.2+r()*.13,i,r)}}
  else if(q==="cattle"){[[-.3,.04,.3],[-.02,-.08,2.9],[.28,.1,-.2],[-.14,.28,.1],[.14,.36,2.7],[.4,.36,.5]].forEach(function(p,i){if(!wet(t,p[0],p[1])){put(t,p[0],p[1],p[2],1.55);cow(HERD[i%4],r)}});if(open)for(i=0;i<6;i++){/* a paddock fence behind them */var fx=-.5+i*.2,fz=-.42+Math.abs(i-2.5)*.03;if(wet(t,fx,fz))continue;put(t,fx,fz,0,1.2);G.box(0,-.03,0,.022,.15,.022,[132,94,62]);if(i<5){G.box(.084,.03,0,.17,.016,.012,[156,114,76]);G.box(.084,.08,0,.17,.016,.012,[156,114,76])}}}
  else if(q==="stone"){some(5,1.45,[196,190,180]);if(open)[[-.2,.16,0,.2],[.0,.22,0,.4],[-.1,.18,.095,.3]].forEach(function(p){/* cut blocks */put(t,p[0],p[1],p[3],1.3);G.box(0,p[2]-.01,0,.15,.1,.11,[214,206,190],[232,226,212])})}
  else if(q==="iron"){some(6,1.4,[166,84,58]);if(open)for(i=0;i<5;i++){/* bare metal in the ore */put(t,-.3+r()*.6,pz(),r()*3,1.4);G.blob(0,.05,0,.05,.9,[120,136,156],r,.2)}}
  else if(q==="gems")for(i=0;i<(open?7:5);i++){var gk=i%3?1.35:2;put(t,px(),mine?pz():-.3+r()*.7,r()*3,gk);G.cyl(0,-.01,0,.035,.05,.09,6,[60,188,184]);G.cyl(0,.08,0,.05,0,.08,6,[140,240,230]);G.cyl(.05,-.02,.02,.022,.03,.05,5,[60,170,180]);G.cyl(.05,.03,.02,.03,0,.05,5,[120,226,224])}
  else if(q==="wheat"&&!(t.v&&t.t.improvement)){D.crops(t,0,.1,.6,.5,.4,[232,192,76],r,.1);[[-.46,.24],[.45,.02],[.36,.42]].forEach(function(p){/* sheaves */if(wet(t,p[0],p[1]))return;put(t,p[0],p[1],0,1.5);G.cyl(0,-.02,0,.055,.026,.08,7,[222,176,70]);G.cyl(0,.06,0,.026,.062,.06,7,[240,204,98])})}
  else if(q==="reeds")for(i=0;i<26;i++){put(t,(r()-.5)*.76,.12+(r()-.5)*.6,0,1.25);G.cyl(0,-.04,0,.012,.008,.25,4,[146,168,78]);G.cyl(0,.18,0,.024,.022,.08,5,[126,76,42])}
  else if(q==="dates"){/* a grove of date palms, heavy with fruit, and baskets of dates */
   [[-.42,-.06,.44],[-.13,-.3,.52],[.2,-.16,.46],[.5,-.02,.4],[-.02,.1,.4]].forEach(function(p,i){if(!open){if(i===4)return;p=[p[0]*1.32+(i===1?-.06:0),p[1]*1.5-.12,p[2]]}if(wet(t,p[0],p[1]))return;put(t,p[0],p[1],0,1.32);var tp=D.datepalm(0,0,p[2]*.86)});
   if(open)[[-.3,.36,1],[-.16,.44,.8],[.32,.36,1]].forEach(function(p){if(wet(t,p[0],p[1]))return;put(t,p[0],p[1],0,1.35*p[2]);basket(r)})}
  else if(q==="furs"){/* pelts stretched on frames to dry, and foxes about */
   [[-.44,.02,.35,[176,96,48]],[-.08,-.14,0,[120,84,60]],[.3,-.02,-.35,[214,206,196]]].forEach(function(p,i){if(!open){if(i===1)return;p=[p[0]*1.3,p[1]-.16,p[2],p[3]]}if(wet(t,p[0],p[1]))return;put(t,p[0],p[1],p[2],1.75);pelt(p[3])});
   (open?[[-.2,.36,.4],[.24,.32,2.7]]:[[-.44,.5,.3],[.42,.52,2.8]]).forEach(function(p,i){if(wet(t,p[0],p[1]))return;put(t,p[0],p[1],p[2],1.75);fox(i?[196,92,40]:[218,112,46],r)})}
  else if(q==="sheep"){/* a flock by a dry-stone wall */
   var fl=[[-.4,.1,.3],[-.14,-.02,2.9],[.12,.14,.1],[.4,.02,-.4],[-.24,.36,-.2],[.08,.42,2.6],[.36,.34,.5],[-.56,.3,1.2]];if(!open)fl=[[-.56,.12,.3],[-.44,.36,2.8],[.56,.14,2.7],[.46,.38,-.3],[-.3,.58,.2],[.3,.6,2.9]];fl.forEach(function(p,i){if(wet(t,p[0],p[1]))return;var small=i===5;put(t,p[0],p[1],p[2],small?1.15:1.65);ewe(i===3?[92,80,74]:[244,238,224],r)});
   if(open)for(i=0;i<17;i++){var wx=-.62+i*.077,wz=-.3+Math.sin(i*.42)*.06;if(wet(t,wx,wz))continue;for(var wy=0;wy<4;wy++){put(t,wx+(wy%2)*.036,wz,r()*.3,1);G.box(0,-.02+wy*.036,0,.074-(r()*.012),.036,.06-wy*.008,shade([168,164,154],.86+r()*.26))}}}
  else if(q==="horses"){/* a small herd at grass */
   [[-.4,-.02,.25,[140,88,52],1],[-.02,.12,2.85,[196,150,98],1],[.34,-.1,-.2,[74,56,50],1],[.42,.32,2.5,[232,226,214],1],[-.3,.38,.15,[164,104,60],.68]].slice(0,open?5:0).concat(open?[]:[[-.44,.58,.2,[140,88,52],.85],[-.06,.7,2.9,[196,150,98],.85],[.26,.64,.1,[74,56,50],.85]]).forEach(function(p){if(wet(t,p[0],p[1]))return;put(t,p[0],p[1],p[2],1.42);D.horse(0,0,p[4],p[3])});
   if(open)for(i=0;i<8;i++){var hx=-.62+i*.175,hz=-.4+Math.abs(i-3.5)*.025;if(wet(t,hx,hz))continue;put(t,hx,hz,0,1.25);G.box(0,-.03,0,.024,.17,.024,[148,108,72]);if(i<7)[.04,.1].forEach(function(y){G.box(.07,y,0,.145,.016,.012,[176,134,92])})}}
  else if(q==="oasis"){/* palms, reeds and flowers round a pool */
   [[-.5,-.12,.36],[-.24,-.3,.42],[.14,-.3,.38],[.5,-.12,.42],[.56,.2,.3],[-.58,.24,.3]].forEach(function(p){if(!open)p=[p[0]*1.18,p[1]*1.3-.1,p[2]];if(wet(t,p[0],p[1]))return;put(t,p[0],p[1],0,1.25);D.palm(0,0,p[2])});
   for(i=0;i<34;i++){var oa=r()*6.28,od=.4+r()*.13,ox=Math.cos(oa)*od*1.42,oy=.12+Math.sin(oa)*od;if(wet(t,ox,oy))continue;put(t,ox,oy,r()*6,1);if(i%5===0)D.flower([232,96,120],r);else D.tuft(1.5,.07,i%2?[104,158,66]:[134,176,78],r,6)}
   for(i=0;i<9;i++){var ra=2.4+r()*1.4,rx=Math.cos(ra)*.5,rz=.12+Math.sin(ra)*.36;put(t,rx,rz,0,1.1);G.cyl(0,-.03,0,.008,.005,.16+r()*.06,4,[128,160,74])}
   if(t.v&&open){put(t,.3,.52,2.9,1.3);D.camel(0,0,1)}}
  else if(q==="pearls"){/* an oyster farm: a raft and lines of floats; open shells on the rocks */
   G.m=0;G.lit=t.v;G.at(t.x-.2,-.055,t.z-.16,.2,1.35);var pl=[178,134,88];for(i=0;i<5;i++)D.bar([-.22+i*.11,.014,-.13],[-.22+i*.11,.014,.13],.009,pl);[-.1,0,.1].forEach(function(z){D.bar([-.26,.026,z],[.26,.026,z],.0085,shade(pl,1.14))});[[-.2,-.1],[.2,-.1],[-.2,.1],[.2,.1]].forEach(function(p){G.cyl(p[0],-.02,p[1],.026,.026,.03,8,[70,112,150])});
   if(t.v){G.box(-.06,.03,.005,.13,.07,.1,[226,206,170],[196,96,72]);G.gable(-.06,.1,.005,.15,.045,.13,[176,92,64],[226,206,170])}
   for(i=0;i<14;i++){var ln=i<7?0:1,lx=.12+(i%7)*.085,lz=-.4+ln*.17;G.at(t.x+lx,-.055,t.z+lz,0,1.2);G.blob(0,.006,0,.019,1,i%7===3?[240,240,236]:[236,110,62],r,0,1)}
   [[-.34,.3,.17,.86,.35],[-.1,.42,.12,.6,-.1],[.36,.3,.19,.98,-.4]].forEach(function(p,n){G.at(t.x+p[0],-.075,t.z+p[1],p[4],1);G.blob(0,0,-.02,p[2],.5,[158,146,130],r,.18);G.blob(.09,-.01,.05,p[2]*.55,.4,[132,126,116],r,.2);G.at(t.x+p[0],-.03,t.z+p[1],p[4],1.75*p[3]);
    /* a shell: ribbed cup below, lid leaning back, a pearl between */var N=9,o=[132,112,120],m=[236,184,200];for(var j=0;j<N;j++){var a=j/N*3.1416,b=(j+1)/N*3.1416,R=.086,Rj=j%2?1.04:.97,Rk=j%2?.97:1.04,ca=-Math.cos(a)*R*Rj,cb=-Math.cos(b)*R*Rk,sa=Math.sin(a)*R*Rj,sb=Math.sin(b)*R*Rk;
     var mm=shade(m,j%2?.9:1.05),oo=shade(o,j%2?.82:1.14);var L0=[0,.02,-.03],La=[ca,.034,-.03+sa*1.05],Lb=[cb,.034,-.03+sb*1.05],Da=[ca*.94,.0,-.03+sa*.9],Db=[cb*.94,.0,-.03+sb*.9];G.tri(L0,La,Lb,mm);G.tri(L0,Lb,La,mm);G.quad(Da,Db,Lb,La,oo,shade(o,.8));
     var U0=[0,.028,-.032],Ua=[ca,.028+sa*1.02,-.04-sa*.42],Ub=[cb,.028+sb*1.02,-.04-sb*.42];G.tri(U0,Ub,Ua,mm);G.tri(U0,Ua,Ub,mm);var Ba=[Ua[0]*1.02,Ua[1],Ua[2]-.012],Bb=[Ub[0]*1.02,Ub[1],Ub[2]-.012];G.tri([0,.02,-.05],Ba,Bb,o);G.quad(Ua,Ub,Bb,Ba,shade(o,1.12))}
    G.blob(0,.048,.014,.0235,1,[255,252,246],r,0,1)})}
  else if(q==="fish"){/* a shoal by the surface, two of them leaping */
   [[-.42,-.12,.3,0],[-.2,.3,.1,0],[-.5,.28,-.2,0],[-.02,-.34,.5,0],[.5,-.22,.2,0],[-.3,.06,.25,.85],[.5,.42,-.1,-.75]].forEach(function(p,i){swim(t,p[0],p[1],p[2],p[3],i%3===2?[240,176,72]:[226,104,52])});if(!t.v)return;var S=D.sheet,c=[140,98,62];G.lit=1;G.m=0;G.at(t.x+.2,-.06,t.z+.15,.6,1.3);S([-.13,0,0],[.13,0,.05],[.16,.06,.06],[-.16,.06,.06],c);S([.13,0,0],[-.13,0,-.05],[-.16,.06,-.06],[.16,.06,-.06],c);G.cyl(0,.02,0,.007,.005,.27,4,[88,62,44]);S([.01,.07,0],[.13,.08,0],[.03,.27,0],[.01,.27,0],[244,238,222]);S([-.01,.09,0],[-.09,.1,0],[-.02,.24,0],[-.01,.24,0],[232,222,200])}}

 /* a volcano: rocks round its foot; after an eruption, a plume of ash (the lava is painted by the shader) */
 function volcano(t,r){for(var i=0;i<9;i++){var a=r()*6.28,k=.8+r()*.14;rock(t,Math.cos(a)*k,Math.sin(a)*k,.35+r()*.4,r,shade([72,64,62],.85+r()*.3))}var vi=st.volcanoes[t.k];if(!(vi&&vi.last))return;
  G.at(t.x,1.0,t.z,0,1);G.lit=t.v;for(i=0;i<(far?9:30);i++){var u=i/(far?8:29),w=.05+.24*Math.pow(u,.8),b=r()*6.28;puff(u*u*.5+Math.cos(b)*w*.62,.05+u*1.05+(r()-.5)*.07,-.05-u*.14+Math.sin(b)*w*.5,.055+(far?.17:.12)*Math.pow(u,.75)+r()*.035,u,r()*50)}}
 /* one billow of smoke, rounded and lit as one surface; near the crater the fire lights it from below */
 function puff(x,y,z,r,u,sd){var N=far?6:14,K=far?4:9,P=[],i,j,c0=mixc([70,64,65],[150,145,147],ss(0,.95,u));for(j=0;j<=K;j++){P.push([]);for(i=0;i<N;i++){var a=i*2*Math.PI/N,b=j*Math.PI/K-Math.PI/2,n=[Math.cos(a)*Math.cos(b),Math.sin(b),Math.sin(a)*Math.cos(b)],k=r*(.74+.34*vn(n[0]*2.1+sd+n[1]*1.7,n[2]*2.1+sd-n[1])+.24*vn(n[0]*4.6+sd-n[1]*3,n[2]*4.6+n[1]*3.4+sd));
    P[j].push({p:G.w([x+n[0]*k,y+n[1]*k*.92,z+n[2]*k]),n:n,c:mixc(shade(c0,.74+.3*(n[1]*.5+.5)),[232,120,58],ss(.34,0,u)*ss(.35,-.9,n[1])*.75)})}}
  for(j=0;j<K;j++)for(i=0;i<N;i++){var A=P[j][i],B=P[j][(i+1)%N],C=P[j+1][(i+1)%N],E=P[j+1][i];[A,C,B,A,E,C].forEach(function(q){G.raw(q.p,q.n,q.c,G.lit,11)})}}
 function scorch(t,r){for(var i=0;i<13;i++){var a=r()*6.28,d=Math.sqrt(r())*.85,x=Math.cos(a)*d,z=Math.sin(a)*d;if(wet(t,x,z))continue;put(t,x,z,r()*6,1);if(i%3===0){G.cyl(0,-.01,0,.028,.012,.2+r()*.12,5,[44,38,38]);D.bar([0,.12,0],[.07,.2,.02],.008,[44,38,38])}else if(i%3===1){D.glow(1);G.blob(0,0,0,.045,.4,[236,96,30],r,.2);D.glow(0)}else G.blob(0,0,0,.08,.5,[70,60,60],r,.24)}}
 function ruin(t,r){[[-.3,.3],[.34,.12],[.05,.46]].forEach(function(p,i){put(t,p[0],p[1],0,1.1);G.blob(0,0,0,.09,.5,[70,60,58],r,.26);D.flame(0,.02,0,1.6);if(i<2)D.smoke(0,.18,0,1.3,r,[96,90,92])});for(var i=0;i<6;i++)rock(t,(r()-.5)*1.1,(r()-.5)*1.1,.5,r,[84,74,70])}

 /* ---------- units: few and quick to change, so all in one block of their own ----------
    list: [{k,type,color,mine,way:[from,to]}]; way is where each is heading, or last came from. Returns where each stands. */
 var hold=new M3.Mesh(),crew={};/* on a looping map, each block's units on their own, to go where it goes */
 W.units=function(list){var spots=[],used={},mob={};hold.n=0;hold.take(G,0);/* a block may be half built in it */list.forEach(function(u){var t=by[u.k];if(!t){spots.push(null);return}var j=used[u.k]=(used[u.k]||0)+1,P=t.c?[[0,.98],[.62,.72],[-.62,.72]]:t.b||t.w||t.nat?[[0,.6],[-.5,.45],[.5,.45]]:[[0,.05],[-.45,.4],[.45,.4],[-.55,0],[.55,0],[0,-.5]];if(t.v&&t.t.improvement==="mine"){own(t,'mine',.35);P=[[.24,.46],[-.45,.5],[.55,.48]].map(function(p){return vx(p[0],p[1])});V=null}/* beside the way in, never before it */if(t.sea)P=[[0,0]];
   if(!u.mine)P=P.slice(1).concat([P[0]]);var p=P[(j-1)%P.length];if(!t.sea)for(var i=0;i<P.length;i++){var e=P[(i+j-1)%P.length];if(!wet(t,e[0],e[1],.015)){p=e;break}}
   var A=u.way&&by[u.way[0]],Z=u.way&&by[u.way[1]],from=G.n,dx=A&&Z?Z.x-A.x:0;if(lap)dx-=lap*Math.round(dx/lap);D.unit(t,u.as||u.type,hex(u.color),p[0],p[1],1,A&&Z&&A!==Z?[dx,Z.z-A.z]:null);G.m=0;if(lap){var id=(t.row/B4|0)*1e3+(t.col/B4|0);(mob[id]=mob[id]||{m:new M3.Mesh(),b:[Q3*((t.col/B4|0)*B4+2),.5,1.5*((t.row/B4|0)*B4+1.5),6]}).m.take(G,from)}spots.push([t.x+p[0],G.oy,t.z+p[1]])});
  if(lap){for(var id in crew)if(!mob[id])R.set("units",id,null);for(id in mob)R.set("units",id,mob[id].m,mob[id].b);crew=mob}else R.set("units",0,G,[W.w/2,0,W.d/2,1e4]);G.n=0;G.take(hold,0);return spots};

 /* a tile's outline lying on the land, pulled in by inset: 18 points */
 W.ring=function(o,inset){var c=o.rg||(o.rg={}),r=c[inset];if(r)return r;r=c[inset]=[];for(var i=0;i<6;i++){var a=corner(o,i),b=corner(o,(i+1)%6);for(var j=0;j<3;j++){var x=lerp(lerp(a[0],b[0],j/3),o.x,inset),z=lerp(lerp(a[1],b[1],j/3),o.z,inset);r.push([x,y(x,z,o,.03),z])}}return r};
 /* the tile under a screen point (0..1): follows the eye's line down to the land, so
    a click on a mountain's side is a click on that mountain */
 W.pick=function(u,v){var e=R.eye,d=R.ray(u,v);if(d[1]>-.02)return null;var s=(2.5-e[1])/d[1],end=-e[1]/d[1],last=null,n=60;if(s<0)s=0;for(var i=0;i<=n;i++){var k=lerp(s,end,i/n),x=e[0]+d[0]*k,h=e[1]+d[1]*k,z=e[2]+d[2]*k,t=near(x=home(x),z);if(!t)continue;last=t;var g=samp(t,x,z,true).h;if(t.u){var q=Math.hypot(x-t.x,z-t.z);g=Math.max(g,q<.5?t.w||t.c?.5:.34:.12)}if(h<=g)return by[t.k]}return last&&by[last.k]};
 W.models=D;return W};

/* runs in the worker: answers what W.help's post sends */
M3.serve=function(post){var sets=[],told=0,W=M3.World({level:{},clear:function(){},sees:function(){return true},lap:function(){return 0},
  set:function(l,id,m){if(!sets)return;if(!m||!m.n){sets.push({l:l,m:null});return}var v=/^(land|things)/.test(l)?m.volcanoLast():0,x=M3.pack(m);sets.push({l:l,m:{n:m.n,v:v,x:{v:x.v.slice(),i:x.i}}})}});
 return function(m){if(m.map){sets=null;W.setMap(m.map);return}
  if(m.st){sets=null;told++;for(var k in m.tiles){var t=W.tiles[k].t,n=m.tiles[k],i;for(i in t)if(!(i in n))delete t[i];for(i in n)t[i]=n[i]}
   var s=m.st;s.land=function(u){return m.land[u]};s.color=function(u){return m.cols[u]};s.owner=function(k){return m.own[k]||null};W.update(s);return}
  sets=[];var r=W.one(m),give=[];sets.forEach(function(q){if(q.m)give.push(q.m.x.v.buffer,q.m.x.i.buffer)});
  post({turn:m.turn,id:m.id,f:m.f,land:m.land,clo:m.clo,bor:m.bor,want:r.want,wantB:r.wantB,n:told,sets:sets},give)}};
})();
