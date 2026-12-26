/* Realm Empires -- wonders on the tilted map, modelled on real places.
   Natural wonders are part of the land: SHAPE bends and colours the ground itself
   (cliffs, dunes, terraces, a lake), and NAT stands trees, rock and water on it.
   M3.wonders(G, put, D) returns {WON, NAT, SHAPE, OPEN}; D has the shared parts from
   models3d.js. In SHAPE and NAT, x,z are from the middle of the wonder's tiles and
   g = {n, tiles:[[x,z]..], ax:[x,z], river(x,z), fall} describes those tiles. */
(function(){
var M3=window.M3;if(!M3||!M3.u)return;
var shade=M3.shade,lerp=M3.u.lerp,mixc=M3.u.mixc,rng=M3.u.rng,cos=Math.cos,sin=Math.sin,PI=Math.PI,abs=Math.abs,max=Math.max,min=Math.min,hyp=Math.hypot;
var STONE=[168,152,128],WALL=[214,204,184],DARKW=[88,62,44],WOOD=[140,98,62],GOLD=[238,190,78],SLATE=[92,108,132],WHITE=[238,234,224],
 TILE=[186,86,58],WATER=[70,156,186],INK=[44,48,58],GRANITE=[176,170,160],SNOW=[240,244,250];
M3.wonders=function(G,put,D){
 var vn=M3.u.vn,ss=M3.u.ss,hh=M3.u.hh,bar=D.bar,sheet=D.sheet,pine=D.pine,palm=D.palm,bush=D.bush,glow=D.glow,flag=D.flag,disc=D.disc,arches=D.arches,windows=D.windows,smoke=D.smoke,temple=D.temple;

 /* a rock turned on a lathe: rows of [radius, height] from the ground up; colour(row,side) */
 function lathe(x,z,rows,n,q,rough,colour,flute){var A=[],P=[],i,j;for(i=0;i<n;i++)A.push(1+(q()-.5)*2*rough);
  rows.forEach(function(e){var o=[];for(i=0;i<n;i++){var a=i*2*PI/n,r=e[0]*A[i]*(flute&&i%2?1-flute:1)*(1+(q()-.5)*rough*.5);o.push([x+cos(a)*r,e[1],z-sin(a)*r])}P.push(o)});
  for(j=0;j<P.length-1;j++)for(i=0;i<n;i++){var k=(i+1)%n,c=colour(j,i);G.quad(P[j][i],P[j][k],P[j+1][k],P[j+1][i],c,shade(c,.94))}
  var T=P[P.length-1],y=rows[rows.length-1][1];for(i=0;i<n;i++)G.tri(T[i],T[(i+1)%n],[x,y+.004,z],colour(P.length-1,i))}
 /* a smooth body along a line of rows [x,y,z,half width,half depth,pleats,slant]: lit as one rounded surface.
    side: which way "width" points; colour(u,normal,fold): u from the first row to the last, fold -1 in a pleat to 1 on it */
 function tube(rows,n,colour,side){var V=M3.v,R=rows,P=[],N=[],i,j,far=G.far;if(far){n=Math.max(5,n>>1);if(R.length>4)R=R.filter(function(e,i){return i%2===0||i===R.length-1})}
  var L=R.length;side=side||[1,0,0];
  R.forEach(function(e,j){var a=R[max(0,j-1)],b=R[min(L-1,j+1)],d=V.norm(V.sub(b,a)),q=V.norm(V.cross(side,d)),p=V.cross(d,q),o=[];
   for(i=0;i<n;i++){var t=i*2*PI/n,m=1+(far?0:(e[5]||0)*cos(i*PI/2)),x=cos(t)*e[3]*m,y=sin(t)*e[4]*m;o.push([e[0]+p[0]*x+q[0]*y,e[1]+p[1]*x+q[1]*y+(e[6]||0)*cos(t),e[2]+p[2]*x+q[2]*y])}P.push(o)});
  for(j=0;j<L;j++){N.push([]);for(i=0;i<n;i++){var u=V.sub(P[j][(i+1)%n],P[j][(i+n-1)%n]),v=V.sub(P[min(L-1,j+1)][i],P[max(0,j-1)][i]),w=V.norm(V.cross(u,v)),c=R[j],r=V.sub(P[j][i],c);if(V.dot(w,r)<0)w=[-w[0],-w[1],-w[2]];N[j].push(w)}}
  function vert(j,i){var w=N[j][i];G.raw(G.w(P[j][i]),[w[0]*G.c+w[2]*G.s,w[1],w[2]*G.c-w[0]*G.s],colour(j/(L-1),w,far?0:cos(i*PI/2)*min(1,(R[j][5]||0)*14)),G.lit)}
  var A=P[0][0],B=P[0][1],D=P[1][0],f=V.dot(V.cross(V.sub(B,A),V.sub(D,A)),N[0][0])<0;
  function tri(a,b,c){vert(a[0],a[1]);if(f){vert(c[0],c[1]);vert(b[0],b[1])}else{vert(b[0],b[1]);vert(c[0],c[1])}}
  for(j=0;j<L-1;j++)for(i=0;i<n;i++){var k=(i+1)%n;tri([j,i],[j,k],[j+1,k]);tri([j,i],[j+1,k],[j+1,i])}}
 /* a flat pool with an uneven edge: rim colour, water colour */
 function pool(x,z,y,r,h,sx,rim,c,q){var n=14,A=[],i;for(i=0;i<n;i++)A.push(r*(.88+q()*.24));function ringAt(k,yy){return A.map(function(v,i){var a=i*2*PI/n;return[x+cos(a)*v*k*sx,yy,z-sin(a)*v*k]})}
  var a=ringAt(1.1,y-h),b=ringAt(1,y),d=ringAt(.86,y),e=ringAt(.84,y-.012);
  for(i=0;i<n;i++){var k=(i+1)%n,l=rim[i%rim.length];G.quad(a[i],a[k],b[k],b[i],l,shade(l,.8));G.quad(b[i],b[k],d[k],d[i],shade(rim[0],1.08));G.tri([x,y-.012,z],e[i],e[k],shade(c,.9),c,c)}}
 function karst(x,z,r,h,q){var L=[186,180,166];lathe(x,z,[[1.02*r,-.14],[.93*r,.05*h],[1.04*r,.3*h],[.98*r,.58*h],[.82*r,.8*h],[.5*r,.95*h],[.2*r,h]],9,q,.16,function(j,i){return j>=4?shade([86,130,58],.9+hh(i,j)*.2):j===0?[112,106,98]:hh(i+x*7,j+z*5)<.3?shade([104,132,74],.92):shade(L,.84+hh(i*3,j+x*9)*.26)});
  for(var i=0;i<4;i++){var a=q()*6.28;bush(x+cos(a)*r*.5,h*(.8+q()*.1),z+sin(a)*r*.5,r*(.22+q()*.12),shade([82,128,54],.9+q()*.2),q)}}
 function pillar(x,z,r,h,q){/* a sheer sandstone column: upright faces split by dark joints, thin ledges, green on the ledges and top */
  var C=[[186,168,146],[166,148,128],[198,178,152],[150,134,116],[178,156,132]],n=8,A=[],L=[],i,j,m=7,lx=(q()-.5)*.05,lz=(q()-.5)*.04,off=(q()*5)|0;
  for(i=0;i<n;i++)A.push((.82+q()*.36)*(i%3===1?.8:1));
  for(j=0;j<=m;j++){var u=j/m,w=j===0?1.22:j===m?.8:1.02-.1*u+(j===3||j===5?.07:0),o=[];for(i=0;i<n;i++){var a=i*2*PI/n;o.push([x+lx*u+cos(a)*r*A[i]*w,j===0?-.1:h*(u+(j<m?(hh(j,off)-.5)*.05:0)),z+lz*u-sin(a)*r*A[i]*w])}L.push(o)}
  for(j=0;j<m;j++)for(i=0;i<n;i++){var k=(i+1)%n,c=shade(C[(i+off)%5],(i%3===1?.8:1)*(.95+.09*hh(j,off+1)));G.quad(L[j][i],L[j][k],L[j+1][k],L[j+1][i],c,shade(c,.93))}
  var T=L[m],tx=x+lx,tz=z+lz;for(i=0;i<n;i++)G.tri(T[i],T[(i+1)%n],[tx,h+.02,tz],[84,122,58]);
  G.blob(tx,h+.005,tz,r*.82,.45,[82,122,56],q,.2);for(i=0;i<3;i++){a=i*2.1+q();pine(tx+cos(a)*r*.42,tz+sin(a)*r*.42,.36+q()*.2,h)}
  [3,5].forEach(function(j){for(i=0;i<2;i++){var e=L[j][(off+j+i*3)%n];G.blob(x+(e[0]-x)*.95,e[1]+.01,z+(e[2]-z)*.95,r*.3,.7,[88,128,60],q,.2)}})}
 function butte(x,z,r,h,q){var C=[[202,108,66],[180,88,54],[212,122,78],[168,80,50]];lathe(x,z,[[r*1.85,-.06],[r*1.35,h*.17],[r*1.02,h*.36]],11,q,.1,function(j,i){return shade([190,98,58],.94+hh(i,j)*.14)});
  lathe(x,z,[[r*.9,h*.34],[r*.92,h*.5],[r*.86,h*.54],[r*.87,h*.78],[r*.82,h*.81],[r*.81,h]],11,q,.13,function(j,i){return j>4?[208,128,84]:shade(C[j%4],.9+hh(i*3+x,j)*.2)},.08)}
 function sequoia(x,z,k,q){var b=[158,88,56],i;G.cyl(x,-.03,z,.1*k,.065*k,.12*k,8,shade(b,.9));G.cyl(x,.09*k,z,.065*k,.03*k,.98*k,8,b);
  for(i=0;i<9;i++){var u=i/8,a=i*2.4+q(),d=(.12-.075*u)*k;G.blob(x+cos(a)*d,(.55+u*.62)*k,z+sin(a)*d,(.15-.065*u)*k,.72,shade([70,112,56],.86+q()*.3),q,.17)}G.blob(x,1.2*k,z,.07*k,1.3,[84,128,62],q,.12)}
 function at2(g,u,v){/* u along the tiles, v toward you */return[g.ax[0]*u,g.ax[1]*u+v]}
 function scatter(g,n,q,f,rad){if(g.grown){n=n*1.25|0;g.small=1}for(var i=0;i<n;i++){var t=g.tiles[i%g.tiles.length],a=q()*6.28,d=Math.sqrt(q())*(rad||.8)/(g.grown||1);f(t[0]+cos(a)*d,t[1]+sin(a)*d,i)}g.small=0}

 /* ---------- the land itself ----------
    h(g,x,z,e,o): the height there, o.h being the plain ground and e how far inside (0 edge, 1 in)
    tint(g,x,z,y,ny,e): null, or {c: colour, w: how strongly, m: material, f: 1 for sharp facets} */
 function valley(g,x,z){/* Yosemite: how much of the way up the cliff, 0 or 1 */var s=0,w=0;g.tiles.forEach(function(t){var dx=x-t[0],dz=z-t[1],d=1-(dx*dx+dz*dz)/2.3;if(d>0){d*=d;d*=d;var wob=.12*(vn(x*2.7+9,z*.6)-.5)+.03*sin(x*17);w+=d;s+=d*ss(-.10,-.19,dz+wob)}});return w?s/w:0}

 /* the big ones: the long way across their tiles, and how far out a point is (1 at the edge) */
 function fr(g){if(g.fr)return g.fr;var b=0,A=[1,0];if(g.n>3)g.tiles.forEach(function(p){g.tiles.forEach(function(q){var x=q[0]-p[0],z=q[1]-p[1],d=hyp(x,z);if(d>b+.01&&(x>.01||abs(x)<.01&&z>0)){b=d;A=[x/d,z/d]}})});return g.fr=g.n>3?{a:A,l:1.95,s:1.3}:{a:A,l:1.3,s:1.3}}
 function el(g,x,z){var f=fr(g);return hyp((x*f.a[0]+z*f.a[1])/f.l,(-x*f.a[1]+z*f.a[0])/f.s)}
 function lip(x,z){/* Iguazu: above 0 on the plateau, below it in the gorge */return Math.pow(abs(x)/.92,2)*.8-.38-z+.06*sin(x*11)+.05*sin(x*23+1)}
 function isle(g){var f=fr(g),s=f.a[0]*.9>0?-1:1;return[f.a[0]*.85*s,f.a[1]*.85*s]}
 var SHAPE={
  crater_lake:{fine:22,h:function(g,x,z,e,o){var r=el(g,x,z)+.07*(vn(x*2.6+3,z*2.6)-.5),E=ss(.34,.62,e),a=Math.atan2(z,x),R=.5*(.72+.56*vn(cos(a)*1.6+7,sin(a)*1.6))-.1*ss(.2,.9,z),y=r>.78?R*Math.pow(max(0,1-(r-.78)/.34),1.25)*(1-.22*abs(vn(a*7+30,r*2)-.5)):r>.66?lerp(.1,R,ss(.665,.775,r)):.1,w=hyp(x+.34,z+.1);if(w<.25)y=max(y,.1+.3*Math.pow(1-w/.25,.9)-(w<.05?.04:0));return lerp(o.h,y,E)},
   tint:function(g,x,z,y,ny,e){var r=el(g,x,z)+.07*(vn(x*2.6+3,z*2.6)-.5),w=hyp(x+.34,z+.1);if(w<.235)return{c:mixc([96,118,68],[132,116,94],ss(.2,.34,y)),w:1,m:2};if(r<.68&&y<.13)return{c:mixc(mixc([20,62,128],[34,86,152],vn(x*2+3,z*7)),[84,158,196],ss(.6,.67,r)),w:1,m:0};if(r<.79)return{c:mixc([186,174,154],[146,134,120],vn(x*16,z*3+y*6)),w:1,m:2,f:1};
     if(y>.4+.14*vn(x*4,z*4)&&ny>.5)return{c:SNOW,w:1,m:2};return{c:mixc([92,122,62],[146,138,102],ss(.1,.5,y)*vn(x*6,z*6)*1.5),w:ss(.4,.7,e)*.95,m:1}}},
  bora_bora:{fine:22,h:function(g,x,z,e,o){var n=vn(x*2.2+5,z*2.2),r=el(g,x,z)/1.06+.07*(n-.5),a=Math.atan2(z,x),gap=ss(.34,.44,vn(cos(a)*2.3+11,sin(a)*2.3)),k=1-abs(r-.88)/.12,y=lerp(-.27,lerp(-.15,.05,gap),ss(0,.55,k));
     var X=x+.02,Z=z+.04,i=hyp(X*.86,Z*1.05)/.56+.24*(vn(x*3,z*3+8)-.5);if(i<1.2)y=max(y,lerp(-.3,.06,ss(1.15,.92,i))+.34*ss(.95,.1,i)*(.75+.5*vn(x*6,z*6)));
     var u=(X*.8+Z*.6),v=(-X*.6+Z*.8)+.05,p=Math.pow(Math.pow(abs(u-.02)/.2,3)+Math.pow(abs(v)/.13,3),1/3)+.18*(vn(x*9,z*9)-.5),q=hyp(u+.3,v-.02)/.17;if(p<1.25)y=max(y,.3+.5*ss(1.2,.7,p)+.2*ss(.8,.1,p)*vn(x*7+2,z*7));if(q<1)y=max(y,.2+.34*ss(1,.2,q));return lerp(o.h,y,ss(.4,.62,e))},
   tint:function(g,x,z,y,ny,e){var i=hyp(x+.02,z+.04);if(y<-.09)return el(g,x,z)<.9?{c:mixc([196,244,230],[118,216,212],vn(x*3.4,z*3.4)),w:ss(.4,.6,e),m:1}:{c:[70,160,180],w:ss(.4,.7,e)*.6,m:1};if(i>.72||y<.035)return{c:[248,234,196],w:1,m:1};return ny<.5&&y>.36?{c:mixc([112,106,92],[74,104,58],vn(x*13,y*7)),w:1,m:2,f:1}:{c:mixc([58,116,50],[98,152,66],vn(x*9,z*9)),w:1,m:1}}},
  iguazu_falls:{fine:22,h:function(g,x,z,e,o){var d=lip(x,z),E=ss(.36,.6,e),top=.52+.05*vn(x*3,z*3),y=d>0?top:d>-.17?lerp(.23,top,ss(-.045,0,d)):lerp(-.24,.23,ss(-.24,-.17,d));y=lerp(y,.1+.06*vn(x*3,z*3),max(ss(.62,.95,z)*ss(.12,.4,abs(x+.1*sin(z*5))),ss(.7,1.05,abs(x)),ss(.8,1.02,el(g,x,z))));return lerp(o.h,y,E)},
   tint:function(g,x,z,y,ny,e){if(ny<.7&&y>-.2)return{c:shade(mixc([112,82,64],[84,98,58],vn(x*13,y*9)),.95),w:1,m:2,f:1};if(y<-.05)return{c:[86,128,112],w:.8,m:1};return{c:mixc([58,112,48],[88,142,58],vn(x*7,z*7)),w:ss(.4,.65,e),m:1}}},
  rainbow_mountains:{fine:26,h:function(g,x,z,e,o){var f=fr(g),u=x*f.a[0]+z*f.a[1],v=-x*f.a[1]+z*f.a[0],t=v*1.05+.3*sin(u*1.4)+.3*(vn(u*1.1+4,v*1.1)-.5)+.2,q=abs((t-Math.floor(t))*2-1),r=el(g,x,z)+.12*(vn(x*2,z*2)-.5);return o.h+ss(.36,.7,e)*ss(1.1,.62,r)*(.12+.78*Math.pow(q,.95)*(.6+.75*vn(u*1.3+9,v*.8))-.24*q*(1-abs(vn(u*4.2,v*1.1)*2-1))+.06)},
   tint:function(g,x,z,y,ny,e){var f=fr(g),u=x*f.a[0]+z*f.a[1],v=-x*f.a[1]+z*f.a[0],P=[[178,84,62],[206,124,76],[226,186,126],[196,104,76],[150,146,132],[232,208,164],[186,92,60],[214,150,94]],k=(y*1.15+u*.75+v*.1+.12*vn(u*1.3,v*1.3))*5.4+40,i=Math.floor(k),w=k-i;return{c:shade(mixc(P[i%8],P[(i+1)%8],ss(.55,1,w)),.96+.07*vn(x*9,z*9)),w:ss(.36,.6,e)*ss(1.08,.9,el(g,x,z)+.12*(vn(x*2,z*2)-.5)),m:0}}},
  salt_flats:{fine:22,h:function(g,x,z,e,o){var c=isle(g),i=hyp(x-c[0],(z-c[1])*1.3)/.46+.2*(vn(x*5,z*5)-.5),y=.015;if(i<1)y+=.3*Math.pow(1-i,.7)+.05*vn(x*9,z*9)*(1-i);return lerp(o.h,y,ss(.36,.6,e))},
   tint:function(g,x,z,y,ny,e){var r=el(g,x,z),c=isle(g);if(y>.05&&hyp(x-c[0],z-c[1])<.55)return{c:mixc([156,122,88],[122,104,76],vn(x*12,z*12)),w:1,m:2};var f=fr(g),u=x*f.a[0]+z*f.a[1],m=ss(.5,.62,vn(u*.8+2.3,(-x*f.a[1]+z*f.a[0])*1.3+6)*.8+.2*(1-r));return{c:mixc(mixc([250,250,250],[228,232,238],vn(x*6,z*6)),[142,194,232],m*.9),w:ss(1.0,.93,r+.16*(vn(x*2.2,z*2.2)-.5))*ss(.35,.5,e),m:0}}},
  eye_of_sahara:{fine:22,h:function(g,x,z,e,o){var r=el(g,x,z)+.045*(vn(x*3,z*3)-.5),y=.03,i;[[.2,.12],[.42,.2],[.65,.25],[.88,.2]].forEach(function(p,j){var d=(r-p[0])/(.075);y+=p[1]*(d<0?ss(-1,0,d):ss(1.5,0,d))*(.72+.5*vn(x*2+j*7,z*2))});return lerp(o.h,y,ss(.38,.66,e))},
   tint:function(g,x,z,y,ny,e){var r=el(g,x,z)+.045*(vn(x*3,z*3)-.5),P=[[.1,[110,124,136]],[.2,[226,190,140]],[.3,[92,104,120]],[.42,[204,130,82]],[.53,[238,212,160]],[.65,[122,92,82]],[.77,[232,186,122]],[.88,[178,104,68]],[1.0,[236,204,146]]],i=0;while(i<8&&r>P[i][0])i++;var a=P[max(0,i-1)],b=P[i],c=mixc(a[1],b[1],ss(a[0],b[0],r));return{c:shade(c,.95+.1*vn(x*14,z*14)),w:ss(.4,.66,e)*ss(1.16,1,r),m:1}}},
  mount_remembrance:{h:function(g,x,z,e,o){var k=g.n>1?1:.85,X=x,Z=z+.08,d=0,m,i;for(i=0;i<4;i++){var a=.42+i*PI/2;d=max(d,(X*cos(a)+Z*sin(a))/[1.02,.86,1.0,.92][i]/k)}
    m=d<1?2.35*k*Math.pow(1-d,1.32)+(vn(x*5,z*5)-.5)*.4*(1-d)*min(1,d*3):0;
    [[.95,-.1,.62,.85],[-.95,.12,.6,.72],[.42,.62,.42,.42],[-.4,.6,.4,.36]].forEach(function(p,j){var c=j<2?at2(g,p[0]*(g.n>1?1:.6),p[1]):[p[0],p[1]],r=hyp(x-c[0],z-c[1])/p[2];if(r<1)m=max(m,p[3]*Math.pow(1-r,1.1)+(vn(x*5+3,z*5)-.5)*.3*(1-r))});
    m*=ss(.35,.8,e);o.mt=max(o.mt,m);return o.h+m},
   tint:function(g,x,z,y,ny,e){return y>.62+vn(x*4,z*4)*.35&&ny>.5&&e>.6?{c:SNOW,w:1,m:2,f:1}:null}},
  old_faithful:{h:function(g,x,z,e,o){return lerp(o.h,.07+.035*vn(x*4,z*4)*(1-e),ss(.45,.8,e))},
   tint:function(g,x,z,y,ny,e){var d=hyp(x+.24,(z-.2)*1.15),a=Math.atan2(z-.2,x+.24),s=vn(a*5+20,d*2.5),c=mixc([214,200,174],[196,176,146],vn(x*7,z*7));c=mixc(c,[206,120,58],ss(.85,.4,d+s*.3));return{c:c,w:ss(.5,.8,e)*.95,m:1}}},
  evergreen_grove:{tint:function(g,x,z,y,ny,e){return{c:mixc([112,92,58],[84,112,52],vn(x*5,z*5)),w:ss(.5,.85,e)*.8,m:1}}},
  lodestone_crag:{h:function(g,x,z,e,o){var r=hyp(x,z);return o.h+ss(.35,.75,e)*(.36*ss(1.05,.2,r)+.05*vn(x*4,z*4)*ss(1,.4,r))},
   tint:function(g,x,z,y,ny,e){var r=hyp(x,z)+(vn(x*6,z*6)-.5)*.2;return r<.56&&e>.6?{c:mixc([166,152,122],[142,130,106],hh(x*9,z*9)),w:ss(.56,.44,r),m:2,f:1}:{c:[134,150,78],w:ss(.5,.8,e)*.6,m:1}}},
  coral_reef:{h:function(g,x,z,e,o){var X=x+.5*vn(x*1.7,z*1.7+5),Z=z+.5*vn(x*1.7+8,z*1.7),r=ss(.42,.62,vn(X*2.1+4,Z*2.1)*.72+vn(X*5.2,Z*5.2)*.28),y=lerp(-.34,-.082,r),c;(g.cays||(g.cays=g.tiles.map(function(t,i){return[t[0]+(i%2?.22:-.2),t[1]+(i%3?.2:-.12),i===0?.27:.17]}))).forEach(function(q){c=ss(1,.3,hyp((x-q[0])*.8,z-q[1])/q[2]);y=lerp(y,.035,c)});return lerp(o.h,y,ss(.5,.72,e))},
   tint:function(g,x,z,y,ny,e){if(y>-.05)return{c:[242,226,184],w:1,m:1};if(y<-.2)return{c:[96,150,160],w:e,m:1};var k=hh(Math.floor(x*9),Math.floor(z*9));return{c:k<.3?[226,142,116]:k<.55?[214,190,112]:k<.75?[150,160,96]:[198,150,150],w:ss(.5,.75,e),m:1}}},
  skyreach_spire:{h:function(g,x,z,e,o){return o.h+.05*ss(.6,1,e)*vn(x*4,z*4)},tint:function(g,x,z,y,ny,e){return{c:mixc([206,122,76],[188,104,64],vn(x*6,z*3)),w:ss(.48,.85,e)*.95,m:1}}},
  aurora_fields:{h:function(g,x,z,e,o){var k=g.n>1?1:.72,a=g.ax,u=(x*a[0]+z*a[1])/k,b=(z+.34*k)/k,E=ss(.4,.75,e),m=.62*ss(1.15,.25,abs(u)*.85)*ss(.36,.02,abs(b-u*a[1]*.8))*(.7+.6*vn(x*4,z*4)),l=hyp(x/.62/k,(z-.36*k)/.27/k)+(vn(x*3,z*3)-.5)*.3;
    m*=E;o.mt=max(o.mt,m*.9);return lerp(o.h+m,-.26,ss(1.12,.82,l)*E)},
   tint:function(g,x,z,y,ny,e){if(y<.02)return{c:[186,178,160],w:.8,m:1};return y>.34+vn(x*5,z*5)*.2&&ny>.55?{c:SNOW,w:1,m:2,f:1}:y<.2?{c:mixc([150,146,88],[176,156,96],vn(x*5,z*5)),w:ss(.5,.8,e)*.75,m:1}:null}},
  golden_falls:{h:function(g,x,z,e,o){var E=ss(.42,.85,e);return o.h+E*(.54*ss(.62,-.62,z)*ss(.98,.3,abs(x))+.05*vn(x*5,z*5))},
   tint:function(g,x,z,y,ny,e){var w=.3+.16*(z+.6),s=ss(w+.16,w,abs(x+.06*sin(z*6))+(vn(x*7,z*7)-.5)*.12);return s>.02&&e>.5?{c:mixc([226,184,106],[240,214,156],vn(x*8,z*8)),w:s,m:1}:{c:[88,122,56],w:ss(.5,.8,e)*.6,m:1}}},
  singing_dunes:{h:function(g,x,z,e,o){var E=ss(.42,.9,e),u=x*.82+z*.5+.7*vn(x*.9+2,z*.9)+.05*vn(x*3,z*3),p=u/.8,f=p-Math.floor(p),r=f<.68?ss(0,.72,f):1-ss(.64,1,f),A=.12+.36*vn(x*.85+1.7,z*.85+Math.floor(p)*3.1);return o.h+E*(.1*E+r*A)},
   tint:function(g,x,z,y,ny,e){return{c:mixc([214,172,108],[238,204,144],ss(.05,.5,y)),w:ss(.45,.8,e),m:1}}},
  crystal_caverns:{h:function(g,x,z,e,o){return o.h+ss(.45,.9,e)*(.16*ss(.9,.1,hyp(x,z))+.06*vn(x*4,z*4))},tint:function(g,x,z,y,ny,e){return{c:mixc([84,120,54],[104,134,64],vn(x*6,z*6)),w:ss(.5,.8,e)*.85,m:1}}},
  moonlit_lagoon:{h:function(g,x,z,e,o){var y=o.h;isles(g).forEach(function(i){y=max(y,lerp(-.3,-.1,ss(1.9,1,hyp(x-i[0],z-i[1])/i[2])))});return lerp(o.h,y,ss(.5,.7,e))}},
  thundering_rapids:{h:function(g,x,z,e,o){var E=ss(.46,.74,e),c=valley(g,x,z),top=.86+.16*vn(x*2.2,z*2.2),m=c*top,D=g.dome;if(D){var dx=x-D[0],dz=z-D[1],r=hyp(dx,dz)/.4;if(r<1&&dz<.09)m=max(m,1.42*Math.sqrt(1-r*r*.92))}return o.h+m*E},
   tint:function(g,x,z,y,ny,e){if(y<.2)return{c:mixc([104,146,60],[134,164,78],vn(x*5,z*5)),w:ss(.5,.8,e)*.8,m:1};if(ny>.8&&y<1.08&&vn(x*4,z*4)>.35)return{c:mixc([98,132,66],GRANITE,.25),w:1,m:1};return{c:shade(mixc(GRANITE,[150,142,132],vn(x*22,1)),.92+hh(x*31,2)*.18),w:1,m:2,f:1}}},
  grand_canyon:{h:function(g,x,z,e,o){var E=ss(.42,.78,e),d=canyon(g,x,z),t=min(3.999,max(0,(d-.07)/.115)),f=Math.floor(t),y=d<.07?-.2:lerp(-.05,.5,(f+ss(.5,.95,t-f))/4);return lerp(o.h,y+(d>.5?.05*vn(x*3,z*3):0),E)},
   tint:function(g,x,z,y,ny,e){if(y<-.03)return{c:[150,104,74],w:ss(.45,.7,e),m:1};var u=max(0,min(1,(y+.03)/.5)),B=mixc(mixc([132,66,50],[190,98,62],ss(0,.5,u)),[222,160,108],ss(.45,1,u));if(ny>.8&&y>.44)return{c:mixc([204,150,100],[168,150,92],vn(x*5,z*5)),w:ss(.45,.75,e),m:1};return{c:shade(B,1+.07*sin(y*42)),w:ss(.45,.72,e),m:2}}},
  uluru:{h:function(g,x,z,e,o){var k=g.n>1?1:.6,u=(x*g.ax[0]+z*g.ax[1])/k,v=(-x*g.ax[1]+z*g.ax[0]+.08)/k,r=dome(g,x,z),m=r<1?.66*Math.pow(1-Math.pow(r,4),.55)*(.9+.14*vn(u*1.6+3,v)):0;m-=m>.03?.055*Math.pow(abs(sin(u*13+2*vn(u*2,1))),6)*ss(.2,.75,r):0;return o.h+m*ss(.35,.6,e)},
   tint:function(g,x,z,y,ny,e){var d=dome(g,x,z),R=shade(mixc([190,96,60],[158,74,50],vn(x*13,z*2)),.92+.16*ss(.2,.7,y));return{c:mixc(mixc([206,122,74],[190,104,62],vn(x*5,z*5)),R,ss(1.12,.98,d)),w:ss(.4,.7,e)*.95,m:1}}},
  mount_fuji:{h:function(g,x,z,e,o){var c=g.top||[0,0,1],k=c[2],H=1.35+.4*k,X=x-c[0],Z=z-c[1],r=hyp(X,Z)/k,m=H*Math.pow(max(0,1-r/1.08),1.7);if(r<.1)m=H*.847-.07*(1-r/.1);m+=r>.1?(vn(x*6,z*6)-.5)*.05*ss(1,.5,r):0;m*=ss(.2,.5,e);o.mt=max(o.mt,m*.4);return o.h+m},
   tint:function(g,x,z,y,ny,e){var c=g.top||[0,0,1],k=c[2],H=1.35+.4*k,X=x-c[0],Z=z-c[1],r=hyp(X,Z)/k,a=Math.atan2(Z,X),s=(.5+.17*(vn(a*4+30,1)-.5)+.2*(vn(a*11+60,2)-.5))*H;if(y>s&&r<.7)return{c:SNOW,w:1,m:2};if(r<.72&&e>.4)return{c:mixc([92,98,122],[112,114,132],vn(a*9+20,y*3)),w:ss(.72,.56,r),m:2};return{c:mixc([86,122,62],[104,140,70],vn(x*5,z*5)),w:ss(.45,.75,e)*.8,m:1}}},
  giants_causeway:{h:function(g,x,z,e,o){return lerp(o.h,lerp(-.3,-.12,ss(.86,.5,hyp(x,z))),ss(.45,.7,e))}},
  baobab_avenue:{h:function(g,x,z,e,o){return lerp(o.h,.06+.02*vn(x*3,z*3),ss(.45,.8,e))},
   tint:function(g,x,z,y,ny,e){var d=abs(road(g,x,z)),w=ss(.2,.13,d+.05*(vn(x*8,z*8)-.5));return w>.05?{c:mixc([198,126,78],[182,108,66],vn(x*9,z*9)),w:w*ss(.35,.6,e),m:1}:{c:mixc([176,162,84],[150,156,76],vn(x*5,z*5)),w:ss(.5,.8,e)*.7,m:1}}},
  perito_moreno:{h:function(g,x,z,e,o){var E=ss(.42,.72,e),d=ice(g,x,z),y=d<0?.4+.12*ss(0,-.6,d)+.13*Math.pow(abs(sin(x*15+3*vn(x*2,z*4))),.6)*(.5+.5*vn(x*7,z*9))-.06:-.24;return lerp(o.h,lerp(y,-.24,ss(-.015,.035,d)),E*(d>.35?ss(.62,.42,d+.1*vn(x*4,z*4)):1))},
   tint:function(g,x,z,y,ny,e){var d=ice(g,x,z);if(d<.05&&e>.45){var k=vn(x*9,z*3);return ny>.62?{c:mixc([226,240,248],[184,216,234],k),w:1,m:2,f:1}:{c:mixc([112,176,214],[168,210,232],hh(x*11,y*4)),w:1,m:2,f:1}}return y<.02?{c:[150,150,142],w:.8,m:1}:{c:mixc([142,138,92],[156,146,120],vn(x*5,z*5)),w:ss(.5,.8,e)*.7,m:1}}},
  cappadocia:{h:function(g,x,z,e,o){return o.h+ss(.45,.85,e)*(.04+.1*vn(x*2.6,z*2.6))},tint:function(g,x,z,y,ny,e){return{c:mixc([222,198,156],[204,172,128],vn(x*5,z*4)),w:ss(.48,.82,e)*.92,m:1}}},
  blue_hole:{h:function(g,x,z,e,o){var r=hyp(x,z)+.05*(vn(x*5,z*5)-.5),y=r<.44?lerp(-.75,-.1,ss(.38,.44,r)):lerp(-.085,-.3,ss(.66,.84,r));return lerp(o.h,y,ss(.45,.68,e))},
   tint:function(g,x,z,y,ny,e){var r=hyp(x,z)+.05*(vn(x*5,z*5)-.5);if(r<.43)return{c:[10,38,92],w:1,m:1};if(r<.78){var k=hh(Math.floor(x*11),Math.floor(z*11));return{c:mixc(k<.25?[176,150,96]:k<.45?[196,176,128]:[232,222,170],[150,196,190],ss(.6,.78,r)),w:1,m:1}}return null}}
 };
 /* where the Grand Canyon, the baobabs' road and the glacier's front run */
 /* 0.66+ maps run a river through the canyon: the walls follow it, wherever it bends */
 function canyon(g,x,z){if(g.cut===undefined)g.cut=g.n>3&&!!g.river&&g.river(0,0)<.45;if(g.cut)return max(0,(g.river(x,z)-.05)/1.25)+.09*(vn(x*3.2,z*3.2)-.5);return abs(x+.2*sin(z*2.7+.6)+.07*sin(z*6.1))+.09*(vn(x*3.2,z*3.2)-.5)}
 function dome(g,x,z){var k=g.n>1?1:.6,u=(x*g.ax[0]+z*g.ax[1])/k,v=(-x*g.ax[1]+z*g.ax[0]+.08)/k;return Math.pow(Math.pow(abs(u)/1.02,2.6)+Math.pow(abs(v)/.46,2.6),1/2.6)+.05*(vn(u*4,v*4)-.5)}
 function road(g,x,z){return -x*g.ax[1]+z*g.ax[0]-.05+.07*sin((x*g.ax[0]+z*g.ax[1])*3)}
 function ice(g,x,z){return -x*g.ax[1]+z*g.ax[0]-.02+.16*(vn(x*1.8+3,z*.4)-.5)+.04*(vn(x*8,1)-.5)}
 function isles(g){if(g.isles)return g.isles;var q=rng("hl"),L=[],S=[[-.1,-.42,.24,.95],[.42,-.12,.19,.72],[-.5,.06,.2,.62],[.12,.3,.13,.46],[-.32,.5,.12,.34],[.5,.42,.11,.36],[.3,-.6,.15,.55]];
  g.tiles.forEach(function(t,j){S.slice(0,j?5:7).forEach(function(s){var m=j%2?-1:1,x=t[0]+s[0]*m,z=t[1]+s[1];if(L.every(function(o){return hyp(o[0]-x,o[1]-z)>(o[2]+s[2])*.95}))L.push([x,z,s[2]*(.9+q()*.2),s[3]*(.85+q()*.35)])})});return g.isles=L}

 /* before the land is built: Yosemite picks where its fall comes down, near the river but not on it */
 function plan(g){
  if(g.id==="mount_fuji"){/* the cone stands where its tiles and the rivers leave the most room */var b=null;for(var i=-12;i<=12;i++)for(var j=-12;j<=12;j++){var X=i*.13,Z=j*.13,near=9,room=9;g.tiles.forEach(function(t){near=min(near,hyp(X-t[0],Z-t[1]))});if(near>.7)continue;
     for(var a=0;a<12;a++)for(var r=.15;r<1.1;r+=.12){var u=X+cos(a*.5236)*r,v=Z+sin(a*.5236)*r;if(r>=room)break;if(g.river(u,v)<.16||!g.tiles.some(function(t){return hyp(u-t[0],v-t[1])<.95}))room=r}
     room=min(room,1.1);var sc=room-.04*hyp(X,Z);if(g.river(X,Z)>.16&&(!b||sc>b[0]))b=[sc,X,Z,room]}
   g.top=b?[b[1],b[2],min(1.1,max(.62,b[3]*1.12))]:[0,0,.62];return}
  if(g.id==="iguazu_falls"){/* 0.66+ maps: its pool runs out into the river */if(g.tiles.some(function(t){return g.river(t[0]*1.3,t[1]*1.3+.3)<1.2}))g.stream=[0,.3];return}
  if(g.id!=="thundering_rapids")return;var best=null;g.tiles.forEach(function(t,i){for(var u=-.5;u<=.5;u+=.1){var x=t[0]+u,z=t[1]-.3,j=0;while(valley(g,x,z)>.5&&j++<24)z+=.03;var a=g.river(x,z+.12),b=min(g.river(x,z-.2),g.river(x,z-.4)),s=min(b,.5)*2+min(a,.34)*2-abs(u)*.35-max(0,a-.6);if(!best||s>best[0])best=[s,x,z,t]}});
  var f=g.fall={x:best[1],z:best[2]};g.stream=[f.x,f.z+.1];
  if(g.n>1){var t=g.tiles.filter(function(t){return t!==best[3]})[0];if(t&&g.river(t[0],t[1]-.25)>.42)g.dome=[t[0]+(t[0]>f.x?.12:-.12),t[1]-.2]}}

 /* ---------- what stands on it ---------- */
 var NAT={
  crater_lake:function(p,g){var q=rng("cl");scatter(g,190,q,function(x,z){var r=el(g,x,z),h=p.h(x,z);if(r<.84||r>1.1||h>.34||g.river(x,z)<.2)return;p(x,z,0,1);pine(0,0,.42+q()*.3)},.95);[[-.4,-.02],[-.27,-.0],[-.24,-.16],[-.45,-.14]].forEach(function(c){p(c[0],c[1],0,1);pine(0,0,.24)})},
  bora_bora:function(p,g){var q=rng("bo"),i,a;for(i=0;i<46;i++){a=i*2*PI/46+q()*.08;for(var r=.9;r<.99;r+=.06){var x=cos(a)*r*1.36,z=sin(a)*r*1.36;if(p.h(x,z)>.02&&q()<.75){p(x,z,0,1);palm(0,0,.2+q()*.1);if(q()<.5)bush(.05,0,.03,.045,[78,136,58],q)}}}
   for(i=0;i<70;i++){a=q()*6.28;r=.12+q()*.36;x=cos(a)*r-.04;z=sin(a)*r-.06;var h=p.h(x,z);if(h<.05||h>.42)continue;p(x,z,0,1);if(h<.12)palm(0,0,.2);else bush(0,0,0,.05+q()*.04,shade([66,126,52],.9+q()*.25),q)}
   [0,1].forEach(function(k){var s=k?1:-1;for(i=0;i<5;i++){p(s*(.62+i*.075),.3+k*.1+i*.035,0,1,-.1);G.box(0,-.08,0,.012,.1,.012,WOOD);G.box(0,.02,0,.055,.03,.055,WOOD);G.cyl(0,.05,0,.05,.002,.045,4,[196,164,104],PI/4)}})},
  iguazu_falls:function(p,g){var q=rng("ig"),n=34,i,j,W=[[252,253,254],[222,238,244]];p(0,0,0,1,-.12);G.oy=0;
   function at(x){var lo=-1.4,hi=1.4;for(var k=0;k<22;k++){var m=(lo+hi)/2;if(lip(x,m)>0)lo=m;else hi=m}return lo}
   var L=[],top=.56;for(i=0;i<=n;i++){var x=-.84+1.68*i/n;L.push([x,at(x)])}
   function P(e,d,y){var nx=e[0]>0?-1:1,k=min(1,Math.pow(abs(e[0])/.75,1.4));return[e[0]+nx*k*d,y,e[1]+d*(1-k*.45)]}
   function drop(a,b,d0,y0,d1,y1,c,l){G.quad(P(a,d1,y1),P(b,d1,y1),P(b,d0,y0),P(a,d0,y0),c,l)}
   for(i=0;i<n;i++){var a=L[i],b=L[i+1],m=(a[0]+b[0])/2,mx=abs(m),k=hh(i*7+3,5);if(p.h(m,(a[1]+b[1])/2-.12)<.36)continue;var th=mx<.2;if(!th&&k<.34)continue;
     var w=.5+.5*hh(i,9),A=[lerp(m,a[0],w),lerp((a[1]+b[1])/2,a[1],w)],B=[lerp(m,b[0],w),lerp((a[1]+b[1])/2,b[1],w)],c=shade(k<.6?[226,240,244]:[250,252,253],1),l=mixc(c,[176,210,222],.35+.4*hh(i,4));
     if(th)drop(A,B,.015,top,.25,-.12,l,c);else{drop(A,B,.015,top,.07,.24,c,l);drop(A,B,.07,.25,.17,.24,l,c);drop(A,B,.17,.25,.265,-.12,c,l)}
     if(!G.far&&!th){var t=P(A,.12,.25);G.blob(t[0],t[1],t[2],.022,.6,[250,252,253],q,.12)}
     G.quad([a[0],top+.004,a[1]+.02],[b[0],top+.004,b[1]+.02],[b[0]*1.1,top+.012,b[1]-.26],[a[0]*1.1,top+.012,a[1]-.26],[104,164,176],[214,232,234])}
   for(i=0;i<44;i++){var e=L[(q()*n)|0],d=.25+q()*.08,z=P(e,d,-.1);G.blob(z[0],z[1]+q()*.06,z[2],.02+q()*.04*(abs(e[0])<.25?1.7:1),.7,[244,249,251],q,.14)}
   scatter(g,150,q,function(x,z){var d=lip(x,z),h=p.h(x,z);if(h<.02||d>-.3&&d<.05||g.river(x,z)<.2||abs(x)<.84&&d>0&&d<.32)return;p(x,z,0,1);if(q()<.14)palm(0,0,.3);else{G.cyl(0,-.02,0,.014,.01,.1,4,[96,74,54]);G.blob(0,.13+q()*.03,0,.075+q()*.045,.8,shade([54,112,44],.85+q()*.35),q,.2)}},.95)},
  rainbow_mountains:function(p,g){var q=rng("rm");scatter(g,40,q,function(x,z){if(el(g,x,z)<.9)return;p(x,z,0,1);bush(0,0,0,.03+q()*.02,shade([150,140,84],.85+q()*.3),q)},.95)},
  salt_flats:function(p,g){var q=rng("sf"),s=.2,X=s*1.732,Z=s*1.5,i,j,k,c=isle(g),C=[204,212,222];p(0,0,0,1,-.12);G.oy=0;
   if(!G.far)for(j=-9;j<=9;j++)for(i=-7;i<=7;i++){var cx=(i+(j&1)*.5)*X,cz=j*Z;for(k=0;k<3;k++){function V(m){var a=PI/6+m*PI/3,x=cx+cos(a)*s,z=cz+sin(a)*s;return[x+.07*(vn(x*5,z*5)-.5),0,z+.07*(vn(x*5+9,z*5)-.5)]}var a=V(k),b=V(k+1);if(el(g,a[0],a[2])>.84||el(g,b[0],b[2])>.84||hyp(a[0]-c[0],a[2]-c[1])<.52||hyp(b[0]-c[0],b[2]-c[1])<.52)continue;var dx=b[0]-a[0],dz=b[2]-a[2],l=hyp(dx,dz),u=-dz/l*.009,w=dx/l*.009,y=.034;G.quad([a[0]+u,y,a[2]+w],[b[0]+u,y,b[2]+w],[b[0]-u,y,b[2]-w],[a[0]-u,y,a[2]-w],C)}}
   for(i=0;i<16;i++){var a=q()*6.28,r=q()*.3,x=c[0]+cos(a)*r,z=c[1]+sin(a)*r*.75;p(x,z,0,1);var h=.13+q()*.13;G.cyl(0,0,0,.022,.02,h,6,[92,132,74]);if(q()<.6){G.cyl(.045,h*.45,0,.013,.012,h*.4,5,[104,144,82]);G.box(.022,h*.45,0,.045,.02,.02,[92,132,74])}}
   var f=fr(g);for(i=0;i<9;i++){var u=.35+(i%3)*.2,v=-.12+((i/3)|0)*.17,x=-c[0]*.35+u*(c[0]>0?-1:1)*.8,z=-c[1]*.35+v;p(x,z,0,1);G.cyl(0,0,0,.085,.006,.11,9,[255,255,255])}},
  eye_of_sahara:function(p,g){var q=rng("es");scatter(g,46,q,function(x,z){p(x,z,0,1);if(q()<.6)G.blob(0,0,0,.03+q()*.03,.7,[176,122,84],q,.25);else bush(0,0,0,.028,[158,146,86],q)},.95)},
  mount_remembrance:function(p,g){var q=rng("mr");scatter(g,26,q,function(x,z){if(z>.3||abs(x)>1.1)if(p.h(x,z)<.42){p(x,z,0,1);pine(0,0,.75+q()*.3)}},.92)},
  old_faithful:function(p,g){var q=rng("of"),i,a;p(-.24,.2,0,1);
   /* the hot spring: colours by temperature, deep blue in the middle */
   [[.36,[196,96,44]],[.32,[226,140,52]],[.28,[238,190,80]],[.24,[150,178,84]],[.205,[72,170,160]],[.16,[38,126,176]],[.1,[22,84,148]]].forEach(function(e,j){var n=20,c=e[1],y=.022+j*.0035;for(i=0;i<n;i++){function R(i){i%=n;var w=e[0]*(1+(j<3?.1:.04)*sin(i*2.3+j)+.05*cos(i*1.1));return[cos(i*2*PI/n)*w*1.1,y,-sin(i*2*PI/n)*w*.88]}G.tri([0,y,0],R(i),R(i+1),c)}});
   /* the geyser */
   p(.36,-.26,0,1);G.blob(0,-.02,0,.25,.36,[220,206,180],q,.1,1);G.cyl(0,.03,0,.1,.06,.07,10,[206,186,150]);var W=[236,244,248];
   for(i=0;i<11;i++){var u=i/10;G.blob((q()-.5)*.03,.1+u*.68,(q()-.5)*.03,.034+.034*u,1.7,shade(W,.9+u*.12),q,.14)}
   for(i=0;i<12;i++){u=i/11;G.blob(.03+u*u*.42+(q()-.5)*.08,.74+u*.36+(q()-.5)*.08,-u*.06+(q()-.5)*.08,.09+.075*sin(u*PI),.85,[244,248,250],q,.09,1)}
   for(i=0;i<7;i++){a=i*.9;G.cyl(cos(a)*.13,.06,sin(a)*.13,.007,.002,.14+q()*.1,4,W)}
   scatter(g,16,q,function(x,z){if(z<-.42||x<-.62||(x>.55&&z>.1)){p(x,z,0,1);pine(0,0,.65+q()*.35)}},.86)},
  evergreen_grove:function(p,g){var q=rng("eg");[[-.05,-.32,1.42],[.34,-.02,1.2],[-.42,.04,1.28],[.02,.34,1.02]].forEach(function(e,i){g.tiles.forEach(function(t,j){if(j&&i===3)return;var m=j%2?-1:1;p(t[0]+e[0]*m+(q()-.5)*.1,t[1]+e[1],0,1);sequoia(0,0,e[2]*(.9+q()*.16),q)})});
   scatter(g,30,q,function(x,z){p(x,z,0,1);if(q()<.55)pine(0,0,.5+q()*.3);else bush(0,.02,0,.05+q()*.03,[96,134,62],q)},.9);var t=g.tiles[0];p(t[0]+.42,t[1]+.46,.5,1);bar([-.24,.04,0],[.24,.035,0],.042,[136,82,56])},
  lodestone_crag:function(p,g){var q=rng("dt");p(0,0,0,1,.36);G.oy-=.12;var C=[[170,160,134],[148,140,118],[184,172,142],[136,130,112]];
   lathe(0,0,[[.47,-.14],[.4,.12],[.355,.3]],30,q,.05,function(j,i){return shade(C[i%4],.86)},.1);
   lathe(0,0,[[.355,.3],[.325,.52],[.305,.78],[.295,.98],[.275,1.06]],30,q,.035,function(j,i){return j>3?[150,154,108]:shade(C[(i*7)%4],.92+j*.04)},.11);
   for(var i=0;i<16;i++){var a=i*.4+q()*.2,d=.5+q()*.16;p(cos(a)*d,sin(a)*d,q()*6,1);G.blob(0,.01,0,.05+q()*.05,.8,shade([164,154,130],.85+q()*.25),q,.26)}
   scatter(g,40,q,function(x,z){if(hyp(x,z)>.66){p(x,z,0,1);pine(0,0,.6+q()*.35)}},.9)},
  coral_reef:function(p,g){var q=rng("cr");(g.cays||[]).forEach(function(c,i){p(c[0],c[1],0,1);if(i===0){palm(0,0,.26);palm(.09,.04,.2);palm(-.08,.03,.22);bush(.03,.02,-.06,.05,[104,146,70],q)}else bush(0,.01,0,.045,[110,150,76],q)});
   if(g.n>1){var c=g.tiles[1];p(c[0]-.3,c[1]-.3,.5,1.1,-.17);boat([240,240,236],[236,240,244])}},
  skyreach_spire:function(p,g){var q=rng("mv");p(-.34,-.22,0,1);butte(0,0,.25,.92,q);butte(.27,.05,.06,.62,q);p(.42,-.3,0,1);butte(0,0,.2,.78,q);butte(-.2,.06,.05,.5,q);p(.22,.36,0,1);butte(0,0,.13,.46,q);
   for(var i=0;i<14;i++){var a=q()*6.28,d=.35+q()*.5;p(cos(a)*d,sin(a)*d,q()*6,1);if(i%2)bush(0,.01,0,.03,[126,132,76],q);else G.blob(0,.01,0,.045,.7,[186,100,62],q,.25)}},
  aurora_fields:function(p,g){var q=rng("tp"),k=g.n>1?1:.72,C=[[196,172,148],[176,152,132],[208,188,166],[150,132,122]];
   [[-.34,.13,1.2],[0,.15,1.42],[.33,.12,1.12]].forEach(function(e,j){var c=at2(g,e[0]*k,-.42*k);p(c[0],c[1],j,k,.3*k);var r=e[1],h=e[2]-.3;lathe(0,0,[[r*1.5,-.3],[r*1.12,.12],[r*.94,h*.45],[r*.78,h*.75],[r*.46,h*.94],[r*.12,h]],7,q,.16,function(a,i){return a>4?SNOW:a===0?[132,122,116]:shade(C[(i+a)%4],.95)})});
   [[-.98,.2,.62],[.96,.18,.56]].forEach(function(e){var c=at2(g,e[0]*k,-.3*k);p(c[0],c[1],0,k);D.peak(0,0,.36,e[2],[112,106,108],SNOW,q)});
   scatter(g,30,q,function(x,z,i){if(z<.05*k||p.h(x,z)<.03||p.h(x,z)>.3)return;p(x,z,0,1);if(i%3)bush(0,.0,0,.035+q()*.025,[[150,132,66],[118,130,70],[168,112,60]][i%5%3],q);else pine(0,0,.5+q()*.2)},.86);
   for(var i=0;i<6;i++){p((q()-.5)*1.1*k,(.6+q()*.12)*k,0,1);if(p.y>.03)G.blob(0,0,0,.05,.7,[150,142,134],q,.25)}},
  golden_falls:function(p,g){var q=rng("hy"),R=[[232,186,96],[220,166,78],[242,206,128]],W=[[84,190,206],[112,206,208],[64,170,196],[140,214,196]],n=0;
   /* pools stepping down the slope, each spilling into the next */
   for(var j=0;j<9;j++){var z=-.56+j*.13,m=j<1?1:j<4?2:j<7?3:4,W0=(.2+.2*(z+.6));for(var i=0;i<m;i++){var x=(m>1?lerp(-W0,W0,i/(m-1)):0)+(q()-.5)*.07,r=(m>1?W0/(m-1):.12)*(.62+q()*.16);r=min(r,.15);p(x,z+(q()-.5)*.03,0,1);var y=G.oy;p(x,z+r*.8,0,1);var d=max(.03,(y-G.oy)/G.k);G.oy=y;pool(0,0,.012,r,d+.05,1.3,R,W[n++%4],q);if(j<8&&i%2===j%2)sheet([-.022,-d-.01,r+.04],[.022,-d-.01,r+.04],[.018,.014,r*.95],[-.018,.014,r*.95],[226,240,240],[244,250,248])}}
   scatter(g,44,q,function(x,z){if(abs(x)>.47+.12*(z+.5)||z<-.72){p(x,z,0,1);if(q()<.6)pine(0,0,.7+q()*.4);else{G.cyl(0,0,0,.02,.016,.1,5,DARKW);G.blob(0,.17,0,.1,1,[[196,152,56],[112,148,62],[206,118,56]][(q()*3)|0],q,.16)}}},.9)},
  singing_dunes:function(p,g){var q=rng("sd");scatter(g,9,q,function(x,z){if(z>.45){p(x,z,0,1);bush(0,.0,0,.035,[150,150,88],q)}},.9)},
  crystal_caverns:function(p,g){var q=rng("zj"),P=[[-.3,-.44,.15,1.3],[.02,-.5,.12,1.02],[.3,-.36,.17,1.62],[.58,-.26,.1,.98],[-.56,-.2,.11,.9],[-.08,-.12,.14,1.18],[.44,.08,.11,.74],[-.38,.16,.12,.66],[.08,.3,.09,.46]];
   P.forEach(function(e){p(e[0],e[1],0,1);pillar(0,0,e[2],e[3],q)});
   scatter(g,46,q,function(x,z){if(P.some(function(e){return hyp(x-e[0],z-e[1])<e[2]*1.25}))return;p(x,z,0,1);if(q()<.55)pine(0,0,.42+q()*.26);else bush(0,.02,0,.06+q()*.03,shade([86,128,56],.9+q()*.2),q)},.88)},
  moonlit_lagoon:function(p,g){var q=rng("hb");isles(g).forEach(function(i){p(i[0],i[1],0,1,-.12);karst(0,0,i[2],i[3],q)});var t=g.tiles[g.n>1?1:0];p(t[0]+.02,t[1]+.62,.4,1.25,-.17);boat([116,74,48],[196,92,52])},
  thundering_rapids:function(p,g){var q=rng("yf"),f=g.fall,i,j;if(!f)return;var top=p.h(f.x,f.z-.16),w=.055;
   /* the creek on top, the fall in two leaps down the cliff, and the pool the stream runs from */
   function face(y){var z=f.z+.12;for(var j=0;j<40&&p.h(f.x,z)<y;j++)z-=.008;return z+.022}
   p(0,0,0,1,-.12);G.oy=0;G.m=0;var back=[];for(i=0;i<6;i++){var z0=f.z-.1-i*.09,x0=f.x+.05*sin(i*1.3);back.push([x0,p.h(x0,z0)+.02,z0])}G.oy=0;
   for(i=0;i<5;i++){var a=back[i],b=back[i+1];G.quad([a[0]-w*.8,a[1],a[2]],[a[0]+w*.8,a[1],a[2]],[b[0]+w*.7,b[1],b[2]],[b[0]-w*.7,b[1],b[2]],[96,160,182],[150,196,208])}
   var prev=[f.x,back[0][1],back[0][2]],n=12;for(i=0;i<=n;i++){var u=i/n,y=lerp(top-.01,-.05,u),z=max(prev[2],face(y)),ww=w*(1+u*.55+(i%3===1?.12:0)),pw=w*(1+max(0,i-1)/n*.55);var cur=[f.x,y,z];G.quad([cur[0]-ww,cur[1],cur[2]],[cur[0]+ww,cur[1],cur[2]],[prev[0]+pw,prev[1],prev[2]],[prev[0]-pw,prev[1],prev[2]],[250,252,253],[226,240,246]);
    if(i>1)[-.5,.1,.6].forEach(function(s){G.quad([f.x+(s-.07)*ww,y,z+.004],[f.x+(s+.07)*ww,y,z+.004],[f.x+(s+.05)*pw,prev[1],prev[2]+.004],[f.x+(s-.05)*pw,prev[1],prev[2]+.004],[196,222,234])});prev=cur}
   for(i=0;i<9;i++)G.blob(f.x+(q()-.5)*.2,-.02+q()*.07,prev[2]+.03+q()*.07,.035+q()*.03,.8,[246,250,252],q,.12);
   for(i=0;i<8;i++){var s=i%2?1:-1;p(f.x+s*(.13+q()*.1),f.z+.08+q()*.14,q()*6,1);G.blob(0,0,0,.045+q()*.04,.8,shade(GRANITE,.85+q()*.2),q,.26)}
   scatter(g,46,q,function(x,z){if(abs(x-f.x)<.16&&z<f.z+.35)return;if(g.river(x,z)<.3)return;var h=p.h(x,z),a=p.h(x+.07,z),b=p.h(x,z+.07);if(abs(a-h)>.07||abs(b-h)>.07)return;p(x,z,0,1);pine(0,0,.5+q()*.32)},.92)},
  grand_canyon:function(p,g){var q=rng("gc");scatter(g,34,q,function(x,z){var d=canyon(g,x,z);if(d<.62)return;p(x,z,0,1);bush(0,.0,0,.03+q()*.025,shade([112,126,70],.85+q()*.3),q)},.92);
   [[-.0,.42,.09,.3],[.05,-.5,.08,.34]].forEach(function(e){var s=e[1]>0?-1:1;p(-.2*sin(e[1]*2.7+.6)+s*.3,e[1],0,1,.12);lathe(0,0,[[e[2]*1.6,-.12],[e[2]*1.2,.1],[e[2],.13],[e[2]*.86,e[3]],[e[2]*.8,e[3]+.02]],8,q,.16,function(j,i){return shade([[158,76,52],[172,88,58],[186,100,66],[200,122,80],[206,150,104]][j],.94+hh(i,j)*.1)})})},
  uluru:function(p,g){var q=rng("ul");scatter(g,40,q,function(x,z){if(p.h(x,z)>.16)return;p(x,z,0,1);if(q()<.3){G.cyl(0,0,0,.014,.01,.12,4,DARKW);G.blob(0,.15,0,.075,.7,[118,132,72],q,.16)}else bush(0,.0,0,.03+q()*.025,[[150,142,76],[126,134,72],[172,150,84]][(q()*3)|0],q)},.92)},
  mount_fuji:function(p,g){var q=rng("mf"),c=g.top||[0,0,1],k=c[2];scatter(g,g.n*26,q,function(x,z,i){var r=hyp(x-c[0],z-c[1])/k;if(r<.72||g.river(x,z)<.22)return;p(x,z,0,1);if(z>c[1]&&i%3!==1){G.cyl(0,-.02,0,.016,.012,.11,4,[92,64,58]);G.blob(0,.14,0,.085,.85,shade([240,176,196],.93+q()*.12),q,.16);G.blob(.05,.11,.03,.055,.85,[248,196,212],q,.16)}else pine(0,0,.48+q()*.28)},.92)},
  giants_causeway:function(p,g){var q=rng("ga"),s=.088,X=s*1.75,Z=s*1.52;p(0,0,0,1,-.12);for(var j=-6;j<=6;j++)for(var i=-6;i<=6;i++){var x=(i+(j&1)*.5)*X,z=j*Z,r=hyp(x*.92,z*1.02)+.12*(vn(x*3+4,z*3)-.5);if(r>.72)continue;
    var h=.62*ss(.5,-.62,z+.35*x)*ss(.74,.2,r)+(hh(i*3+1,j*7)-.5)*.11;h=max(h,-.03+hh(i,j)*.05);if(h<-.01&&q()<.4)continue;var c=mixc([150,146,142],[104,104,110],hh(i+5,j));G.cyl(x,-.16,z,s*1.0,s*.97,h+.16,6,h>.3&&hh(j,i)<.5?mixc(c,[104,128,72],.6):h<.05?shade(c,.72):c,PI/6)}
   for(i=0;i<6;i++){var a=.3+i*.45;p(cos(a)*.76,sin(a)*.72,0,1,-.17);G.blob(0,0,0,.05+q()*.04,.6,[92,88,88],q,.25)}},
  baobab_avenue:function(p,g){var q=rng("bb"),B=g.n>1?[-1.35,-.88,-.42,.06,.52,.98,1.42]:[-.5,0,.5],ax=g.ax;function tree(k){var c=[178,146,120],i;G.cyl(0,-.03,0,.115*k,.1*k,.2*k,9,shade(c,.92));G.cyl(0,.17*k,0,.1*k,.092*k,.42*k,9,c);G.cyl(0,.59*k,0,.092*k,.05*k,.12*k,9,shade(c,1.04));
     for(i=0;i<7;i++){var a=i*.9+q()*.3,d=(.17+q()*.09)*k,y=(.8+q()*.08)*k;bar([cos(a)*.04*k,.66*k,sin(a)*.04*k],[cos(a)*d,y,sin(a)*d],.014*k,c);G.blob(cos(a)*d,y+.02*k,sin(a)*d,.085*k,.5,shade([104,136,62],.9+q()*.22),q,.18)}G.blob(0,.86*k,0,.12*k,.5,[116,146,68],q,.18)}
   B.forEach(function(u,i){[-1,1].forEach(function(s){if(s>0&&i%2)return;var v=.05-.07*sin(u*3)+s*(.31+q()*.05),x=u*ax[0]-v*ax[1],z=u*ax[1]+v*ax[0];if(g.tiles.every(function(t){return hyp(x-t[0],z-t[1])>.8}))return;p(x,z,q()*6,1);tree((s<0?1.25:.98)+q()*.2)})});
   scatter(g,34,q,function(x,z){if(abs(road(g,x,z))<.2)return;p(x,z,0,1);bush(0,.0,0,.03+q()*.02,[[160,154,72],[128,144,66]][(q()*2)|0],q)},.9)},
  perito_moreno:function(p,g){var q=rng("pm"),a=g.ax,k=g.n>1?1:.6;scatter(g,26,q,function(x,z,i){var d=ice(g,x,z);if(d<.1||p.h(x,z)>-.1)return;p(x,z,q()*6,1,-.17);G.blob(0,0,0,.03+q()*.045,.7,i%3?[232,244,250]:[164,208,232],q,.3)},.72);
   scatter(g,30,q,function(x,z,i){if(ice(g,x,z)<.3||p.h(x,z)<.02)return;p(x,z,0,1);if(i%2)pine(0,0,.4+q()*.2);else bush(0,0,0,.035,[[160,96,56],[132,134,72]][i%4>1?1:0],q)},.92)},
  cappadocia:function(p,g){var q=rng("cp"),S=[[-.34,-.42,.17,.86],[.06,-.5,.2,1.05],[.42,-.3,.16,.8],[-.5,.02,.14,.62],[-.1,-.06,.18,.82],[.3,.12,.15,.6],[-.3,.4,.12,.44],[.12,.46,.1,.34],[.56,.36,.09,.32]];
   g.tiles.forEach(function(t,j){S.forEach(function(e,i){if(j&&i===1)return;var m=j%2?-1:1,r=e[2]*(.92+q()*.16),h=e[3]*(.85+q()*.3),c=[[216,182,136],[204,162,118],[226,198,156]][i%3];p(t[0]+e[0]*m,t[1]+e[1],0,1);lathe(0,0,[[r*1.3,-.06],[r*1.12,h*.12],[r*.9,h*.38],[r*.66,h*.62],[r*.4,h*.8],i%3===1?[r*.12,h*.94]:[r*.3,h*.86]],9,q,.13,function(a,b){return shade(c,.95+hh(a,i)*.08)},.05);
     if(i%3!==1)lathe(0,0,[[r*.3,h*.83],[r*.52,h*.86],[r*.5,h*.92],[r*.26,h*1.0]],7,q,.16,function(){return[128,96,78]});if(r>.12)[[0,.2],[-.3,.36],[.28,.42]].forEach(function(w,n){var y=h*w[1],R=r*(1.2-.86*w[1]);G.box(w[0]*r,y,Math.sqrt(max(0,R*R-w[0]*w[0]*r*r))-.004,.034,.052,.03,[74,52,42])})})});
   scatter(g,20,q,function(x,z){p(x,z,0,1);bush(0,0,0,.035,[140,146,78],q)},.9);
   [[-.62,.2,1.28,[214,74,60]],[.7,-.1,1.5,[236,180,64]],[.12,.5,.98,[72,130,180]]].slice(0,g.n>1?3:1).forEach(function(b,i){var c=at2(g,b[0],b[1]);p(c[0],c[1],i,1,.0);var y=b[2];lathe(0,0,[[.03,y-.13],[.075,y-.07],[.115,y],[.12,y+.05],[.095,y+.105],[.045,y+.14]],10,q,0,function(a,k){return k%2?b[3]:[246,240,226]});G.box(0,y-.2,0,.045,.035,.045,[120,84,54]);[-.018,.018].forEach(function(x){bar([x,y-.17,.018],[x*1.4,y-.12,.02],.003,DARKW)})})},
  blue_hole:function(p,g){var q=rng("bh"),n=24,j;p(0,0,0,1,-.17);function R(i,k){i%=n;var a=i*2*PI/n,r=k*(1+.035*sin(i*1.9)+.03*cos(i*.8));return[cos(a)*r,0,-sin(a)*r]}for(j=0;j<n;j++){G.tri([0,0,0],R(j,.3),R(j+1,.3),[12,44,104]);G.quad(R(j,.42),R(j+1,.42),R(j+1,.3),R(j,.3),[14,50,112],[28,92,152])}for(var i=0;i<3;i++){var a=[2.5,5.6,.6][i];p(cos(a)*.62,sin(a)*.6,0,1,-.1);G.blob(0,-.02,0,.1,.3,[240,226,186],q,.12);bush(0,.02,0,.04,[104,146,70],q)}p(-.02,.64,.3,.95,-.17);boat([240,240,236],[236,240,244])}
 };
 function boat(hull,sail){var tx=G.tex;G.tex=0;sheet([-.13,0,0],[.13,0,.05],[.16,.06,.06],[-.16,.06,.06],hull);sheet([.13,0,0],[-.13,0,-.05],[-.16,.06,-.06],[.16,.06,-.06],hull);G.cyl(0,.02,0,.007,.005,.27,4,DARKW);sheet([.01,.07,0],[.13,.08,0],[.05,.27,0],[.01,.27,0],sail);sheet([-.01,.09,0],[-.09,.1,0],[-.03,.24,0],[-.01,.24,0],shade(sail,.92));G.tex=tx}

 /* 0.64+ maps give these more tiles: the same wonder, drawn larger. [tiles it takes, how much wider, how much taller,
    1: laid along the long way of its tiles]. Trees and bushes keep their size */
 var ROOM={mount_remembrance:[3,1.24,1.22],skyreach_spire:[3,1.5,1.3],crystal_caverns:[3,1.5,1.3],golden_falls:[3,1.5,1.35],blue_hole:[3,1.45,1],aurora_fields:[3,1.22,1.18],grand_canyon:[4,1.3,1.15,1]};
 Object.keys(ROOM).forEach(function(id){var R=ROOM[id],k=R[1],m=R[2],S=SHAPE[id],h=S.h,tint=S.tint,nat=NAT[id];
  function inner(g){if(g.n<R[0])return null;if(g.inner)return g.inner;var a=R[3]?fr(g).a:[0,1],c=a[1],s=a[0];/* its own z runs along a */
   function to(x,z){return[(x*c-z*s)/k,(x*s+z*c)/k]}function out(x,z){return[(x*c+z*s)*k,(-x*s+z*c)*k]}
   var ax=to(g.ax[0]*k,g.ax[1]*k);if(ax[0]<0)ax=[-ax[0],-ax[1]];return g.inner={id:id,n:g.n,S:S,grown:k,to:to,out:out,turn:R[3]?Math.atan2(s,c):0,tiles:g.tiles.map(function(t){return to(t[0],t[1])}),ax:ax,river:function(x,z){var p=out(x,z);return g.river(p[0],p[1])}}}
  S.fine=22;S.h=function(g,x,z,e,o){var q=inner(g);if(!q)return h(g,x,z,e,o);var p=q.to(x,z),b=o.h,t=o.mt,y=h(q,p[0],p[1],e,o);o.mt=max(t,o.mt*m);return b+(y-b)*m};
  if(tint)S.tint=function(g,x,z,y,ny,e){var q=inner(g);if(!q)return tint(g,x,z,y,ny,e);var p=q.to(x,z);return tint(q,p[0],p[1],y>0?y/m:y,ny,e)};
  NAT[id]=function(p,g){var q=inner(g);if(!q)return nat(p,g);var f=function(x,z,rot,s,dy){var o=q.out(x,z);p(o[0],o[1],(rot||0)+q.turn,(s===undefined?1:s)*(q.small?1:m*.55+k*.45),dy);f.y=p.y};f.h=function(x,z){var o=q.out(x,z),y=p.h(o[0],o[1]);return y>0?y/m:y};nat(f,q)}});

 /* ---------- built wonders ---------- */
 function shell(x,z,l,w,h,dir){/* one tiled vault: a curved spine from the low back to a point leaning out over the front, each side a rounded gore fanning up from one foot, glass in the mouth */
  var n=6,m=4,c=[250,249,244];function R(u){return[x+dir*l*(-.55+1.15*u+.12*u*u),h*Math.pow(sin(u*PI/2),.72),z]}function P(u,v,s){var r=R(u),b=sin(v*PI)*.17,f=[x+dir*l*(-.12+.3*u),0,z+s*w];return[lerp(f[0],r[0],v),lerp(f[1],r[1],v)+b*h*.45*u,lerp(f[2],r[2],v)+s*b*w*1.5]}
  [1,-1].forEach(function(s){for(var i=0;i<n;i++)for(var j=0;j<m;j++){var a=i/n,b=(i+1)/n,k=shade(c,(s>0?1:.9)*(i%2?1:.965));sheet(P(a,j/m,s),P(b,j/m,s),P(b,(j+1)/m,s),P(a,(j+1)/m,s),k)}});
  for(var j=0;j<m;j++){var A=P(.93,j/m,-1),B=P(.93,j/m,1),C=P(.93,(j+1)/m,1),E=P(.93,(j+1)/m,-1),g=j%2?[112,92,76]:[96,80,70];if(dir>0){G.quad(B,A,E,C,g);G.quad(A,B,C,E,g)}else{G.quad(A,B,C,E,g);G.quad(B,A,E,C,g)}}}
 function cypress(x,z,h){G.cyl(x,0,z,.015,.013,.06,5,DARKW);G.cyl(x,.04,z,.03,.045,h*.35,6,[58,92,52]);G.cyl(x,.04+h*.35,z,.045,0,h*.65,6,[70,106,58])}
 function lotus(x,z,y,r,h){/* an Angkor tower: tiers that swell and close like a bud */var c=[164,150,126],R=[1,1.06,1.02,.9,.7,.46,.2],n=R.length;for(var i=0;i<n;i++){var a=y+h*i/n;G.cyl(x,a,z,r*R[i]*1.06,r*R[i]*.98,h/n*.72,8,shade(c,.92+i*.02),PI/8);G.cyl(x,a+h/n*.7,z,r*R[i]*.9,r*(R[i+1]||.1),h/n*.32,8,shade(c,.72),PI/8)}G.cyl(x,y+h,z,r*.12,0,h*.14,5,c)}
 function pyr(x,z,r,h,c,cap){var n=G.far?9:Math.round(h*26);for(var i=0;i<n;i++){var a=r*(1-i/n),b=r*(1-(i+.9)/n);G.cyl(x,-.03+h*i/n,z,a,b,h/n+.001,4,shade(cap&&i>n*.76?[240,226,192]:c,.96+(i%3)*.035),PI/4)}}
 var WON={
  great_library:function(t){put(t,0,-.05,.1,1.35);G.box(0,-.04,0,1.0,.08,.72,STONE);G.box(0,.04,0,.9,.05,.62,WALL);G.oy+=.09*G.k;temple(.74,.46,.27,[240,230,208],[178,84,58],8);[-.42,.42].forEach(function(x){G.box(x,-.06,-.02,.16,.26,.5,[226,214,190]);G.box(x,.2,-.02,.18,.02,.54,[178,84,58]);D.windows(x-.04,x+.04,2,.0,.233,.035,.12,[92,84,82]);D.statue(x*.9,.33,-.04,1.5)});D.hedge(-.24,.4,.13);D.hedge(.24,.4,.13)},
  /* the pyramids of Giza and the Sphinx */
  pyramid_of_retention:function(t){put(t,0,0,0,1);pyr(.12,-.24,.72,.86,[222,186,126],1);pyr(-.5,.1,.42,.5,[212,176,118]);pyr(-.12,.38,.25,.29,[220,184,124]);var c=[206,168,112];put(t,.46,.44,.35,1.15);G.box(0,-.03,0,.3,.09,.1,c);G.box(-.13,-.03,.0,.08,.13,.13,c);[-.035,.035].forEach(function(z){G.box(.2,-.03,z,.14,.05,.035,c)});G.box(.13,.04,0,.07,.1,.07,shade(c,1.05));G.box(.12,.06,0,.05,.09,.12,shade(c,.86))},
  hanging_gardens:function(t){put(t,0,-.03,.08,1.35);var c=[206,184,146],q=rng("hg"),i,j,s;for(i=0;i<4;i++){var w=1.02-i*.25,d=.84-i*.2,y=-.05+i*.17,z=-.035*i,Z=z+d/2;G.box(0,y,z,w,.17,d,shade(c,.94+i*.03),[112,140,70]);arches(-w*.39,w*.39,5-i,y+.015,Z+.003,.085,.125,[104,84,62]);G.box(0,y+.155,Z,w+.02,.022,.03,shade(c,1.12));
    var n=9-i*2;for(j=0;j<n;j++){var x=lerp(-w*.44,w*.44,n>1?j/(n-1):.5)+(q()-.5)*.03;if(abs(x-.0)<.07&&i<3)continue;bush(x,y+.19,Z-.055,.045+q()*.02,shade([88,132,56],.9+q()*.25),q);if(j%2===0)sheet([x-.03,y+.06+q()*.04,Z+.012],[x+.03,y+.05+q()*.04,Z+.012],[x+.04,y+.165,Z+.018],[x-.04,y+.165,Z+.018],[82,126,54],[104,148,70])}
    for(s=-1;s<2;s+=2)for(j=0;j<3-i%2;j++)bush(s*(w/2-.05),y+.19,z+d*(.18-j*.26),.05,shade([78,122,52],.92+q()*.2),q)}
   G.oy+=.62*G.k;palm(-.05,-.12,.2);palm(.09,-.16,.24);palm(.0,-.0,.17);G.oy-=.62*G.k;for(i=0;i<3;i++){var zz=.42-.135*i;sheet([-.04,-.05+i*.17,zz+.012],[.04,-.05+i*.17,zz+.012],[.035,.12+i*.17,zz+.006],[-.035,.12+i*.17,zz+.006],[168,214,226],[214,238,242])}G.cyl(0,-.04,.5,.13,.12,.04,10,shade(c,1.05),0,1.2,.7,WATER)},
  /* Angkor Wat: a moat, a causeway, two galleries and five towers */
  the_metronome:function(t){put(t,0,0,-.04,1.3);var c=[162,150,128],d=[118,106,92],i;[[0,.44,1.2,.13],[0,-.44,1.2,.13],[.535,0,.13,.8],[-.535,0,.13,.8]].forEach(function(e){G.box(e[0],-.02,e[1],e[2],.026,e[3],[70,118,112],[82,142,142])});G.box(0,-.02,.44,.12,.04,.2,c);
   G.box(0,-.03,0,.92,.05,.72,shade(c,.92),[124,142,84]);G.box(0,-.0,.25,.09,.035,.26,c);
   function hall(w,z,y,h){[[0,z],[0,-z]].forEach(function(e){G.box(0,y,e[1],w,h,.07,c);G.gable(0,y+h,e[1],w+.02,.045,.1,d,c)});[-1,1].forEach(function(s){G.box(s*w/2,y,0,.07,h,z*2,c);var X=s*w/2,Y=y+h,Z=z;G.quad([X+.05,Y,Z],[X+.05,Y,-Z],[X,Y+.045,-Z],[X,Y+.045,Z],d);G.quad([X-.05,Y,-Z],[X-.05,Y,Z],[X,Y+.045,Z],[X,Y+.045,-Z],d)});for(var j=0;j<9;j++)G.box(lerp(-w*.44,w*.44,j/8),y+.01,z+.036,.02,h*.72,.004,[72,62,54])}
   hall(.78,.29,.02,.08);[[-.39,.29],[.39,.29],[-.39,-.29],[.39,-.29]].forEach(function(e){lotus(e[0],e[1],.02,.055,.2)});G.box(0,.02,.3,.16,.12,.11,c);G.gable(0,.14,.3,.2,.06,.14,d,c);
   G.box(0,.02,-.02,.48,.1,.38,shade(c,.96));G.oy+=.1*G.k;hall(.42,.15,.02,.06);[[-.2,.13],[.2,.13],[-.2,-.17],[.2,-.17]].forEach(function(e){lotus(e[0],e[1]-.0,.04,.06,.3)});G.box(0,.02,-.02,.2,.12,.18,c);lotus(0,-.02,.1,.085,.46);
   put(t,0,0,0,1.15);[[-.62,.5],[.6,.52],[.68,-.1],[-.7,-.05],[-.5,-.62]].forEach(function(e,i){palm(e[0],e[1],.26+i%3*.05)})},
  /* the Colossus, in the manner of the Statue of Liberty: a robed giant in green copper on a tall pedestal,
     rays round the head, a gilt flame held high, a tablet in the other arm */
  colossus:function(t){put(t,0,0,-.04,1.3);var q=rng("co"),i,a,far=G.far,s0=[216,204,178],s1=[190,176,150];
   /* the star-shaped fort, then the pedestal with its open gallery */
   G.box(0,-.1,0,.52,.15,.52,s1,s0);G.cyl(0,-.1,0,.367,.36,.15,4,s1,0,1,1,s0);
   G.box(0,.05,0,.34,.03,.34,s0);G.cyl(0,.08,0,.212,.178,.15,4,s0,PI/4);G.box(0,.23,0,.275,.022,.275,shade(s0,1.05));
   G.box(0,.252,0,.205,.1,.205,shade(s1,.82));for(i=0;i<4;i++){var gx=[-1,1,1,-1][i],gz=[1,1,-1,-1][i];G.box(gx*.098,.252,gz*.098,.045,.1,.045,s0)}
   if(!far){[-.038,0,.038].forEach(function(x){G.cyl(x,.252,.112,.0085,.0075,.1,7,s0);G.cyl(.112,.252,x,.0085,.0075,.1,7,s0);G.cyl(-.112,.252,x,.0085,.0075,.1,7,s0)});G.box(0,.08,.143,.05,.075,.012,[84,70,58]);[[-.3,.3],[.3,.3]].forEach(function(p){D.lamp(p[0],p[1])})}
   G.box(0,.352,0,.262,.024,.262,shade(s0,1.05));G.box(0,.376,0,.2,.028,.2,s0);
   G.tex=9;var V0=[44,84,78],V1=[96,152,136],V2=[172,214,194],Y=.404;
   function cu(u,w,f){var k=w[1]*.4+w[2]*.42-w[0]*.2+(f||0)*.38;return k>0?mixc(V1,V2,min(1,k*1.1)):mixc(V1,V0,min(1,-k*1.35))}
   function gilt(u,w){return mixc([206,142,44],[255,220,120],min(1,max(0,.35+w[1]*.4+w[2]*.4)))}
   /* the long gown, one straight fall from shoulders to feet */
   tube([[0,Y,.004,.112,.1,.075],[0,Y+.03,.004,.105,.094,.075],[0,Y+.16,.003,.095,.083,.07],[0,Y+.3,.002,.087,.073,.05],[0,Y+.42,0,.081,.064,.03],[0,Y+.5,0,.08,.058,.02],[0,Y+.545,-.001,.075,.052],[0,Y+.57,-.002,.055,.042],[0,Y+.585,-.002,.032,.031],[0,Y+.625,0,.024,.026]],far?8:48,cu);
   /* the mantle over it, its hem falling lower on the tablet side */
   tube([[.004,Y+.2,.004,.108,.095,.05,-.075],[.004,Y+.3,.004,.1,.085,.045,-.05],[.003,Y+.4,.003,.091,.073,.035,-.03],[.001,Y+.49,.001,.086,.063,.02,-.01],[0,Y+.545,0,.08,.056],[0,Y+.574,-.002,.054,.043]],far?8:40,cu);
   /* a thick fold from the shoulder down across the front */
   tube([[.07,Y+.565,.012,.02,.01],[.045,Y+.53,.05,.029,.01,.2],[.005,Y+.455,.068,.036,.01,.25],[-.04,Y+.375,.073,.038,.01,.25],[-.082,Y+.3,.05,.03,.01,.2],[-.1,Y+.262,.02,.014,.008]],16,cu,[0,1,0]);
   /* head and hair, the diadem and seven rays */
   tube([[0,Y+.606,.006,.013,.014],[0,Y+.62,.01,.026,.029],[0,Y+.645,.008,.034,.037],[0,Y+.67,.004,.037,.04],[0,Y+.695,0,.034,.038],[0,Y+.712,-.003,.022,.026],[0,Y+.72,-.004,.004,.005]],far?6:14,cu);
   tube([[0,Y+.615,-.026,.02,.016],[0,Y+.64,-.022,.036,.028],[0,Y+.672,-.016,.042,.034],[0,Y+.7,-.012,.034,.032],[0,Y+.715,-.01,.01,.012]],far?5:12,function(u,w){return shade(cu(u,w),.84)});
   if(!far){G.box(0,Y+.65,.0425,.008,.019,.01,V2);[-1,1].forEach(function(s){G.box(s*.0145,Y+.664,.0395,.013,.0045,.004,mixc(V0,V1,.45))});G.box(0,Y+.634,.041,.013,.003,.003,mixc(V0,V1,.45))}
   tube([[0,Y+.678,.001,.043,.046],[0,Y+.69,.001,.046,.049],[0,Y+.703,0,.045,.048]],far?7:18,cu);
   for(i=0;i<7;i++){a=.2+i*(PI-.4)/6;var c=cos(a),e=sin(a);D.limb([c*.036,Y+.698+e*.02,.006],[c*.112,Y+.702+e*.108,-.004],.0085,.0012,V2,far?3:5)}
   /* the arm held high: a loose sleeve to the elbow, then the torch */
   tube([[-.05,Y+.535,0,.032,.034],[-.078,Y+.565,.002,.036,.036],[-.099,Y+.62,.004,.032,.033],[-.112,Y+.672,.006,.029,.03],[-.114,Y+.684,.006,.02,.02]],far?5:12,cu);
   tube([[-.112,Y+.665,.006,.02,.02],[-.118,Y+.73,.01,.018,.018],[-.12,Y+.79,.014,.013,.013],[-.12,Y+.812,.015,.017,.016],[-.12,Y+.834,.016,.012,.011]],far?5:9,cu);
   G.cyl(-.12,Y+.775,.016,.006,.011,.08,8,V1);G.cyl(-.12,Y+.852,.016,.012,.034,.022,12,V1);G.cyl(-.12,Y+.874,.016,.037,.037,.008,12,V2);if(!far)G.ring(-.12,Y+.882,.016,.031,.035,.012,12,V1);
   tube([[-.12,Y+.88,.016,.014,.014],[-.12,Y+.9,.016,.025,.025],[-.118,Y+.925,.016,.022,.022],[-.122,Y+.952,.016,.012,.012],[-.118,Y+.985,.016,.001,.001]],far?5:10,gilt);
   /* the other arm bent round the tablet */
   tube([[.05,Y+.535,0,.032,.034],[.082,Y+.52,.002,.034,.036],[.108,Y+.46,.006,.031,.034],[.117,Y+.41,.014,.031,.034],[.114,Y+.385,.034,.027,.028],[.106,Y+.378,.056,.024,.024]],far?5:12,cu);
   tube([[.11,Y+.38,.045,.016,.016],[.1,Y+.383,.082,.013,.013],[.094,Y+.388,.104,.012,.012]],8,cu);
   (function(o,u,v,n){function p(a,b,c){return[0,1,2].map(function(i){return o[i]+u[i]*a+v[i]*b+n[i]*c})}var C=V2,E=V1;
    G.quad(p(-1,-1,1),p(1,-1,1),p(1,1,1),p(-1,1,1),C);G.quad(p(1,-1,-1),p(-1,-1,-1),p(-1,1,-1),p(1,1,-1),E);G.quad(p(1,-1,1),p(1,-1,-1),p(1,1,-1),p(1,1,1),E);G.quad(p(-1,-1,-1),p(-1,-1,1),p(-1,1,1),p(-1,1,-1),E);G.quad(p(-1,1,1),p(1,1,1),p(1,1,-1),p(-1,1,-1),V2);
    if(!far)[.45,.1,-.25].forEach(function(b){G.quad(p(-.6,b-.06,1.15),p(.6,b-.06,1.15),p(.6,b+.06,1.15),p(-.6,b+.06,1.15),V0)})})([.108,Y+.445,.088],[.036,.006,-.02],[.012,.066,-.018],[.005,.002,.009]);
   G.tex=7},
  /* Delphi: the round tholos with its tiled roof, a small treasury and cypresses */
  oracle_of_recall:function(t){var c=[228,216,190],i,a;put(t,.16,.02,0,1.4);[[.38,.05],[.34,.09],[.3,.13]].forEach(function(e,i){G.cyl(0,-.04,0,e[0],e[0]-.01,e[1],20,shade(c,.88+i*.05))});G.cyl(0,.09,0,.17,.17,.3,14,shade(c,.84));G.box(0,.09,.165,.08,.2,.02,[96,70,52]);for(i=0;i<12;i++){a=i*PI/6+PI/12;G.cyl(cos(a)*.255,.09,sin(a)*.255,.021,.017,.28,6,c);G.box(cos(a)*.255,.365,sin(a)*.255,.05,.018,.05,c)}
   G.ring(0,.38,0,.2,.29,.045,20,c);G.cyl(0,.425,0,.315,.02,.2,20,[188,98,66]);G.cyl(0,.61,0,.03,.012,.05,6,c);
   put(t,-.5,-.22,.5,1);temple(.36,.44,.22,c,[188,98,66],4);put(t,-.38,.4,0,1);[[0,.0,.26],[.14,.03,.17],[-.13,.05,.1]].forEach(function(e){G.box(e[0],-.03,e[1],.08,.05,.08,shade(c,.9));G.cyl(e[0],.02,e[1],.026,.022,e[2],7,c)});
   put(t,0,0,0,1.2);[[-.12,-.52],[.5,-.36],[.6,.18],[-.62,.12],[.28,-.56]].forEach(function(e,i){cypress(e[0],e[1],.42+i%2*.1)})},
  big_ben:function(t){put(t,.12,-.02,.12,1.35);var c=[222,196,140],d=[178,148,98],i;G.box(-.18,-.04,-.02,.98,.06,.44,STONE);G.box(-.38,-.03,-.02,.56,.27,.3,c);G.gable(-.38,.24,-.02,.6,.1,.33,SLATE,c);windows(-.6,-.16,7,.04,.132,.035,.15,[96,84,70]);for(i=0;i<5;i++){G.box(-.64+i*.13,-.03,.137,.022,.33,.022,d);G.cyl(-.64+i*.13,.3,.137,.016,0,.05,4,d)}G.box(-.66,-.03,-.08,.15,.46,.15,c);[-.06,.06].forEach(function(x){[-.06,.06].forEach(function(z){G.cyl(-.66+x,.43,-.08+z,.018,0,.08,4,d)})});
   G.box(.05,.02,0,.24,.74,.24,c);[-.1,.0,.1].forEach(function(x){G.box(.05+x,.04,.122,.02,.7,.008,d);G.box(.172,.04,x,.008,.7,.02,d)});G.box(.05,.76,0,.29,.2,.29,shade(c,1.04));G.box(.05,.74,0,.32,.025,.32,d);G.box(.05,.96,0,.31,.02,.31,d);disc(.05,.86,.147,.085,16,[196,160,84]);disc(.05,.86,.149,.074,16,[246,244,232]);bar([.05,.86,.153],[.05,.92,.153],.005,INK);bar([.05,.86,.153],[.09,.85,.153],.005,INK);G.box(.05,.98,0,.2,.08,.2,c);[-.135,.135].forEach(function(x){[-.135,.135].forEach(function(z){G.box(.05+x,.97,z,.03,.05,.03,c);G.cyl(.05+x,1.02,z,.02,0,.07,4,GOLD)});G.box(.05+x*.93,.77,.146,.012,.18,.006,GOLD)});[.775,.945].forEach(function(y){G.box(.05,y,.146,.25,.01,.006,GOLD)});G.hip(.05,1.06,0,.28,.22,.28,[84,98,112]);G.cyl(.05,1.25,0,.01,0,.12,4,GOLD)},
  /* Stanford University: a sandstone quad with red roofs, a bell tower and palms */
  helix_institute:function(t){put(t,0,0,.14,1.4);var c=[226,192,134],r=[190,82,54];G.box(0,-.05,.02,1.06,.05,.84,[206,190,152],[150,174,92]);
   [[0,-.3,.9,.18],[-.4,.02,.18,.5],[.4,.02,.18,.5]].forEach(function(b){G.box(b[0],0,b[1],b[2],.17,b[3],c);if(b[2]>b[3])D.pitched(b[0],.17,b[1],b[2]+.06,.1,b[3]+.08,r,c,0,0);else{var X=b[2]/2+.04,Z=b[3]/2+.03,y=.17;G.quad([b[0]+X,y,b[1]+Z],[b[0]+X,y,b[1]-Z],[b[0],y+.1,b[1]-Z],[b[0],y+.1,b[1]+Z],r,shade(r,.85));G.quad([b[0]-X,y,b[1]-Z],[b[0]-X,y,b[1]+Z],[b[0],y+.1,b[1]+Z],[b[0],y+.1,b[1]-Z],r,shade(r,.85));G.tri([b[0]-X,y,b[1]+Z],[b[0]+X,y,b[1]+Z],[b[0],y+.1,b[1]+Z],c)}});
   arches(-.28,.28,7,.0,-.207,.06,.13,[112,84,58]);arches(-.4,-.4,1,0,.273,.08,.13,[112,84,58]);arches(.4,.4,1,0,.273,.08,.13,[112,84,58]);
   G.box(0,0,-.32,.24,.3,.24,shade(c,1.05));D.pitched(0,.3,-.32,.28,.14,.3,r,c,0,0);if(!G.far)[.12,.3,.48].forEach(function(y){G.box(.27,y,-.263,.05,.09,.004,[112,84,58])});disc(0,.24,-.198,.045,10,[96,140,176]);
   G.box(.27,0,-.34,.15,.62,.15,shade(c,1.04));G.box(.27,.62,-.34,.18,.03,.18,shade(c,.9));G.box(.27,.65,-.34,.12,.1,.12,c);G.dome(.27,.75,-.34,.08,.08,10,r,3);G.cyl(.27,.82,-.34,.01,0,.09,4,GOLD);
   palm(-.13,.18,.28);palm(.13,.18,.26);palm(-.13,.36,.24);palm(.13,.36,.27);G.cyl(0,0,.05,.07,.07,.03,10,STONE,0,1,1,WATER)},
  /* the Colosseum: three rows of arches, the outer wall standing only at the back */
  grand_forum:function(t){put(t,0,0,0,1.4);var c=[222,202,162],i,n=26,k=.8;function rg(ri,ro,y,h,col,a0,a1,m){for(var i=0;i<m;i++){var a=a0+i*(a1-a0)/m,b=a0+(i+1)*(a1-a0)/m,A=[cos(a),-sin(a)*k],Bq=[cos(b),-sin(b)*k],Y=y+h;G.quad([A[0]*ro,y,A[1]*ro],[Bq[0]*ro,y,Bq[1]*ro],[Bq[0]*ro,Y,Bq[1]*ro],[A[0]*ro,Y,A[1]*ro],col,shade(col,.82));G.quad([Bq[0]*ri,y,Bq[1]*ri],[A[0]*ri,y,A[1]*ri],[A[0]*ri,Y,A[1]*ri],[Bq[0]*ri,Y,Bq[1]*ri],shade(col,.9),shade(col,.7));G.quad([A[0]*ro,Y,A[1]*ro],[Bq[0]*ro,Y,Bq[1]*ro],[Bq[0]*ri,Y,Bq[1]*ri],[A[0]*ri,Y,A[1]*ri],shade(col,1.06));
     if(i===0||i===m-1){var e=i?Bq:A,f=i?1:-1;sheet([e[0]*ri,y,e[1]*ri],[e[0]*ro,y,e[1]*ro],[e[0]*ro,Y,e[1]*ro],[e[0]*ri,Y,e[1]*ri],shade(col,.86))}}}
   for(i=0;i<4;i++)rg(.2+i*.05,.25+i*.05,-.04,.09+i*.055,shade(c,.9+i*.03),0,2*PI,n);rg(.4,.46,-.04,.3,c,0,2*PI,n);rg(.46,.5,-.04,.47,shade(c,1.04),-.25,3.0,14);G.cyl(0,-.04,0,.2,.2,.045,18,[214,184,132],0,1,k);[-.09,-.03,.03,.09].forEach(function(z){G.box(0,.004,z,.32,.006,.012,[150,122,86])});
   function holes(r,y,a0,a1,m,h){for(var j=0;j<m;j++){var a=a0+(j+.5)*(a1-a0)/m,x=cos(a)*r,z=-sin(a)*r*k,nx=cos(a)*k,nz=-sin(a),l=hyp(nx,nz),tx=-nz/l*.026,tz=nx/l*.026;sheet([x+tx,y,z+tz],[x-tx,y,z-tz],[x-tx,y+h,z-tz],[x+tx,y+h,z+tz],[92,72,56])}}
   var w=.46*cos(PI/n)+.006;holes(w,.0,3.0,6.03,15,.1);holes(w,.14,3.0,6.03,15,.09);w=.5*cos(1.625/7)+.012;[0,.15,.3].forEach(function(y){holes(.505,y,-.25,3.0,14,.09)});rg(.4,.468,.115,.016,shade(c,1.1),0,2*PI,n);if(!G.far){for(i=0;i<16;i++){var a=3+i*3.03/15,x=cos(a)*.462,z=-sin(a)*.462*k;D.limb([x,-.04,z],[x,.255,z],.0085,.0085,shade(c,1.06),6)}for(i=0;i<15;i++){a=-.25+i*3.25/14;x=cos(a)*.504;z=-sin(a)*.504*k;D.limb([x,-.04,z],[x,.42,z],.0085,.0085,shade(c,1.06),6)}rg(.455,.512,.12,.012,shade(c,1.08),-.25,3.0,14);rg(.455,.512,.27,.012,shade(c,1.08),-.25,3.0,14);rg(.452,.516,.42,.02,shade(c,1.08),-.25,3.0,14)}},
  /* the space centre: a rocket on its pad, the red tower and the assembly building */
  mappa_mundi:function(t){var q=rng("ks"),w=[240,242,244],k=[46,50,58],r=[196,72,50],i;put(t,-.42,-.34,0,1.25);G.box(0,-.03,0,.52,.52,.42,[214,218,222]);G.box(0,.49,0,.54,.02,.44,[176,184,192]);[-.12,.12].forEach(function(x){G.box(x,-.03,.212,.1,.44,.004,[132,144,158])});G.box(0,.1,.212,.05,.3,.004,[70,104,160]);if(!G.far){for(i=0;i<5;i++)G.box(0,.07+i*.09,.211,.52,.004,.003,[176,184,192]);[-.255,.255].forEach(function(x){G.box(x,-.03,.211,.012,.52,.006,[176,184,192])})}var tx=G.tex;G.tex=0;for(i=0;i<7;i++)G.box(-.205,.32+i*.0165,.215,.07,.0165,.002,i%2?[240,240,240]:[196,52,48]);G.box(-.22,.385,.217,.036,.05,.002,[44,66,130]);D.disc(.2,.4,.2155,.045,16,[44,84,170]);D.disc(.2,.4,.217,.03,12,[240,242,244]);G.tex=tx;D.block(.36,-.03,.04,.2,.2,.3,[226,228,230],2);D.windows(.3,.42,3,.06,.193,.035,.05,[84,130,164]);
   put(t,.32,.08,0,1.4);G.cyl(0,-.05,0,.36,.3,.09,8,[172,170,164],PI/8);G.box(0,.04,0,.24,.035,.24,[110,114,122]);
   G.tex=9;G.cyl(.02,.07,0,.075,.075,.34,14,w);G.cyl(.02,.17,0,.0765,.0765,.03,14,k);G.cyl(.02,.41,0,.075,.055,.05,14,k);G.cyl(.02,.46,0,.055,.055,.2,14,w);G.cyl(.02,.52,0,.0565,.0565,.025,14,k);G.cyl(.02,.66,0,.055,.032,.06,12,w);G.cyl(.02,.72,0,.032,.008,.08,10,[214,218,224]);G.cyl(.02,.8,0,.005,.003,.09,4,k);for(i=0;i<4;i++){var a=i*PI/2+PI/4;sheet([.02+cos(a)*.07,.07,sin(a)*.07],[.02+cos(a)*.13,.06,sin(a)*.13],[.02+cos(a)*.1,.13,sin(a)*.1],[.02+cos(a)*.07,.16,sin(a)*.07],k)}G.tex=0;
   [[-.05,-.05],[.05,-.05],[-.05,.05],[.05,.05]].forEach(function(e){bar([-.17+e[0],.05,e[1]],[-.17+e[0],.86,e[1]],.009,r)});for(i=0;i<8;i++){var y=.1+i*.1;[-.05,.05].forEach(function(z){bar([-.22,y,z],[-.12,y,z],.006,r);bar([-.22,y,z],[-.12,y+.1,z],.005,r)});[-.22,-.12].forEach(function(x){bar([x,y,-.05],[x,y,.05],.006,r)})}[.34,.54,.7].forEach(function(y){G.box(-.075,y,0,.1,.022,.03,r)});G.box(-.17,.86,0,.13,.015,.13,shade(r,.8));bar([-.17,.87,0],[-.17,1.0,0],.006,r);
   G.tex=7;put(t,.66,-.44,0,1.2);G.cyl(0,-.02,0,.02,.016,.3,6,w);G.blob(0,.34,0,.075,.8,w,q,0,1);put(t,-.35,.4,0,1.1);G.cyl(0,-.02,0,.16,.15,.03,12,[150,170,96],0,1.4,.6,[84,150,172])},
  /* the Opera House on its point in the harbour: a granite podium with broad steps, two rows of shells side by side and the small restaurant pair */
  sydney_opera_house:function(t){put(t,0,0,-.52,1.45);var q=rng("so"),i;G.cyl(0,-.06,0,.565,.555,.085,24,[186,176,158],0,1,1,WATER);
   G.box(.02,-.02,0,.86,.075,.5,[204,176,146]);G.box(.04,.055,0,.78,.05,.44,[218,192,162]);for(i=0;i<5;i++)G.box(-.42-.018*i,-.02,0,.05,.115-.022*i,.42,shade([222,198,170],1-.02*i));
   windows(-.3,.38,11,.0,.252,.034,.035,[92,84,82]);G.box(.45,.0,0,.04,.06,.34,[120,108,100]);G.oy+=.1*G.k;
   [[.115,1,0],[-.125,.86,.02]].forEach(function(r){var z=r[0],k=r[1],x=r[2];shell(x-.25,z,.19*k,.1*k,.19*k,-1);shell(x-.09,z,.27*k,.125*k,.37*k,1);shell(x+.1,z,.23*k,.115*k,.28*k,1);shell(x+.27,z,.18*k,.095*k,.18*k,1)});
   
   G.oy-=.1*G.k;[[.12,.42,.5],[-.2,-.42,2.4]].forEach(function(b){G.box(b[0],.02,b[1],.07,.02,.026,[240,240,236]);G.box(b[0],.04,b[1],.035,.018,.018,[72,120,90])})},
  pentagon:function(t,r,o){put(t,0,0,.0,1.4);var c=[222,214,196],q=rng("pg");G.cyl(0,-.05,0,.6,.58,.04,5,[150,150,146],PI/2);[[.5,.58],[.36,.44],[.23,.3]].forEach(function(p,i){G.ring(0,-.02,0,p[0],p[1],.18-i*.012,5,c,PI/2,PI/2+2*PI);G.ring(0,.16-i*.012,0,p[0]+.02,p[1]-.02,.012,5,[150,146,138],PI/2,PI/2+2*PI)});G.cyl(0,-.02,0,.22,.22,.025,5,[110,154,72],PI/2);if(!G.far)for(var f=0;f<5;f++){var A=PI/2+f*2*PI/5,E=A+2*PI/5,A1=[cos(A)*.5825,-sin(A)*.5825],E1=[cos(E)*.5825,-sin(E)*.5825];if(A1[1]+E1[1]<0)continue;for(var u=0;u<13;u++)for(var v=0;v<3;v++){var P=function(m){return[lerp(A1[0],E1[0],m),lerp(A1[1],E1[1],m)]},p0=P((u+.95)/14.6),p1=P((u+1.45)/14.6),y0=.005+v*.05;sheet([p0[0],y0,p0[1]],[p1[0],y0,p1[1]],[p1[0],y0+.03,p1[1]],[p0[0],y0+.03,p0[1]],[92,100,112])}}for(var i=0;i<5;i++){var a=PI/2+i*2*PI/5;bar([cos(a)*.24,.1,-sin(a)*.24],[cos(a)*.54,.1,-sin(a)*.54],.03,c);bush(cos(a+.6)*.12,.05,sin(a+.6)*.12,.045,null,q)}G.k*=.7;flag(0,.0,0,.4,o)},
  /* a station on the line, which runs right across the tile */
  transcontinental_railway:function(t){put(t,0,.36,0,1.3);var q=rng("tr"),i,dk=[48,52,62],rd=[168,58,48],E=.665;G.box(0,-.06,0,E*2,.05,.25,[150,138,122]);for(i=-10;i<=10;i++)G.box(i*.064,-.012,0,.028,.012,.2,DARKW);[-.06,.06].forEach(function(z){G.box(0,0,z,E*2,.012,.014,[170,174,180])});
   function wheels(x,n,rr){for(var i=0;i<n;i++)[-.072,.072].forEach(function(z){disc(x+i*rr*2.2,.01+rr,z+(z>0?.006:-.006),rr,9,[70,66,68])})}
   G.tex=9;wheels(-.36,3,.038);G.box(-.28,.06,0,.4,.03,.13,rd);for(i=0;i<10;i++){var a=i*2*PI/10,b=(i+1)*2*PI/10,y=.155,R=.066;G.quad([-.48,y+sin(a)*R,cos(a)*R],[-.2,y+sin(a)*R,cos(a)*R],[-.2,y+sin(b)*R,cos(b)*R],[-.48,y+sin(b)*R,cos(b)*R],dk);G.tri([-.48,y,0],[-.48,y+sin(a)*R,cos(a)*R],[-.48,y+sin(b)*R,cos(b)*R],[120,124,132])}G.cyl(-.42,.21,0,.022,.04,.11,8,dk);G.dome(-.31,.215,0,.03,.04,8,[196,150,70],2);G.box(-.14,.07,0,.14,.18,.16,rd);G.box(-.14,.25,0,.18,.02,.2,dk);G.box(-.14,.16,.082,.07,.06,.004,[250,220,140]);G.quad([-.57,.0,.07],[-.57,.0,-.07],[-.5,.08,-.05],[-.5,.08,.05],rd);smoke(-.42,.36,0,.9,q,[226,226,230]);
   G.tex=7;[.1,.375].forEach(function(x,i){wheels(x-.07,2,.032);G.box(x,.06,0,.24,.15,.15,[128,84,58]);G.box(x,.21,0,.26,.02,.17,dk);windows(x-.07,x+.07,3,.12,.077,.045,.05,[250,220,140])});
   var B=[206,146,108];G.box(0,-.05,-.27,1.0,.07,.2,[196,184,160]);G.box(0,-.05,-.47,.74,.26,.24,B);D.pitched(0,.21,-.47,.8,.12,.3,SLATE,B,6,0);windows(-.3,.3,7,.04,-.348,.05,.11,[250,226,160]);G.box(0,-.05,-.45,.2,.46,.24,shade(B,1.05));G.hip(0,.41,-.45,.27,.14,.3,SLATE);disc(0,.32,-.327,.05,14,[246,244,232]);bar([0,.32,-.322],[0,.355,-.322],.004,INK);bar([0,.32,-.322],[.022,.32,-.322],.004,INK);
   [-.44,-.26,.26,.44].forEach(function(x){G.cyl(x,.02,-.2,.01,.01,.17,5,dk)});sheet([-.5,.18,-.17],[.5,.18,-.17],[.5,.22,-.35],[-.5,.22,-.35],[120,140,132])},
  /* the observatory on Greenwich hill: brick, white stone, an onion dome and the red time ball */
  meridian_observatory:function(t){put(t,0,-.02,.0,1.35);var b=[176,96,72],w=WHITE;G.box(0,-.05,.02,1.06,.05,.72,[186,176,152],[128,152,84]);D.block(-.22,0,-.04,.42,.3,.34,b,2,w);G.box(-.22,.3,-.04,.45,.025,.37,w);windows(-.34,-.1,3,.05,.132,.05,.16,[226,232,238]);G.box(-.38,.32,-.04,.1,.12,.1,b);G.box(-.06,.32,-.04,.1,.12,.1,b);G.dome(-.38,.44,-.04,.06,.07,8,SLATE,3);G.dome(-.06,.44,-.04,.06,.07,8,SLATE,3);G.cyl(-.38,.5,-.04,.007,.006,.2,4,w);G.blob(-.38,.63,-.04,.04,1,[214,60,48],rng("tb"),0);
   G.cyl(.28,-.0,-.04,.21,.2,.28,12,b);G.ring(.28,.27,-.04,.17,.225,.03,12,w);if(!G.far)for(var e=0;e<12;e++){var ea=(e+.5)*PI/6+.26;D.limb([.28+cos(ea)*.203,0,-.04+sin(ea)*.203],[.28+cos(ea)*.2,.27,-.04+sin(ea)*.2],.011,.011,w,5)}D.doorway(-.22,.0,.133,.05,.13);[[.2,.29],[.225,.35],[.215,.42],[.17,.49],[.1,.55],[.03,.59]].forEach(function(e,i,L){if(L[i+1])G.cyl(.28,e[1],-.04,e[0],L[i+1][0],L[i+1][1]-e[1],14,shade([150,166,160],.94+i*.03))});bar([.31,.42,.08],[.4,.56,.24],.024,INK);G.box(.0,.0,.3,.018,.008,.36,[196,160,84]);G.box(.04,0,-.04,.16,.18,.22,w)},
  other:function(t){D.B.other(t);G.box(0,.42,0,.05,.08,.05,GOLD)}
 };
 /* wonders that stand in open country: no town or paving round them.
    g: the ground's colour and how strongly; trees: how many and what kind */
 var OPEN={sydney_opera_house:{g:[[150,160,112],.45],trees:0,kind:"round"},pyramid_of_retention:{g:[[216,182,122],.85],trees:4,kind:"palm"},the_metronome:{g:[[118,134,74],.55],trees:12,kind:"round"},oracle_of_recall:{g:[[158,152,102],.55],trees:9,kind:"olive"},mappa_mundi:{g:[[150,160,106],.5],trees:4,kind:"round"},meridian_observatory:{g:[[128,152,82],.55],trees:10,kind:"round"}};
 return{WON:WON,NAT:NAT,SHAPE:SHAPE,OPEN:OPEN,plan:plan}};
})();
