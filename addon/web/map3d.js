/* Realm Empires -- a small WebGL2 renderer for the tilted map: a sun with shadows,
   water, borders, clouds, haze. No library. The map comes in blocks ("chunks"); only those
   on screen are drawn. It draws only when asked: nothing runs while idle.
   world3d.js builds the blocks from the game's state; app.js calls both. */
(function(){
var M3=window.M3={};
/* ---------- maths ---------- */
function mul(a,b){var o=new Float32Array(16);for(var c=0;c<4;c++)for(var r=0;r<4;r++)o[c*4+r]=a[r]*b[c*4]+a[4+r]*b[c*4+1]+a[8+r]*b[c*4+2]+a[12+r]*b[c*4+3];return o}
function sub(a,b){return[a[0]-b[0],a[1]-b[1],a[2]-b[2]]}function cross(a,b){return[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]}
function dot(a,b){return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]}function norm(a){var l=Math.hypot(a[0],a[1],a[2])||1;return[a[0]/l,a[1]/l,a[2]/l]}
function look(e,t,u){var z=norm(sub(e,t)),x=norm(cross(u,z)),y=cross(z,x);return new Float32Array([x[0],y[0],z[0],0,x[1],y[1],z[1],0,x[2],y[2],z[2],0,-dot(x,e),-dot(y,e),-dot(z,e),1])}
function persp(f,a,n,r){var t=1/Math.tan(f/2);return new Float32Array([t/a,0,0,0,0,t,0,0,0,0,(r+n)/(n-r),-1,0,0,2*r*n/(n-r),0])}
function ortho(w,h,n,f){return new Float32Array([1/w,0,0,0,0,1/h,0,0,0,0,-2/(f-n),0,0,0,-(f+n)/(f-n),1])}
M3.v={mul:mul,sub:sub,cross:cross,dot:dot,norm:norm};
/* ---------- mesh builder ---------- */
function Mesh(){this.cap=1<<13;this.n=0;this.buf=new ArrayBuffer(this.cap*20);this.f=new Float32Array(this.buf);this.i8=new Int8Array(this.buf);this.u8=new Uint8Array(this.buf);
 this.ox=0;this.oy=0;this.oz=0;this.c=1;this.s=0;this.k=1;this.lit=1;this.m=0;this.tex=0/* what plain shapes are made of: 0 plain, 7 built things, 8 natural rock, 9 metal */}
Mesh.prototype={
 /* takes everything from vertex a on out of another mesh */
 take:function(o,a){var n=o.n-a;if(n<=0)return;while(this.n+n>this.cap)this.cap*=2;if(this.buf.byteLength<this.cap*20){var b=new ArrayBuffer(this.cap*20);new Uint8Array(b).set(this.u8);this.buf=b;this.f=new Float32Array(b);this.i8=new Int8Array(b);this.u8=new Uint8Array(b)}this.u8.set(new Uint8Array(o.buf,a*20,n*20),this.n*20);this.n+=n;o.n=a},
 /* puts what the volcano painter draws (materials 10 and 11) last; returns how many of the vertices that is */
 volcanoLast:function(){var i,j,a,b,k=0,n=this.n,u=this.u8,q=this.i8;for(i=0;i<n;i+=3)if(q[i*20+15]>9)k+=3;if(!k||k===n)return k;var t=new Uint8Array(k*20);
  for(i=j=a=0;i<n;i+=3){b=i*20;if(q[b+15]>9){t.set(u.subarray(b,b+60),a);a+=60}else{if(j!==b)u.copyWithin(j,b,b+60);j+=60}}u.set(t,j);return k},
 at:function(x,y,z,rot,k){this.mir=0;this.ox=x;this.oy=y;this.oz=z;this.c=Math.cos(rot||0);this.s=Math.sin(rot||0);this.k=k||1;return this},
 w:function(p){var x=(this.mir?-p[0]:p[0])*this.k,z=p[2]*this.k;return[this.ox+x*this.c+z*this.s,this.oy+p[1]*this.k,this.oz-x*this.s+z*this.c]},
 raw:function(p,n,c,a,m){if(this.dye)c=this.dye(c);if(this.n>=this.cap){this.cap*=2;var b=new ArrayBuffer(this.cap*20);new Uint8Array(b).set(this.u8);this.buf=b;this.f=new Float32Array(b);this.i8=new Int8Array(b);this.u8=new Uint8Array(b)}
  var i=this.n*5,j=this.n*20;this.f[i]=p[0];this.f[i+1]=p[1];this.f[i+2]=p[2];this.i8[j+12]=n[0]*127;this.i8[j+13]=n[1]*127;this.i8[j+14]=n[2]*127;this.i8[j+15]=m||this.tex;
  this.u8[j+16]=Math.max(0,Math.min(255,c[0]));this.u8[j+17]=Math.max(0,Math.min(255,c[1]));this.u8[j+18]=Math.max(0,Math.min(255,c[2]));this.u8[j+19]=Math.max(0,Math.min(1,a))*255;this.n++},
 tri:function(a,b,c,col,cb,cc){a=this.w(a);b=this.w(b);c=this.w(c);var n=norm(this.mir?cross(sub(c,a),sub(b,a)):cross(sub(b,a),sub(c,a)));var m=this.m;this.raw(a,n,col,this.lit,m);this.raw(b,n,cb||col,this.lit,m);this.raw(c,n,cc||col,this.lit,m)},
 quad:function(a,b,c,d,col,low){/* a,b low edge; c,d high */low=low||col;this.tri(a,b,c,low,low,col);this.tri(a,c,d,low,col,col)},
 /* far: the same shapes with fewer sides, for the zoomed-out map; what would be under a pixel or two is left out */
 far:false,
 box:function(x,y,z,w,h,d,col,top){if(this.far&&Math.max(w,h,d)*this.k<.07)return;var X=w/2,Z=d/2,Y=y+h,lo=shade(col,.72);
  this.quad([x-X,y,z+Z],[x+X,y,z+Z],[x+X,Y,z+Z],[x-X,Y,z+Z],col,lo);this.quad([x+X,y,z-Z],[x-X,y,z-Z],[x-X,Y,z-Z],[x+X,Y,z-Z],col,lo);
  this.quad([x+X,y,z+Z],[x+X,y,z-Z],[x+X,Y,z-Z],[x+X,Y,z+Z],col,lo);this.quad([x-X,y,z-Z],[x-X,y,z+Z],[x-X,Y,z+Z],[x-X,Y,z-Z],col,lo);
  this.quad([x-X,Y,z+Z],[x+X,Y,z+Z],[x+X,Y,z-Z],[x-X,Y,z-Z],top||col)},
 gable:function(x,y,z,w,h,d,col,wall){var X=w/2,Z=d/2,o=.0;/* ridge along x */
  this.quad([x-X,y,z+Z],[x+X,y,z+Z],[x+X-o,y+h,z],[x-X+o,y+h,z],col,shade(col,.85));this.quad([x+X,y,z-Z],[x-X,y,z-Z],[x-X+o,y+h,z],[x+X-o,y+h,z],col,shade(col,.85));
  this.tri([x+X*.94,y,z+Z*.9],[x+X*.94,y,z-Z*.9],[x+X*.94,y+h*.93,z],wall||col);this.tri([x-X*.94,y,z-Z*.9],[x-X*.94,y,z+Z*.9],[x-X*.94,y+h*.93,z],wall||col)},
 hip:function(x,y,z,w,h,d,col){this.cyl(x,y,z,.7071,0,h,4,col,Math.PI/4,w,d)},
 cyl:function(x,y,z,r0,r1,h,n,col,rot,sx,sz,cap){rot=rot||0;sx=sx||1;sz=sz||1;if(this.far){var big=Math.max(r0*Math.max(sx,sz),r1)*this.k;if(big<.036&&h*this.k<.2||big<.012)return;n=Math.min(n,big<.06?3:big<.16?4:6)}var lo=shade(col,.75);for(var i=0;i<n;i++){var a=rot+i*6.28318/n,b=rot+(i+1)*6.28318/n,ca=Math.cos(a)*sx,sa=-Math.sin(a)*sz,cb=Math.cos(b)*sx,sb=-Math.sin(b)*sz;
   var A=[x+ca*r0,y,z+sa*r0],B=[x+cb*r0,y,z+sb*r0],C=[x+cb*r1,y+h,z+sb*r1],D=[x+ca*r1,y+h,z+sa*r1];
   if(r1>0){this.quad(A,B,C,D,col,lo);this.tri([x,y+h,z],D,C,cap||col)}else this.tri(A,B,[x,y+h,z],lo,lo,col)}},
 ring:function(x,y,z,ri,ro,h,n,col,a0,a1){if(this.far){if(ro*this.k<.08)return;n=Math.max(3,Math.ceil(n/2))}a0=a0||0;a1=a1===undefined?6.28318:a1;for(var i=0;i<n;i++){var a=a0+i*(a1-a0)/n,b=a0+(i+1)*(a1-a0)/n,A=[Math.cos(a),-Math.sin(a)],B=[Math.cos(b),-Math.sin(b)],Y=y+h;
   this.quad([x+A[0]*ro,y,z+A[1]*ro],[x+B[0]*ro,y,z+B[1]*ro],[x+B[0]*ro,Y,z+B[1]*ro],[x+A[0]*ro,Y,z+A[1]*ro],col,shade(col,.75));
   this.quad([x+B[0]*ri,y,z+B[1]*ri],[x+A[0]*ri,y,z+A[1]*ri],[x+A[0]*ri,Y,z+A[1]*ri],[x+B[0]*ri,Y,z+B[1]*ri],shade(col,.9),shade(col,.7));
   this.quad([x+A[0]*ro,Y,z+A[1]*ro],[x+B[0]*ro,Y,z+B[1]*ro],[x+B[0]*ri,Y,z+B[1]*ri],[x+A[0]*ri,Y,z+A[1]*ri],shade(col,1.06))}},
 dome:function(x,y,z,r,hy,n,col,m){m=m||4;if(this.far){n=Math.min(n,6);m=2}for(var j=0;j<m;j++){var t0=j*1.5708/m,t1=(j+1)*1.5708/m,r0=r*Math.cos(t0),r1=r*Math.cos(t1),y0=y+hy*Math.sin(t0),y1=y+hy*Math.sin(t1);
   for(var i=0;i<n;i++){var a=i*6.28318/n,b=(i+1)*6.28318/n;var A=[x+Math.cos(a)*r0,y0,z-Math.sin(a)*r0],B=[x+Math.cos(b)*r0,y0,z-Math.sin(b)*r0],C=[x+Math.cos(b)*r1,y1,z-Math.sin(b)*r1],D=[x+Math.cos(a)*r1,y1,z-Math.sin(a)*r1];
    if(j<m-1)this.quad(A,B,C,D,col);else this.tri(A,B,C,col)}}},
 /* a clump of leaves: C is the middle of the whole crown and lo..hi its height, so all its clumps
    are lit as one round shape, dark underneath and light on top. Far away it's a plain blob */
 leaf:function(x,y,z,r,sy,col,rnd,j,C,lo,hi){if(this.far)return this.blob(x,y,z,r,sy,col,rnd,j);var P=[],N=[],K=[],i,q,p,a,b,c=this.w([x,y,z]),w=this.w(C||[x,y-r*.3,z]);j=j===undefined?.16:j;if(lo===undefined){lo=y-r*sy;hi=y+r*sy}
  for(i=0;i<12;i++){q=1+(rnd()-.5)*2*j;p=[x+ICO[i][0]*r*q,y+ICO[i][1]*r*sy*q,z+ICO[i][2]*r*q];var h=Math.max(0,Math.min(1,(p[1]-lo)/(hi-lo||1)));K.push([col[0]*(.5+.68*h),col[1]*(.56+.58*h),col[2]*(.66+.34*h)]);p=this.w(p);P.push(p);a=norm(sub(p,c));b=norm(sub(p,w));N.push([a[0]*.5+b[0]*.6,a[1]*.5+b[1]*.6+.2,a[2]*.5+b[2]*.6])}
  for(i=0;i<20;i++){var f=ICOF[i],A=P[f[0]],B=P[f[1]],D=P[f[2]],n=norm(this.mir?cross(sub(D,A),sub(B,A)):cross(sub(B,A),sub(D,A)));if(n[1]<-.6)continue;for(q=0;q<3;q++){a=N[f[q]];this.raw(P[f[q]],norm([a[0]+n[0]*.45,a[1]+n[1]*.45,a[2]+n[2]*.45]),K[f[q]],this.lit,5)}}},
 /* a leaf or blade: lit as if it faced along up, whichever way it lies */
 blade:function(a,b,c,up,ca,cb,cc,m){a=this.w(a);b=this.w(b);c=this.w(c);up=this.mir?[-up[0],up[1],up[2]]:up;up=norm([up[0]*this.c+up[2]*this.s,up[1],-up[0]*this.s+up[2]*this.c]);this.raw(a,up,ca,this.lit,m||-1);this.raw(b,up,cb,this.lit,m||-1);this.raw(c,up,cc,this.lit,m||-1)},
 blob:function(x,y,z,r,sy,col,rnd,j,fine){if(this.tex===8&&!this.m&&!this.far&&!fine&&col[1]>col[0]*1.04&&col[1]>col[2]*1.25)return this.leaf(x,y,z,r,sy,col,rnd,j);/* the green on a natural wonder is leaves */var V=fine?ICO2:ICO,F=fine?ICO2F:ICOF,P=[],i;j=j===undefined?.18:j;if(this.far){/* the same number of random draws, so everything after stands where it does close up */for(i=0;i<V.length;i++)rnd();if(r*this.k<.035)return;V=OCT;F=OCTF;r*=1.08;for(i=0;i<6;i++)P.push([x+V[i][0]*r,y+V[i][1]*r*sy,z+V[i][2]*r])}else for(i=0;i<V.length;i++){var q=1+(rnd()-.5)*2*j;P.push([x+V[i][0]*r*q,y+V[i][1]*r*sy*q,z+V[i][2]*r*q])}
  for(i=0;i<F.length;i++){var f=F[i],s=function(p){return shade(col,.78+.3*((p[1]-y)/(r*sy)*.5+.5))};this.tri(P[f[0]],P[f[1]],P[f[2]],s(P[f[0]]),s(P[f[1]]),s(P[f[2]]))}}
};
function shade(c,k){return[c[0]*k,c[1]*k,c[2]*k]}M3.shade=shade;M3.Mesh=Mesh;
var g=(1+Math.sqrt(5))/2,ICO=[[-1,g,0],[1,g,0],[-1,-g,0],[1,-g,0],[0,-1,g],[0,1,g],[0,-1,-g],[0,1,-g],[g,0,-1],[g,0,1],[-g,0,-1],[-g,0,1]].map(norm);
var ICOF=[[0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],[1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],[3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],[4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]];
var OCT=[[0,.86,0],[0,-.86,0],[1,0,0],[0,0,1],[-1,0,0],[0,0,-1]],OCTF=[[0,3,2],[0,4,3],[0,5,4],[0,2,5],[1,2,3],[1,3,4],[1,4,5],[1,5,2]];
var ICO2=ICO.slice(),ICO2F=[],mid={};function md(a,b){var k=Math.min(a,b)+"_"+Math.max(a,b);if(!(k in mid)){mid[k]=ICO2.length;ICO2.push(norm([ICO2[a][0]+ICO2[b][0],ICO2[a][1]+ICO2[b][1],ICO2[a][2]+ICO2[b][2]]))}return mid[k]}
ICOF.forEach(function(f){var a=md(f[0],f[1]),b=md(f[1],f[2]),c=md(f[2],f[0]);ICO2F.push([f[0],a,c],[f[1],b,a],[f[2],c,b],[a,b,c])});
/* ---------- shaders ---------- */
var COMMON=`precision highp float;precision highp sampler2DShadow;
uniform vec3 uSun;uniform vec3 uEye;uniform float uTime;uniform float uFar;
float h21(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
/* smooth noise, read from a small repeating picture of random dots (NOISE below) */uniform sampler2D uNoise;
vec2 v2(vec2 p){vec2 i=floor(p),f=p-i;f=f*f*(3.-2.*f);return textureLod(uNoise,(i+f+.5)/256.,0.).rg;}
float vn(vec2 p){return v2(p).r;}
float v3(vec3 p){/* the same in depth: nothing smears on steep sides */float i=floor(p.y),f=p.y-i;f=f*f*(3.-2.*f);vec2 k=v2(p.xz+i*vec2(37.,17.));/* green is red one level up */return mix(k.r,k.g,f);}
float hexEdge(vec2 p){/* distance to the nearest hex side, in tiles of circumradius 1 */vec2 s=vec2(1.7320508,3.);vec2 a=mod(p+s*.5,s)-s*.5,b=mod(p,s)-s*.5;vec2 q=dot(a,a)<dot(b,b)?a:b;q=abs(q);return .8660254-max(q.x,dot(q,vec2(.5,.8660254)));}
vec3 tone(vec3 c){c*=1.02;c=mix(vec3(dot(c,vec3(.3,.55,.15))),c,.86);c=(c*(2.51*c+.03))/(c*(2.43*c+.59)+.14);return pow(clamp(c,0.,1.),vec3(1./2.2));}
vec3 haze(vec3 c,vec3 p){float d=length(p-uEye);float f=smoothstep(uFar,uFar*2.9,d)*.42;return mix(c,vec3(.50,.66,.80),f);}`;
var VS=`#version 300 es
layout(location=0)in vec3 p;layout(location=1)in vec4 n;layout(location=2)in vec4 c;uniform mat4 uVP;uniform mat4 uLP;uniform float uOff;out vec3 vP;out vec3 vN;out vec4 vC;out vec4 vL;flat out float vM;
void main(){vec3 P=p+vec3(uOff,0.,0.);vP=P;vN=n.xyz/127.;vM=n.w;vC=c;vL=uLP*vec4(P+vN*.012,1.);gl_Position=uVP*vec4(P,1.);}`;
var SH=`uniform sampler2DShadow uShadow;in vec4 vL;float shadow(){vec3 s=vL.xyz*.5+.5;if(s.x<0.||s.x>1.||s.y<0.||s.y>1.)return 1.;float z=s.z-.0011;vec2 d=vec2(1.05,.35)/float(textureSize(uShadow,0).x);/* four soft samples, turned a little */return(texture(uShadow,vec3(s.xy+d,z))+texture(uShadow,vec3(s.xy-d,z))+texture(uShadow,vec3(s.xy+vec2(-d.y,d.x),z))+texture(uShadow,vec3(s.xy+vec2(d.y,-d.x),z)))*.25;}`;
/* the main painter. Volcanoes and their smoke have their own (v), so the heavy code for them slows nothing else down */
function FS(v){return`#version 300 es
`+COMMON+SH+(v?`uniform vec3 uVol[8];`:``)+`in vec3 vP;in vec3 vN;in vec4 vC;flat in float vM;out vec4 o;
void main(){vec3 n=normalize(vN);vec3 a=pow(vC.rgb,vec3(2.2));
 float px=max(fwidth(vP.x),fwidth(vP.z)),leaf=0.;/* detail finer than a pixel is left out */
 if(vM>3.5&&vM<4.5){/* glows: lava, flames, crystals */vec3 G=a*1.9;o=vec4(tone(haze(mix(G*.3,G,vC.a),vP)),1.);return;}
 float shine=0.;
`+(v?` float hot=0.;vec3 fire=vec3(0.);
 if(vM>10.5){/* ash smoke: billows within billows, lit softly */float s1=v3(vP*8.),s2=v3(vP*19.),s3=px<.016?v3(vP*43.):.5;a*=.70+.34*s1+.18*s2+.12*s3;n=normalize(n+vec3(s1-.5,s2-.5,.5-s1)*.8+vec3(s3-.5,s2-.5,s2-.5)*.35);leaf=1.;}
 else if(vM>9.5){/* a volcano: ground at the foot, then dark basalt in gullied beds, rust and ash by the crater; lava after an eruption */
  vec3 C=uVol[0];float bd=99.;for(int i=0;i<8;i++){float e=distance(vP.xz,uVol[i].xy);if(e<bd){bd=e;C=uVol[i];}}
  vec2 p=vP.xz-C.xy;float d=length(p);vec2 r0=p/max(d,.001);float w=vn(vP.xz*2.3),r1=v3(vP*7.),r2=v3(vP*vec3(19.,13.,19.)),fine=px<.016?v3(vP*46.):.5;
  vec2 rw=r0+(r1-.5)*.16;float st1=vn(rw*5.+d*2.4+C.xy)*.34+vn(rw*11.+d*4.)*.2+r1*.28+r2*.18;/* streaks running down */
  a*=(.70+.48*(vn(vP.xz*2.1)*.55+vn(vP.xz*7.)*.3+vn(vP.xz*31.)*.3))*mix(vec3(.90,.97,.80),vec3(1.09,1.02,1.06),vn(vP.xz*.83+4.));
  if(px<.03){a*=1.+(vn(vP.xz*17.)-.5)*.30*(1.-smoothstep(.012,.03,px));if(px<.012){vec2 bw=vP.xz+vec2(vn(vP.xz*5.),0.)*.1;a*=1.+(vn(bw*vec2(95.,34.))*.6+vn(bw*vec2(41.,88.)+7.)*.4-.5)*.42*(1.-smoothstep(.006,.012,px));}}
  float cr0=1.-abs(v3(vP*vec3(13.,8.,13.))*2.-1.),cr1=1.-abs(v3(vP*vec3(31.,22.,31.)+5.)*2.-1.);/* cracks between blocks */
  vec3 rock=mix(vec3(.046,.039,.039),vec3(.098,.079,.071),smoothstep(.34,.66,st1));rock=mix(rock,vec3(.150,.058,.036),smoothstep(.46,.74,r1*.6+st1*.4)*smoothstep(.72,.2,d)*.7);
  rock=mix(rock,vec3(.20,.185,.18),smoothstep(.40,.2,d+(r1-.5)*.16)*smoothstep(.45,.62,r2*.6+fine*.4)*.6);rock*=.70+.50*r2+.95*(fine-.5)+.22*(vn(vec2((vP.y+w*.2)*26.+r1*2.,w*3.))-.5);rock*=1.-.24*smoothstep(.72,1.,cr0)*smoothstep(.35,.6,st1)-(px<.02?.13:.0)*smoothstep(.75,1.,cr1);
  float k=smoothstep(.95,.80,d+(vn(r0*8.+C.xy)-.5)*.16+(r1-.5)*.10+(r2-.5)*.14+(fine-.5)*.08);a=mix(a,rock,k);n=normalize(n+vec3(fine-.5,(r2-.5)*.5,cr1-.5-(fine-.5)*.6)*.7*k);
  float lake=smoothstep(.150,.118,d+(r1-.5)*.03);
  if(C.z>.5){float lv=0.,bank=0.,heat=0.;for(int j=0;j<5;j++){float f=float(j),len=.62+.30*fract(f*.618+C.x*.13),a0=1.05+f*1.31+.35*sin(f*4.+C.x);/* the first runs toward you, out of the gap */
     float t=a0+.26*sin(d*6.5+f*2.1)+.10*sin(d*15.+f*5.);vec2 q=vec2(cos(t),sin(t));float x=abs(p.x*q.y-p.y*q.x)+(r2-.5)*.022,on=step(0.,dot(p,q))*smoothstep(len,len-.12,d+(r1-.5)*.1)*smoothstep(.10,.16,d);
     float wd=mix(j==0?.060:.036,.017,smoothstep(.15,len,d));bank=max(bank,on*smoothstep(wd*2.6,wd,x));lv=max(lv,on*smoothstep(wd,wd*.55,x));heat=max(heat,on*(1.-x/wd)*(1.15-d/len*.75));}
   a*=1.-.62*bank;float cr=smoothstep(.56,.74,v3(vP*vec3(23.,15.,23.))*.7+fine*.3);heat=max(heat,lake*1.05);hot=max(lv,lake);
   fire=mix(vec3(.55,.035,.004),mix(vec3(1.05,.13,.008),vec3(2.1,.72,.06),smoothstep(.45,1.,heat)),smoothstep(.02,.5,heat));fire=mix(fire,vec3(.09,.016,.010),cr*mix(.85,.45,clamp(heat,0.,1.)));
   a+=vec3(.42,.065,.008)*(smoothstep(.34,.10,d)*.55+bank*.35)*(1.-hot);}
  else a*=1.-.45*lake;}
`:` if(vM>8.5){shine=.8;a*=.86+.28*v3(vP*vec3(30.,14.,30.));}
 else if(vM>6.5){if(px<.02){vec3 q=vC.rgb;float hi=max(max(q.r,q.g),q.b)+.001;
  if(vM>7.5){/* a natural wonder's rock: mottled, with thin beds; water keeps clear of it */float r1=v3(vP*9.),r2=v3(vP*vec3(27.,34.,27.)),l=1.-smoothstep(.007,.02,px),k=smoothstep(.02,-.06,q.b-q.r)*l;a*=1.+((r1-.5)*.42+(r2-.5)*.46+(vn(vec2(vP.y*46.+r1*3.,3.))-.5)*.24)*k;n=normalize(n+vec3(r2-.5,0.,r1-.5)*.5*k);}
  else{/* built things. The slope says wall, roof or floor; the colour says of what */
   vec2 h=length(n.xz)>.02?normalize(n.xz):vec2(0.,1.);float sl=length(n.xz),u=dot(vP.xz,vec2(-h.y,h.x)),v=vP.y;
   float gold=smoothstep(2.5,2.8,q.r/(q.b+.01))*smoothstep(.765,.785,q.g/(q.r+.01)),blue=smoothstep(1.02,1.12,q.b/(q.r+.01)),green=smoothstep(1.03,1.12,q.g/(q.r+.01))*(1.-blue);
   float mo=vn(vec2(u*11.+7.,v*8.+dot(vP.xz,h)*9.));a*=.88+.24*mo;/* weathering */
   if(n.y>.9){/* flags, or grass */vec2 g=vP.xz*19.;g.x+=.5*mod(floor(g.y),2.);vec2 f=abs(fract(g)-.5);float l=(1.-smoothstep(.12,.45,px*19.))*(1.-blue);
    a*=mix(1.,mix((.90+.2*h21(floor(g)))*(1.-.22*smoothstep(.42,.48,max(f.x,f.y))),.74+.52*vn(vP.xz*70.),green),l);}
   else if(n.y>.24){/* roofs: rows of tiles that overlap, slates if grey, reed if straw-coloured, sheets if copper */
    v=vP.y/max(sl,.3);float straw=smoothstep(1.75,2.05,q.r/(q.b+.01))*smoothstep(.75,.78,q.g/(q.r+.01))*(1.-gold),flatT=max(blue,step(q.r/(q.b+.01),1.25));
    float l=1.-smoothstep(.12,.42,px*52.);vec2 g=vec2(u*62.,v*52.);g.x+=.5*mod(floor(g.y),2.)*flatT;vec2 f=fract(g);
    float t=(.80+.3*h21(floor(g)))*mix(.62,1.08,smoothstep(.0,.42,f.y))*mix(.78+.3*sin(f.x*3.1416),1.-.25*step(.9,f.x),flatT);
    float reed=.62+.7*vn(vec2(u*190.,v*16.))*mix(.8,1.1,fract(v*17.));
    float seam=1.-.34*smoothstep(.80,.95,abs(fract(u*34.)*2.-1.));
    a*=mix(1.,mix(mix(mix(t,reed,straw),seam,green),1.,gold),l);}
   else{/* walls: brick if red, boards if dark brown, else cut stone under old plaster */
    float red=smoothstep(1.45,1.7,q.r/(q.g+.01))*(1.-smoothstep(.76,.84,hi)),wood=smoothstep(1.7,1.95,q.r/(q.b+.01))*(1.-smoothstep(.52,.62,hi))*(1.-red);
    vec2 S=mix(vec2(17.,34.),vec2(38.,82.),red);vec2 g=vec2(u,v)*S;g.x+=.5*mod(floor(g.y),2.);vec2 f=fract(g);float l=1.-smoothstep(.12,.42,px*S.y);
    float jw=mix(.055,.13,red),j=min(smoothstep(0.,jw*2.,min(f.x,1.-f.x)*S.y/S.x),smoothstep(0.,jw*2.,min(f.y,1.-f.y)));
    float st=mix(.80,1.02,j)*(mix(.93,.80,red)+mix(.14,.4,red)*h21(floor(g)));
    float wd=(.72+.5*vn(vec2(u*130.,v*9.)))*(1.-.3*smoothstep(.86,.97,abs(fract(u*36.)*2.-1.)));
    float run=vn(vec2(u*58.,v*3.5));a*=mix(1.,mix(mix(st,wd,wood),1.,max(gold,blue)),l)*(1.-.16*smoothstep(.55,.9,run)*(1.-blue));
    if(l>.0)n=normalize(n+vec3(-h.y,0.,h.x)*(h21(floor(g)+3.)-.5)*.12*l*(1.-wood)*(1.-blue));}
   shine=max(gold,blue*step(n.y,.24)*.55+gold);}}}
 else if(vM>5.5){/* mountain rock: beds of stone, scree and grass at the foot, snow above */
  float w=vn(vP.xz*2.3),r1=v3(vP*6.),r2=v3(vP*vec3(17.,12.,17.)),y=vP.y+(w-.5)*.3+(r1-.5)*.07;float b=vn(vec2(y*13.,w*2.)),up=n.y;
  a*=.60+.27*smoothstep(.36,.62,b)+.18*r1+.26*smoothstep(.32,.66,r2);a*=mix(vec3(1.05,.99,.92),vec3(.95,1.,1.07),w);
  if(px<.016){float f=v3(vP*41.);a*=.82+.36*f;n=normalize(n+vec3(f-.5,(r2-.5)*.6,r1-.5)*.5);}
  float gr=smoothstep(.60,.80,up+(r1-.5)*.35)*(1.-smoothstep(.30,.56,vP.y+(w-.5)*.3));a=mix(a,vec3(.17,.235,.066)*(.72+.5*r2),gr*.9);
  float sn=smoothstep(.0,.07,vP.y-1.16-(w-.5)*.5+(up-.5)*.95+(r1-.5)*.34+(r2-.5)*.12);a=mix(a,vec3(.82,.87,.95)*(.94+.08*r2),sn);}
 else if(vM>4.5){/* leaves */leaf=1.;float l=1.-smoothstep(.008,.03,px);if(l>0.){float k=v3(vP*32.),f=v3(vP*70.);a*=mix(1.,.5+.62*k+.4*f,l);n=normalize(n+vec3(k-.5,(f-.5)*.5,.5-k)*1.1*l);}}
 else if(vM>.5){float g=vn(vP.xz*2.1)*.55+vn(vP.xz*7.)*.3+vn(vP.xz*31.)*.3;a*=.70+.48*g;
  if(vM<1.5){/* soil and grass: broad patches, then blades, sand ripples or grit as they come close enough to see */
   float big=vn(vP.xz*.83+4.);a*=mix(vec3(.90,.97,.80),vec3(1.09,1.02,1.06),big);
   float green=smoothstep(-.02,.09,vC.g-vC.r),sand=smoothstep(.70,.80,vC.r)*smoothstep(.0,.08,vC.r-vC.g)*(1.-smoothstep(.12,.2,vC.r-vC.g));
   if(px<.03){float l=1.-smoothstep(.012,.03,px),m1=vn(vP.xz*17.);a*=1.+(m1-.5)*.30*l*(1.-sand*.6);
    if(px<.012){float l2=1.-smoothstep(.006,.012,px);vec2 w=vP.xz+vec2(vn(vP.xz*5.),0.)*.1;float bl=vn(w*vec2(95.,34.))*.6+vn(w*vec2(41.,88.)+7.)*.4;a*=1.+(bl-.5)*mix(.34,.62,green)*l2*(1.-sand*.7);}
    float rp=sin((vP.x*.8+vP.z*.45+vn(vP.xz*2.2)*.34)*62.);a*=1.+rp*.045*sand*l;}}
  if(vM>2.5){/* paving */vec2 q=vP.xz*13.;q.x+=.5*mod(floor(q.y),2.);vec2 f=fract(q);float j=min(min(f.x,1.-f.x),min(f.y,1.-f.y));float lod=1.-smoothstep(.15,.6,fwidth(q.x));a*=mix(1.,(.84+.3*h21(floor(q)))*mix(.72,1.,smoothstep(.03,.14,j)),lod);}
  if(vM<1.5||vM>2.5){float e=hexEdge(vP.xz);float w=fwidth(e);a*=1.-.17*(1.-smoothstep(.004,.03+w,e))*smoothstep(-.02,.04,vP.y);}
  float wet=1.-smoothstep(-.06,.03,vP.y);a=mix(a,a*vec3(.93,.86,.68)+vec3(.05,.035,.01),wet*.6);
  if(vM<1.5){float bk=1.-smoothstep(-.045,.012,vP.y+(g-.55)*.05);float sd=smoothstep(-.10,.02,vC.r-vC.g);a=mix(a,mix(vec3(.105,.11,.05),vec3(.50,.40,.235),sd)*(.78+.4*g),bk*mix(.5,.72,sd));}}
`)+` float s=shadow();float d=mix(max(dot(n,uSun),0.),max(dot(n,uSun)*.78+.22,0.),leaf);
 vec3 L=a*(vec3(1.,.86,.64)*1.72*d*s+mix(vec3(.20,.17,.13),vec3(.36,.45,.60),n.y*.5+.5)*.80);
 if(shine>0.){vec3 V=normalize(uEye-vP),R=reflect(-V,n);L=L*(1.-.25*shine)+(vec3(.42,.52,.62)*smoothstep(-.1,.8,R.y)*.35+vec3(1.,.9,.7)*pow(max(dot(R,uSun),0.),24.)*s*1.4)*shine*mix(vec3(1.),a*2.2,.6);}
 float v=vC.a;float g2=dot(L,vec3(.3,.55,.15));L=mix(mix(vec3(g2),L,.42)*vec3(.40,.46,.56),L,v);`+(v?`L=mix(L,fire*mix(.4,1.,v),hot);`:``)+`
 o=vec4(tone(haze(L,vP)),1.);}`}
var WF=`#version 300 es
`+COMMON+SH+`in vec3 vP;in vec3 vN;in vec4 vC;flat in float vM;out vec4 o;
float rdg(vec2 p){return 1.-abs(vn(p)*2.-1.);}
void main(){float dep=vC.r;/* 0 shore .. 1 deep: the bed right here */vec2 q=vP.xz;float t=uTime,px=max(fwidth(q.x),fwidth(q.y));
 float big=vn(q*.55+3.)*.62+vn(q*1.37+8.)*.38,near=1.-smoothstep(.010,.030,px),mid=1.-smoothstep(.03,.08,px);
 float D=clamp(vC.g+(big-.5)*.30*smoothstep(.12,.36,vC.g),0.,1.),I=smoothstep(.66,.88,vC.b),S=smoothstep(.10,.46,vC.b+(big-.5)*.22)*(1.-I);/* I: a river or pool, S: sandy shallows *//* how far out to sea, with ragged edges */
 /* ripples lie across the wind; the small ones only close up */
 vec2 w=mat2(.89,.45,-.45,.89)*q;w.x+=(vn(q*.9)-.5)*.9;
 float n1=vn(w*vec2(2.1,5.2)+t*.3),n2=vn(w*vec2(5.,12.)-t*.25+9.);vec2 sl=vec2(n1-.5,n2-.5)*vec2(.20,.18)*mix(.5,1.,mid);
 if(near>0.){float n3=vn(w*vec2(13.,34.)+n1*2.),n4=vn(w*vec2(29.,17.)+5.);sl+=vec2(n4-.5,n3-.5)*.20*near;}
 vec3 n=normalize(vec3(sl.x,1.,sl.y));
 vec3 a=mix(vec3(.16,.56,.50),vec3(.035,.33,.42),smoothstep(.03,.36,dep));a=mix(a,vec3(.15,.55,.49),S*.62);a=mix(a,mix(vec3(.075,.43,.45),vec3(.025,.27,.36),smoothstep(.04,.26,dep)),I);
 a=mix(a,vec3(.014,.165,.30),smoothstep(.22,.60,D));a=mix(a,vec3(.007,.075,.185),smoothstep(.55,.98,D));
 a*=.93+.14*big;
 float e=hexEdge(q);a*=1.-.10*(1.-smoothstep(.006,.022+fwidth(e),e));
 float s=mix(.62,1.,shadow());vec3 V=normalize(uEye-vP),H=normalize(V+uSun);float nh=max(dot(n,H),0.),fr=pow(1.-max(dot(n,V),0.),4.);
 vec3 L=a*(.98*s)*(1.+(n1-.5)*.16*mid+(sl.x+sl.y)*.9);L+=vec3(.42,.60,.76)*fr*.42+vec3(1.,.95,.82)*pow(nh,190.)*.9*s;
 /* light through the shallows */
 float sha=1.-smoothstep(.05,.30,dep);if(near*sha>0.){float c=rdg(q*5.2+n1*1.3)*rdg(q*7.9+4.+n2);L+=vec3(.30,.40,.30)*pow(c,5.)*sha*near*s*.55;}
 /* foam: a ragged edge on the shore, then broken lines further out */
 float foam=0.,f2=.5;if(dep<.24||near>0.)f2=vn(q*13.+2.);
 if(dep<.24){/* none further out */float f1=vn(q*4.3+t*.2),wd=.014+.075*f1*f1;foam=1.-smoothstep(wd*.55,wd+.012,dep+(f2-.5)*.022);
 float ln=dep-.085-.05*(vn(q*1.9+6.)-.5),l2=(1.-smoothstep(.004,.016+px*.12,abs(ln+(f2-.5)*.012)))*smoothstep(.46,.62,vn(q*2.7+11.))*mix(.4,.8,near);
 foam=max(foam*(.82+.3*f2),l2);foam*=1.-.6*I;}L=mix(L,vec3(.90,.96,.95)*s,clamp(foam,0.,1.)*.82);
 /* a few small whitecaps out at sea, close up */
 if(near>0.){float wc=smoothstep(.80,.92,vn(w*vec2(7.,26.)+20.)*.75+f2*.25)*smoothstep(.5,.7,vn(q*1.6+31.))*smoothstep(.42,.7,D);L=mix(L,vec3(.80,.90,.93)*s,wc*.45*near);}
 float v=vC.a;float g2=dot(L,vec3(.3,.55,.15));L=mix(mix(vec3(g2),L,.5)*vec3(.42,.5,.62),L,v);
 o=vec4(tone(haze(L,vP)),max(mix(.30,mix(.97,.80,S),smoothstep(0.,mix(.34,.13,I),dep)),clamp(foam,0.,1.)*.9));}`;
/* borders: colour, with alpha across the ribbon */
var BF=`#version 300 es
`+COMMON+`in vec3 vP;in vec3 vN;in vec4 vC;flat in float vM;out vec4 o;void main(){float a=vC.a;float core=smoothstep(.62,.72,a);o=vec4(vC.rgb*mix(.92,1.12,core),mix(a*.62,1.,core));}`;
/* clouds: soft white billows lit by the sun, ragged where they thin out. The pattern is
   costly, so it's drawn once into a picture (KF: how lit, how thick) that CF then reads. */
var KV=`#version 300 es
out vec2 q;uniform vec3 uBox;void main(){vec2 u=vec2(gl_VertexID&1,gl_VertexID>>1)*2.;q=uBox.xy+u*uBox.z;gl_Position=vec4(u*2.-1.,0.,1.);}`;
var KF=`#version 300 es
`+COMMON+`in vec2 q;out vec4 o;uniform float uLap;uniform vec3 uBox;
float puff(vec2 p){/* round billows: the nearest of a scatter of soft balls */vec2 i=floor(p),f=fract(p);float m=0.;for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 g=vec2(x,y);vec2 o=vec2(h21(i+g),h21(i+g+17.3));vec2 r=g+o-f;float s=.62+.38*h21(i+g+5.1);m=max(m,s*(1.-dot(r,r)*1.05));}return max(m,0.);}
float cl(vec2 p){vec2 w=vec2(vn(p*1.3+11.),vn(p*1.3+37.))*.5;return puff(p*.42+w)*.55+puff(p*1.05+w*1.7+9.)*.3+puff(p*2.3+w+3.)*.13+vn(p*7.)*.05;}
float cj(vec2 p){/* on a looping map the end runs into the beginning */float u=uLap>0.?smoothstep(uLap-14.,uLap,p.x-uBox.x):0.;return u>0.?mix(cl(p),cl(p-vec2(uLap,0.)),u):cl(p);}
void main(){float d=cj(q),e=.16;vec2 g=vec2(cj(q+vec2(e,0.))-d,cj(q+vec2(0.,e))-d)/e;
 float lit=clamp(.70-dot(g,normalize(uSun.xz))*.42+(d-.62)*.75,0.,1.);
 o=vec4(lit,d,0.,1.);}`;
var CF=`#version 300 es
`+COMMON+`uniform sampler2D uCloud;uniform vec3 uBox;in vec3 vP;in vec3 vN;in vec4 vC;flat in float vM;out vec4 o;
void main(){vec2 k=texture(uCloud,(vP.xz-uBox.xy)/uBox.z).rg;float lit=k.x,d=k.y;
 vec3 c=mix(vec3(.74,.79,.865),vec3(.985,.99,1.),smoothstep(.12,.82,lit));
 float f=smoothstep(uFar,uFar*2.9,length(vP-uEye))*.5;c=mix(c,vec3(.86,.90,.95),f);
 o=vec4(c,vC.a>.995?1.:smoothstep(.34,.72,vC.a+(d-.5)*.5));}`;
var SV=`#version 300 es
layout(location=0)in vec3 p;uniform mat4 uLP;uniform float uOff;void main(){gl_Position=uLP*vec4(p+vec3(uOff,0.,0.),1.);}`,SF=`#version 300 es
precision mediump float;void main(){}`;
/* the finished picture onto the canvas */
var TV=`#version 300 es
void main(){gl_Position=vec4(vec2(gl_VertexID&1,gl_VertexID>>1)*4.-1.,0.,1.);}`,TF=`#version 300 es
precision highp float;uniform sampler2D uPic;uniform vec2 uTo;out vec4 o;void main(){o=vec4(texture(uPic,gl_FragCoord.xy/uTo).rgb,1.);}`;
/* ---------- painted map styles (Settings, Map style) ----------
   The map is drawn once more for what a painter needs to know (GF: colour and light, slope and
   material, distance and depth), then painted from that: AW watercolor, AP a parchment map,
   AB a woodblock print, AN the map by night. */
var GF=`#version 300 es
`+COMMON+SH+`in vec3 vP;in vec3 vN;in vec4 vC;flat in float vM;uniform float uK;uniform sampler2D uCloud;uniform vec3 uBox;
layout(location=0)out vec4 o0;layout(location=1)out vec4 o1;layout(location=2)out vec2 o2;
void put(vec4 c,vec3 n,float m,float x){o0=c;o1=vec4(n*.5+.5,(m+2.)*8./255.);o2=vec2(distance(vP,uEye),x);}
void main(){
 if(uK<.5){vec3 n=normalize(vN);float s=shadow(),l=max(dot(n,uSun),0.)*s;if(vM>4.5&&vM<5.5)l=max(dot(n,uSun)*.78+.22,0.)*s;
  vec3 c=vC.rgb;if(vM>5.5&&vM<6.5){float w=vn(vP.xz*2.3);float sn=smoothstep(.0,.12,vP.y-1.16-(w-.5)*.5+(n.y-.5)*.95);c=mix(c,vec3(.97),sn);}
  if(vM<1.5&&vM>.5)c=mix(c,vec3(.80,.70,.52),1.-smoothstep(-.045,.012,vP.y));
  put(vec4(c,l),n,vM,vC.a);}
 else if(uK<1.5)put(vec4(vC.rgb,shadow()*.5+.5*vC.a),vC.rgb,20.,vC.r);
 else if(uK<2.5){if(vC.a<.5)discard;put(vec4(vC.rgb,1.),vec3(0.,1.,0.),21.,vC.a);}
 else{vec2 k=texture(uCloud,(vP.xz-uBox.xy)/uBox.z).rg;float a=vC.a>.995?1.:smoothstep(.34,.72,vC.a+(k.y-.5)*.5);if(a<.45)discard;put(vec4(a,k.x,0.,1.),vec3(0.,1.,0.),22.,a);}}`;
var AK=`#version 300 es
precision highp float;uniform sampler2D uPic;uniform vec2 uTo;out vec4 o;
/* evens the picture out into flat dabs that keep their edges */
void main(){vec2 uv=gl_FragCoord.xy/uTo;float st=uTo.y/1000.*1.45;vec3 sum=vec3(0.);float ws=0.;
 for(int k=0;k<8;k++){float a0=float(k)*.7853982;vec3 m=vec3(0.),q=vec3(0.);float w=0.;
  for(int i=0;i<4;i++)for(int j=-1;j<=1;j++){float r=float(i)*st,a=a0+float(j)*.30;vec3 c=textureLod(uPic,uv+vec2(cos(a),sin(a))*r/uTo,0.).rgb;float g=exp(-float(i*i)*.10);m+=c*g;q+=c*c*g;w+=g;}
  m/=w;q=abs(q/w-m*m);float v=1./(1.+pow(255.*2.2*(q.r+q.g+q.b)/3.*4.,3.));sum+=m*v;ws+=v;}
 o=vec4(sum/max(ws,1e-6),1.);if(ws<1e-6)o=vec4(texture(uPic,uv).rgb,1.);}`;
var AL=`#version 300 es
precision highp float;uniform sampler2D uPic;uniform sampler2D uD0;uniform sampler2D uD1;uniform sampler2D uD2;uniform sampler2D uNoise;uniform vec2 uTo;uniform float uDist;uniform vec2 uOff;uniform vec3 uEye;uniform vec3 uFw;uniform vec3 uRx;uniform vec3 uUy;uniform sampler2D uTer;uniform vec3 uGrid;out vec4 o;
float vn(vec2 p){vec2 i=floor(p),f=p-i;f=f*f*(3.-2.*f);return textureLod(uNoise,(i+f+.5)/256.,0.).r;}
float fbm(vec2 p){return vn(p)*.5+vn(p*2.1+7.)*.26+vn(p*4.3+3.)*.15+vn(p*8.9+1.)*.09;}
float h21(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float cls(float m){return m>21.5?6.:m>20.5?5.:m>19.5?4.:m<.0?1.:m<.5?2.:m<1.5?1.:m<3.5?1.5:m<5.5&&m>4.5?3.:m>5.5&&m<6.5?7.:m>9.5?8.:2.;}
vec4 nd(vec2 uv){return vec4(texture(uD1,uv).xyz*2.-1.,texture(uD2,uv).x);}
float mat(vec2 uv){return floor(texture(uD1,uv).w*255./8.+.5)-2.;}
/* slope and distance; material and where on the map; how deep the water is, or how thick the cloud */
void get(vec2 uv,out vec4 g0,out vec4 g1,out vec4 g2,out float x){g0=texture(uD0,uv);g1=nd(uv);x=texture(uD2,uv).y;g2=vec4(mat(uv),uEye+normalize(uFw+uRx*(uv.x*2.-1.)+uUy*(uv.y*2.-1.))*g1.w);}
/* which land this is: 1 grassland 2 plains 3 desert 4 tundra 5 savanna 6 badlands 7 marsh 8 forest 9 hills 10 highland 11 mountain */
float land(vec2 w){float r0=floor(w.y/1.5+.5),b=9.;vec2 at=vec2(0.);for(int i=-1;i<=1;i++){float r=r0+float(i),h=.5*mod(r,2.),c=floor(w.x/1.7320508-h+.5);vec2 d=w-vec2(1.7320508*(c+h),1.5*r);if(dot(d,d)<b){b=dot(d,d);at=vec2(c,r);}}
 if(uGrid.z>0.)at.x=mod(at.x,uGrid.x);if(at.x<0.||at.y<0.||at.x>=uGrid.x||at.y>=uGrid.y)return 0.;return floor(texelFetch(uTer,ivec2(at),0).r*255.+.5);}
/* how much of a drawn line runs through here: outlines (x), folds (y) and the shore (z) */
vec3 lines(vec2 uv,float r){vec2 e=r/uTo;vec4 c=nd(uv);float mc=mat(uv),kc=cls(mc);float px=c.w*.53/uTo.y;vec2 D[4];D[0]=vec2(1.,0.);D[1]=vec2(0.,1.);D[2]=vec2(.7,.7);D[3]=vec2(.7,-.7);
 if(kc>=5.&&kc<=6.)return vec3(0.);float sil=0.,fold=0.,shore=0.;for(int i=0;i<4;i++){vec4 a=nd(uv+D[i]*e),b=nd(uv-D[i]*e);float ka=cls(mat(uv+D[i]*e)),kb=cls(mat(uv-D[i]*e));
  bool flat0=(kc==1.||kc>=4.&&kc<=6.)&&(ka==1.||ka>=4.&&ka<=6.)&&(kb==1.||kb>=4.&&kb<=6.);
  if(!flat0)sil=max(sil,smoothstep(5.,14.,abs(a.w+b.w-2.*c.w)/px/max(r,1.)));
  if(kc==2.||kc==7.||kc==8.){if(ka==kc)fold=max(fold,smoothstep(.35,.9,length(a.xyz-c.xyz)));if(kb==kc)fold=max(fold,smoothstep(.35,.9,length(b.xyz-c.xyz)));}
  if((ka==4.)!=(kb==4.)&&max(ka,kb)<5.)shore=1.;}
 return vec3(sil,fold,shore);}
/* the two edges of a road */
float roadside(vec2 uv,float r){vec2 e=r/uTo;float a=0.;if(mat(uv)>3.5||mat(uv)<.5)return 0.;for(int i=0;i<4;i++){vec2 d=i==0?vec2(1.,0.):i==1?vec2(0.,1.):i==2?vec2(.7,.7):vec2(.7,-.7);float x=mat(uv+d*e),y=mat(uv-d*e);if((x==2.&&y==1.)||(x==1.&&y==2.))a=1.;}return a;}
`;
var AW=AL+`void main(){vec2 pc=gl_FragCoord.xy;float K=uTo.y/1000.;vec2 q=pc/K+uOff;/* q: in thousandths of the picture's height */
 vec2 wob=vec2(vn(q*.045),vn(q*.045+31.))-.5+(vec2(vn(q*.16+5.),vn(q*.16+51.))-.5)*.45;vec2 uv=(pc+wob*5.0*K)/uTo;
 vec4 g0,g1,g2;float ax;get(uv,g0,g1,g2,ax);float m=cls(g2.x);vec2 w=g2.yw;
 vec3 c=texture(uPic,uv).rgb;
 /* pigment: cleaner and lighter, with violet in the shade */
 float y=dot(c,vec3(.3,.55,.15));c=mix(vec3(y),c,1.28);float sh=1.-smoothstep(.10,.62,y);c=mix(c,c*vec3(.86,.86,1.22)+vec3(.05,.03,.10),sh*.75);
 c=1.-(1.-clamp(c,0.,1.))*mix(.74,.84,sh);
 vec3 paper=vec3(.985,.972,.940);
 /* how thickly the paint lies: pools, blooms, grain of the paper */
 float s=clamp(14./uDist,.5,1.6);float pool=fbm(w*1.3+4.)+.5*(fbm(w*4.1)-.5),bl=abs(fbm(w*.9+20.)*2.-1.);
 float grain=vn(q*.55)*.5+vn(q*1.05+9.)*.5;
 float d=1.+(pool-.5)*1.25+(grain-.5)*.42-smoothstep(.10,.0,bl)*.10;
 if(m==4.){/* the sea: long wet strokes, paler toward the shore */float st=fbm(w*vec2(.55,2.4)+3.),far=smoothstep(.05,.8,g1.y);c=mix(c,vec3(.42,.74,.80),.30*(1.-far));d+=(st-.5)*1.15;
  float dry=smoothstep(.56,.80,vn(w*vec2(.8,5.)+40.)*.75+vn(q*vec2(.10,.5))*.25);c=mix(c,paper,dry*(1.-.7*smoothstep(24.,50.,uDist))*(.35+.35*smoothstep(.35,.65,grain)));
  float ed=smoothstep(.0,.05,ax)*(1.-smoothstep(.05,.13,ax));d+=ed*.28*(1.-smoothstep(.6,.8,g1.z));
  c=mix(c,paper,(1.-smoothstep(.0,.035,ax))*.8*(1.-smoothstep(.6,.8,g1.z)));}
 if(m==1.)d+=(fbm(w*7.)-.5)*.35;
 /* paint gathers dark along the rim of each dab */
 vec2 e=2.2*K/uTo;vec3 a1=texture(uPic,uv+vec2(e.x,0.)).rgb,a2=texture(uPic,uv-vec2(e.x,0.)).rgb,a3=texture(uPic,uv+vec2(0.,e.y)).rgb,a4=texture(uPic,uv-vec2(0.,e.y)).rgb;
 float gr=length(a1-a2)+length(a3-a4);d+=smoothstep(.08,.55,gr)*.60;
 c=clamp(c-(c-c*c)*(d-1.),0.,1.);
 /* the paper shows through, most where the paint is thin */
 c=mix(c,paper,clamp(.15+(.5-pool)*.60,.03,.48)*(m==5.?.0:1.));
 /* far off, the painter leaves it loose */
 {float fr=smoothstep(1.15,2.3,g1.w/uDist+(pool-.5)*.5);c=mix(c,paper,fr*.42);}
 /* land you haven't seen is left unpainted */
 if(m==6.){float a=g0.x;vec3 wash=mix(paper,vec3(.80,.85,.90),smoothstep(.55,.2,g0.y)*.55);c=mix(mix(c,paper,.75),wash,smoothstep(.4,.8,a));}
  /* land out of sight: faded, so what you see now stands out */
 if(m!=5.&&m!=6.){float un=1.-smoothstep(.2,.8,m==4.?smoothstep(.40,.62,g0.w):ax);c=mix(c,mix(vec3(dot(c,vec3(.33))),paper,.42)*vec3(.95,.97,1.),un*.62);}
 /* a loose pencil line, pressed harder here and there */
 vec2 uv2=(pc+wob*5.2*K)/uTo;vec3 ln=lines(uv2,.75*K);float press=smoothstep(.22,.62,vn(q*.035+70.)*.65+vn(q*.12)*.35);float tooth=smoothstep(.18,.55,grain);
 float l=max(max(ln.x,ln.y*.55),ln.z*.35)*press*tooth*.62;if(m>=5.)l=0.;
 c=mix(c,vec3(.20,.17,.22),l);
 if(m==5.)c=mix(paper,g0.rgb,clamp(.90+.30*(pool-.5),0.,1.))*(.94+.10*grain)*(1.-.35*(1.-smoothstep(.52,.62,ax)));
 c*=.965+.055*(vn(q*.8+3.)*.6+vn(q*.4)*.4);/* the paper's bumps catch the light */
 o=vec4(c,1.);}`;
var AP=AL+`float hatch(vec2 q,float a,float sp,float th){vec2 r=vec2(cos(a),sin(a));float x=dot(q,r)+(vn(q*.05)-.5)*3.;float v=abs(fract(x/sp)-.5)*sp;float br=.65+.6*vn(vec2(dot(q,vec2(-r.y,r.x))*.10,floor(x/sp)*3.7));return 1.-smoothstep(th*br-.45,th*br+.45,v);}
vec3 sheet(vec2 q,vec2 u){float st=fbm(q*.0045+3.),f=vn(q*vec2(.5,.09))*.5+vn(q*vec2(.12,.6)+7.)*.5,sp=smoothstep(.80,.90,vn(q*.055+13.))*smoothstep(.5,.8,vn(q*.3));
 vec3 p=mix(vec3(.955,.885,.730),vec3(.880,.775,.580),smoothstep(.30,.75,st));p*=.955+.075*f+.03*vn(q*1.1);p*=1.-.10*sp;
 float cr=abs(fract(q.x/640.+.2)-.5)*640./1600.,cy=abs(fract(q.y/560.+.3)-.5)*.56;/* old folds */p*=1.-.07*exp(-cr*420.)+.03*exp(-abs(cr-.003)*500.);p*=1.-.06*exp(-cy*300.);
 vec2 e=min(u,1.-u)*vec2(uTo.x/uTo.y,1.);float ed=min(e.x,e.y)+(fbm(q*.012)-.5)*.10;p*=mix(vec3(.74,.61,.45),vec3(1.),smoothstep(-.03,.085,ed));return p;}
vec3 tint(float t){return t<.5?vec3(.95,.88,.72):t<1.5?vec3(.80,.90,.60):t<2.5?vec3(.96,.82,.45):t<3.5?vec3(1.,.93,.76):t<4.5?vec3(.86,.89,.85):t<5.5?vec3(.90,.72,.42):t<6.5?vec3(.93,.64,.47):t<7.5?vec3(.60,.78,.66):t<8.5?vec3(.74,.84,.57):t<9.5?vec3(.86,.88,.60):t<10.5?vec3(.86,.77,.58):vec3(.84,.80,.74);}
float seg(vec2 p,vec2 a,vec2 b,float w){vec2 d=b-a;float h=clamp(dot(p-a,d)/dot(d,d),0.,1.);return 1.-smoothstep(w*.6,w*1.25,length(p-a-d*h));}
/* a place for one mark in a grid of cells s wide; p comes back measured from it, up is up */
float spot(vec2 w,float s,float salt,out vec2 p,out float r){vec2 id=floor(w/s);r=h21(id+salt);vec2 c=(id+.5+(vec2(h21(id+salt+1.7),h21(id+salt+8.3))-.5)*.4)*s;p=(w-c)*vec2(1.,-1.);return land(c);}
/* the map maker's marks: what kind of land it is */
float marks(vec2 w,float px,float y){if(px>.030||y<-.02)return 0.;float t=land(w),I=0.,r,k=1.-smoothstep(.016,.030,px),th=max(.0085,px*.75);vec2 p;
 if(t==3.){/* desert: dots, and the odd dune */if(spot(w,.125,2.,p,r)==3.&&r<.62)I=(1.-smoothstep(th*1.1,th*2.,length(p)))*.9;
  if(spot(w,.80,5.,p,r)==3.&&r<.55){float c=.10*cos(clamp(p.x*7.5,-1.57,1.57));I=max(I,(1.-smoothstep(th*.7,th*1.4,abs(p.y-c)))*step(abs(p.x),.21));c=.05*cos(clamp((p.x-.13)*9.,-1.57,1.57));I=max(I,(1.-smoothstep(th*.6,th*1.2,abs(p.y+.07-c)))*step(abs(p.x-.13),.17)*.8);}}
 else if(t==2.){/* plains: leaning stalks, in rows */if(spot(w,.30,3.,p,r)==2.&&r<.72)for(int i=0;i<3;i++){float x=float(i-1)*.055;I=max(I,seg(p,vec2(x-.02,-.05),vec2(x+.03,.055+.012*float(i)),th));}}
 else if(t==5.){/* savanna: dry tufts, with dots between */if(spot(w,.44,4.,p,r)==5.&&r<.65)for(int i=-2;i<=2;i++){float x=float(i)*.028;I=max(I,seg(p,vec2(x*.4,-.04),vec2(x*1.9,.06-abs(x)*.6),th));}if(spot(w,.17,6.,p,r)==5.&&r<.25)I=max(I,1.-smoothstep(th,th*1.8,length(p)));}
 else if(t==1.){/* grassland: a few small tufts */if(spot(w,.46,7.,p,r)==1.&&r<.45)for(int i=-1;i<=1;i++){float x=float(i)*.035;I=max(I,seg(p,vec2(x*.7,-.035),vec2(x*1.8,.045-abs(x)*.5),th)*.85);}}
 else if(t==4.){/* tundra: short flat strokes */if(spot(w,.42,8.,p,r)==4.&&r<.6){I=max(seg(p,vec2(-.09,0.),vec2(.07,0.),th*.9),seg(p,vec2(-.03,-.045),vec2(.10,-.045),th*.8))*.75;}}
 else if(t==7.){/* marsh: still water, with reeds */if(spot(w,.40,9.,p,r)==7.&&r<.85){I=max(seg(p,vec2(-.13,-.03),vec2(.13,-.03),th),seg(p,vec2(-.06,-.075),vec2(.08,-.075),th*.9));for(int i=-1;i<=1;i++){float x=float(i)*.04;I=max(I,seg(p,vec2(x*.8,-.03),vec2(x*1.7,.065-abs(x)*.5),th));}}}
 else if(t==6.){/* badlands: broken ground */if(spot(w,.42,10.,p,r)==6.&&r<.6){I=max(seg(p,vec2(-.11,-.03),vec2(-.03,.05),th),max(seg(p,vec2(-.03,.05),vec2(.03,-.01),th),seg(p,vec2(.03,-.01),vec2(.12,.03),th)));}}
 else if(t==9.||t==10.){/* hills: a brow with strokes under it; highland: strokes alone */if(spot(w,.62,11.,p,r)==t&&r<.55){float R=length(p-vec2(0.,-.12)),a=atan(p.x,p.y+.12);if(t==9.)I=(1.-smoothstep(th*.8,th*1.6,abs(R-.20)))*step(abs(a),.95);float n=abs(fract(a*4.5)-.5)/4.5*R;I=max(I,(1.-smoothstep(th*.6,th*1.2,n))*step(abs(a),.95)*step(.115,R)*step(R,.185)*.75);}}
 return I*k;}
void main(){vec2 pc=gl_FragCoord.xy;float K=uTo.y/1000.;vec2 q=pc/K+uOff,u=pc/uTo;
 vec2 wob=vec2(vn(q*.07),vn(q*.07+31.))-.5+(vec2(vn(q*.25+5.),vn(q*.25+51.))-.5)*.4;vec2 uv=(pc+wob*2.2*K)/uTo;
 vec4 g0,g1,g2;float ax;get(uv,g0,g1,g2,ax);float m=cls(g2.x);vec2 w=g2.yw;
 vec3 paper=sheet(q,u),ink=vec3(.215,.130,.070),c=paper;float I=0.;
 float grain=vn(q*.6)*.5+vn(q*1.1+9.)*.5,pool=fbm(w*1.5+4.);
 if(m<4.||m>6.5){/* land and what stands on it: a thin faded wash, then the pen */
  vec3 a=clamp(g0.rgb,0.,1.);if(m==8.)a=texture(uPic,uv).rgb;float hot=m==8.?smoothstep(.22,.42,a.r-a.b):0.;float hi=max(a.r,max(a.g,a.b))+.001;vec3 t=pow(a/hi,vec3(.85));float y=dot(a,vec3(.3,.55,.15));t=mix(vec3(dot(t,vec3(.33))),t,.80);
  float amt=(m==1.?.46:m==1.5?.22:m==7.?.25:.62)*(.70+.6*pool);if(m==3.)amt=.62;if(m==8.)amt=mix(.55,.95,hot);
  if(m==1.){/* each kind of land its own faded colour, running a little into the next */vec2 j=(vec2(fbm(w*2.6),fbm(w*2.6+40.))-.5)*.7;vec3 k=(tint(land(w+j+vec2(.2,.1)))+tint(land(w+j+vec2(-.2,.1)))+tint(land(w+j-vec2(0.,.22))))/3.;float ps=smoothstep(.05,.20,distance(a,vec3(.66,.60,.50))),bare=smoothstep(.80,.92,min(a.r,min(a.g,a.b)));t=mix(t,k,.72*step(-.02,g2.z)*(1.-bare)*ps);amt=mix(mix(amt,.74,1.-bare),.22,1.-ps);}
  if(g2.x>10.5){/* smoke: a grey wash, darker underneath */float sm=smoothstep(.25,.75,y);t=mix(vec3(.50,.45,.42),vec3(.86,.82,.76),sm);amt=.85;}
  float seen=smoothstep(.2,.8,ax);amt*=mix(.10,1.,seen);/* land out of sight: the pen alone */
  c=paper*mix(vec3(1.),t*mix(.80,1.06,smoothstep(.15,.8,y)),amt);
  if(m==7.&&y>.85)c=mix(paper,vec3(.97,.94,.86),.55);
  if(m==1.)c=mix(c,vec3(.975,.955,.900),smoothstep(.80,.92,min(a.r,min(a.g,a.b)))*.75);
  float lit=m==8.?mix(clamp(y*1.1,0.,.5),1.,hot):g0.w;float dark=1.-smoothstep(.06,.55,lit);if(m==1.||m==1.5)dark*=.75;c*=1.-.22*dark*(.4+.6*seen);
  I=max(I,hatch(q,.72,4.2,.62)*smoothstep(.35,.75,dark)*.55*(m==1.?.8:1.));if(m!=1.&&m!=1.5)I=max(I,hatch(q,2.25,4.6,.5)*smoothstep(.85,1.,dark)*.38);
  if(m==1.)I=max(I,marks(w,g1.w*.53/uTo.y,g2.z)*.78);
 }else if(m==4.){float dep=ax,riv=smoothstep(.66,.88,g1.z),far=smoothstep(.02,.75,g1.y);
  c=paper*mix(vec3(1.),mix(vec3(.64,.83,.80),vec3(.82,.89,.82),far),mix(.80,.62,far)*(.75+.5*pool)*mix(.30,1.,smoothstep(.40,.62,g0.w)));
  /* the engraver's lines that echo the shore */
  if(riv<.5){vec2 e=1./uTo;float dx=(texture(uD2,uv+vec2(e.x*2.,0.)).y-texture(uD2,uv-vec2(e.x*2.,0.)).y)/4.,dy=(texture(uD2,uv+vec2(0.,e.y*2.)).y-texture(uD2,uv-vec2(0.,e.y*2.)).y)/4.;float gd=max(length(vec2(dx,dy))*K,1e-5);
   float L=0.;float lv=.07;for(int k=0;k<5;k++){L=max(L,(1.-smoothstep(.45,1.15,abs(dep-lv)/gd))*(.75-.13*float(k)));lv+=.055+.018*float(k);}L*=step(gd,.05)*smoothstep(.0015,.003,gd);I=max(I,L*smoothstep(.18,.42,vn(q*.06+4.)));
   /* small waves further out */
   vec2 wq=w*vec2(1.25,2.0);wq.x+=.5*mod(floor(wq.y),2.);vec2 id=floor(wq);vec2 f=fract(wq)-.5-(vec2(h21(id+1.),h21(id+5.))-.5)*vec2(.45,.35);float on=step(.60,h21(id))*smoothstep(.35,.6,dep);
   float wv=f.y+.055*abs(sin(f.x*15.7));float th=.022;I=max(I,(1.-smoothstep(th*.5,th,abs(wv)))*step(abs(f.x),.30)*on*.62);}
  else{I=max(I,hatch(w*60.,1.45,11.,.5)*.18);}
  I=max(I,hatch(q,.72,4.2,.5)*(1.-smoothstep(.55,.8,g0.w))*smoothstep(.45,.5,g0.w)*.25);
 }else if(m==6.){c=paper*.97;I=0.;}
 vec2 hp=.33/uTo;vec3 ln=(lines(uv+hp,.62*K)+lines(uv-hp,.62*K))*.5;/* twice, so thin lines hold still when the map moves */float press=.60+.40*smoothstep(.25,.6,vn(q*.05+70.));float l=max(max(ln.x*.95,ln.y*.55),ln.z)*press;if(m>=5.&&m<=6.)l=0.;if(m==1.||m==4.)l=max(l*.9,ln.z*press);
 if(m==1.||m==1.5)l=max(l,(roadside(uv+hp,.62*K)+roadside(uv-hp,.62*K))*.5*press);
 float far=smoothstep(1.1,2.4,g1.w/uDist);I=max(I,l)*(1.-.45*far);
 c=mix(c,c*ink*1.15+ink*.12,clamp(I,0.,1.)*(.80+.25*grain));
 if(m==5.){c=mix(g0.rgb,paper*g0.rgb,.45)*(.90+.14*grain);c=mix(c,ink*1.3,(1.-smoothstep(.54,.62,ax))*.8);}
 if(m==6.){/* unknown land: bare parchment, its edge dotted */float a=g0.x;float dt=step(.5,fract((q.x+q.y*.3)/9.));I=(1.-smoothstep(.02,.10,abs(a-.52)))*dt*.55;c=mix(c,ink,I);}
 c=mix(c,paper*.95,far*.18);
 o=vec4(c,1.);}`;
var AB=AL+`/* a woodblock print: flat colour in a few blocks, graded by hand, a bold key block over it */
vec3 wtint(float t){return t<.5?vec3(.90,.83,.66):t<1.5?vec3(.56,.68,.45):t<2.5?vec3(.86,.74,.42):t<3.5?vec3(.93,.82,.60):t<4.5?vec3(.80,.83,.76):t<5.5?vec3(.82,.64,.36):t<6.5?vec3(.80,.47,.32):t<7.5?vec3(.42,.60,.53):t<8.5?vec3(.44,.58,.40):t<9.5?vec3(.62,.70,.44):t<10.5?vec3(.74,.66,.48):vec3(.66,.64,.60);}
float scales(vec2 p,float px){/* the old wave pattern: rows of overlapping arcs */float I=0.;for(int k=0;k<2;k++){vec2 g=p;float row=floor(g.y*2.)-float(k);vec2 c=vec2((floor(g.x-.5*mod(row,2.))+.5+.5*mod(row,2.)),row*.5);float r=distance(g*vec2(1.,1.),c);if(r<.56&&g.y>=c.y){for(int i=1;i<4;i++)I=max(I,1.-smoothstep(px,px*2.,abs(r-.18*float(i))));return I;}}return I;}
void main(){vec2 pc=gl_FragCoord.xy;float K=uTo.y/1000.;vec2 q=pc/K+uOff,u=pc/uTo;
 vec2 wob=vec2(vn(q*.06),vn(q*.06+31.))-.5;vec2 uv=(pc+wob*2.2*K)/uTo,uc=uv+vec2(1.3,-1.0)*K/uTo;/* the colour blocks sit a hair off the lines */
 vec4 g0,g1,g2;float ax;get(uc,g0,g1,g2,ax);float m=cls(g2.x);vec2 w=g2.yw;
 vec3 paper=vec3(.955,.915,.820),ink=vec3(.085,.105,.165),pru=vec3(.075,.215,.400),c=paper;
 float gr=vn(vec2(q.x*.010+vn(q*.012)*1.2,q.y*.55+vn(q*vec2(.006,.05))*9.)),gf=vn(vec2(q.x*.03,q.y*1.9+3.));float grain=(gr-.5)*.125+(gf-.5)*.08;
 float pool=fbm(w*.55+4.);float I=0.;
 if(m<4.||m>6.5){vec3 a=clamp(g0.rgb,0.,1.);float seen=smoothstep(.2,.8,ax);
  if(m==8.){a=texture(uPic,uc).rgb;float hot=smoothstep(.22,.42,a.r-a.b);c=g2.x>10.5?mix(vec3(.36,.38,.44),vec3(.72,.71,.70),smoothstep(.3,.6,a.g)):mix(vec3(.21,.22,.27),vec3(.86,.25,.13),smoothstep(.3,.6,hot));}
  else if(m==1.){vec2 j=(vec2(fbm(w*2.2),fbm(w*2.2+40.))-.5)*.5;vec3 k=wtint(land(w+j));float ps=smoothstep(.05,.20,distance(a,vec3(.66,.60,.50))),bare=smoothstep(.80,.92,min(a.r,min(a.g,a.b))),sd=1.-smoothstep(-.05,.02,g2.z);
   c=mix(vec3(.88,.80,.65),k,ps);c=mix(c,vec3(.965,.955,.925),bare);c=mix(c,vec3(.93,.85,.68),sd);c*=mix(.90,1.08,smoothstep(.3,.7,pool));}
  else if(m==1.5)c=g2.x<2.5?vec3(.80,.66,.47):vec3(.88,.80,.65);
  else if(m==7.){/* the mountain: white above, graded down into blue-grey */float h=g2.z;vec3 rock=mix(vec3(.60,.62,.55),vec3(.30,.38,.50),smoothstep(.15,.95,h+(vn(w*3.)-.5)*.25));c=min(a.r,a.b)>.86?vec3(.975,.970,.950):rock;}
  else{float y=dot(a,vec3(.3,.55,.15));vec3 t=mix(vec3(y),a,1.05);if(m==3.){/* leaves in three blocks of green, or orange */float k=smoothstep(-.02,.06,a.g-a.r);t=mix(mix(vec3(.80,.42,.20),vec3(.88,.62,.28),step(.52,y)),y<.32?vec3(.17,.33,.29):y<.48?vec3(.29,.47,.33):vec3(.47,.61,.36),k);}
   else{float red=smoothstep(.12,.25,a.r-a.g)*smoothstep(.10,.2,a.r-a.b),blu=smoothstep(.04,.12,a.b-a.r);t=mix(t,vec3(.76,.29,.20)*mix(.82,1.12,y*1.6),red*.8);t=mix(t,mix(pru,vec3(.42,.60,.72),smoothstep(.3,.7,y)),blu*.85);t=mix(t,paper*.99,smoothstep(.68,.80,y)*(1.-red)*(1.-blu)*.8);}
   c=t;}
  float lit=m==8.?1.:g0.w;float sh=1.-smoothstep(.20,.30,lit);if(m==1.||m==1.5)sh*=.8;c=mix(c,c*vec3(.62,.70,.84),sh*.85);/* one flat shade */
  c=mix(c,mix(vec3(dot(c,vec3(.33))),paper,.45)*vec3(.94,.97,1.02),(1.-seen)*.85);
 }else if(m==4.){float dep=ax,riv=smoothstep(.66,.88,g1.z),seen=smoothstep(.40,.62,g0.w);
  float d=smoothstep(.10,.75,max(g1.y,dep*.5));float band=smoothstep(.30,.95,u.y+(vn(q*.01)-.5)*.1);
  c=mix(vec3(.62,.78,.79),vec3(.26,.48,.62),smoothstep(.03,.40,dep));c=mix(c,pru,clamp(d*.85+band*.30*d,0.,1.));c=mix(c,vec3(.30,.52,.64),riv*.8);
  /* white water along the shore, then a second, broken edge */
  float f=(vn(w*7.)-.5)*.05;float e1=1.-smoothstep(.045,.055,dep+f),e2=(1.-smoothstep(.010,.016,abs(dep-.15+f*1.3)))*step(.42,vn(w*2.3+7.));c=mix(c,paper*1.02,max(e1,e2)*(1.-riv));
  float px=g1.w*1.06/uTo.y*K*1.0;float sc=scales(w*1.9,.028+px*1.0);c=mix(c,mix(paper,vec3(.62,.78,.84),.35),sc*smoothstep(.35,.7,d)*.34*(1.-smoothstep(28.,52.,uDist)*.75)*(1.-riv));
  float shd=step(.45,g0.w)*(1.-smoothstep(.55,.75,g0.w));c=mix(c,c*vec3(.70,.78,.88),shd*.6*seen);c=mix(c,mix(vec3(dot(c,vec3(.33))),paper,.35),(1.-seen)*.55);
 }else if(m==5.){c=mix(g0.rgb,g0.rgb*paper,.35);c=mix(c,ink,(1.-smoothstep(.54,.64,ax)));}
 else{/* drifting mist, in flat bands with a drawn edge */float a=ax;float b=smoothstep(.45,.55,vn(vec2(q.x*.004,q.y*.018)+3.));c=mix(vec3(.945,.890,.760),vec3(.920,.845,.680),b);c=mix(c,vec3(.985,.965,.905),(1.-smoothstep(.55,.95,a))*.9);I=(1.-smoothstep(.03,.07,abs(a-.52)))*.8;}
 vec2 hp=.33/uTo;float th=1.0*K*(.8+.5*vn(q*.03+9.));vec3 ln=(lines(uv+hp,th)+lines(uv-hp,th))*.5;float far=smoothstep(26.,60.,uDist);
 if(m<5.||m>6.5)I=max(I,max(max(ln.x,ln.y*.6),m==4.||m==1.?ln.z*.9:0.)*(1.-.35*far));
 if(m==1.||m==1.5)I=max(I,(roadside(uv+hp,.8*K)+roadside(uv-hp,.8*K))*.5*(1.-.45*far));
 c*=1.+grain*(m==4.?1.5:1.);c=mix(c,ink,clamp(I,0.,1.)*(.93+grain));
 c*=.985+.03*vn(q*1.3);o=vec4(clamp(c,0.,1.),1.);}`;
/* night: the same painters by moonlight (dark), AG what shines spread out, QV and QF the light of one lamp, AN all of it put together */
function dark(s){return s.replace("return mix(c,vec3(.50,.66,.80),f);}","return mix(c,vec3(.020,.040,.095),f);}").replace("vec3 G=a*1.9;","vec3 G=a*2.4;")
 .replace("vec3 L=a*(vec3(1.,.86,.64)*1.72*d*s+mix(vec3(.20,.17,.13),vec3(.36,.45,.60),n.y*.5+.5)*.80);",`a=mix(vec3(dot(a,vec3(.3,.55,.15))),a,.80);vec3 L=a*(vec3(.36,.52,.92)*.95*d*s+mix(vec3(.036,.050,.105),vec3(.075,.120,.250),n.y*.5+.5)*1.15);
 vec3 E=vec3(0.);if(vM>6.5&&vM<7.5&&n.y<.24&&vC.a>.5&&!(vC.r>vC.b*1.75&&vC.r<.62)&&vC.g<vC.r*1.03){/* lit windows */vec2 h1=length(n.xz)>.02?normalize(n.xz):vec2(0.,1.);vec2 g=vec2(dot(vP.xz,vec2(-h1.y,h1.x))*14.,vP.y*12.5+.30);vec2 f=abs(fract(g)-.5);float r=h21(floor(g)+floor(h1*3.)+floor(vP.xz*.7));float on=step(.56,r)*step(.06,vP.y);float wn=(1.-smoothstep(.15,.22,f.x))*(1.-smoothstep(.21,.29,f.y));float l=1.-smoothstep(.15,.5,px*14.);E=mix(vec3(1.,.47,.13),vec3(1.,.62,.24),fract(r*17.))*mix(.11,wn*on*.95,l);}
 if(vM>2.5&&vM<3.5&&vC.a>.5){/* lanterns in the streets */vec2 g=vP.xz*1.55;vec2 i=floor(g);float b=0.;for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 k=i+vec2(x,y);vec2 q=k+.5+(vec2(h21(k),h21(k+9.))-.5)*.7-g;b+=step(.28,h21(k+4.))*(exp(-dot(q,q)*9.)*.70+exp(-dot(q,q)*900.)*3.);}E+=a*vec3(1.,.62,.28)*b*1.5;}
 if(vM>6.5&&vM<7.5&&vC.a>.5)E+=a*vec3(1.,.60,.28)*.20*smoothstep(.42,.0,vP.y);L+=E;`)}
var AG=`#version 300 es
precision highp float;uniform sampler2D uPic;uniform vec2 uTo;out vec4 o;
/* only what shines, spread out softly */
void main(){vec2 uv=gl_FragCoord.xy/uTo;float st=uTo.y/1000.;vec3 s=vec3(0.);float W=0.;for(int i=0;i<40;i++){float f=float(i)+.5,r=sqrt(f/40.)*20.*st,a=f*2.39996;vec3 c=texture(uPic,uv+vec2(cos(a),sin(a))*r/uTo).rgb;float g=exp(-f*.075);s+=max(c-vec3(.45),0.)*step(c.b*1.12,c.r)*vec3(1.25,.95,.62)*g;W+=g;}o=vec4(s/W*1.5,1.);}`;
var QV=`#version 300 es
layout(location=0)in vec3 p;layout(location=1)in vec4 n;layout(location=2)in vec4 c;uniform mat4 uVP;uniform float uGo;uniform vec3 uRx;uniform vec3 uUy;uniform float uR;out vec3 vH;out vec2 vQ;out vec4 vC;
void main(){vH=p+vec3(uGo,0.,0.);vQ=n.xy/127.*1.12;vC=c;gl_Position=uVP*vec4(vH+(normalize(uRx)*vQ.x+normalize(uUy)*vQ.y)*uR,1.);}`,QF=AL+`in vec3 vH;in vec2 vQ;in vec4 vC;uniform float uR;
/* one lamp: a pool of light on whatever stands round it, and the flame itself unless something hides it */
void main(){vec2 uv=gl_FragCoord.xy/uTo;vec4 g0,g1,g2;float ax;get(uv,g0,g1,g2,ax);float m=cls(g2.x);vec3 c=vec3(0.),fire=vC.rgb;
 if(m!=4.&&m!=5.&&m!=6.){vec3 d=vH-g2.yzw;float r=length(d),a=max(1.-r/uR,0.);a*=a;float l=max(dot(g1.xyz,d/max(r,.001)),0.)*.75+.25;vec3 k=mix(vec3(dot(g0.rgb,vec3(.35,.45,.2))),g0.rgb,.45);c=(k*.9+.05)*fire*a*l*mix(.95,.55,smoothstep(20.,50.,length(vH-uEye)));}
 float q=length(vQ)*uR,px=g1.w*.53/uTo.y,s=max(.017,px*1.15);if(distance(vH,uEye)<g1.w+.10&&m!=6.)c+=mix(fire,vec3(1.,.93,.78),.55)*exp(-q*q/(s*s))+fire*exp(-q*q/(s*s*12.))*.16;
 o=vec4(c*vC.a,1.);}`;
var AN=AL+`/* the light of the moon is in the picture already; here it glows, and lights the water */
uniform sampler2D uRaw;
void main(){vec2 uv=gl_FragCoord.xy/uTo;float K=uTo.y/1000.;vec4 g0,g1,g2;float ax;get(uv,g0,g1,g2,ax);float m=cls(g2.x);vec2 w=g2.yw;vec3 c=texture(uRaw,uv).rgb;
 if((m==2.||m==3.)&&land(w)<.5)c=mix(c,g0.rgb*vec3(.20,.27,.42),smoothstep(.16,.34,c.r-c.b));/* nobody lights a sail */
 if(m==4.){float dep=ax,seen=smoothstep(.40,.62,g0.w);float y=dot(c,vec3(.3,.55,.15));c=mix(vec3(.032,.085,.190),vec3(.080,.225,.350),smoothstep(.15,.75,y));
  float foam=1.-smoothstep(.0,.05,dep);c+=vec3(.20,.28,.38)*foam*.55;
  /* the moon's path, broken by the ripples */vec2 r=w*vec2(1.6,7.5);float rp=vn(r)*.6+vn(r*2.3+7.)*.4,px=abs(uv.x-.68-(uv.y-.5)*.12+(vn(w*2.)-.5)*.05);float path=exp(-px*px*22.);c+=vec3(.52,.64,.82)*smoothstep(.62,.80,rp)*path*.55*seen;c+=vec3(.20,.28,.42)*smoothstep(.70,.86,rp)*.20;
  /* lights from the shore, drawn out down the water */vec3 R=vec3(0.);float sw=(vn(w*vec2(3.,16.))-.5)*7.*K/uTo.x;for(int i=1;i<9;i++){float d=float(i)*7.;R+=texture(uPic,uv+vec2(sw*float(i)*.35,d*K/uTo.y)).rgb*exp(-float(i)*.28);}c+=max(R-.12,0.)*vec3(1.,.80,.55)*.40*(.55+.9*rp);c*=mix(.62,1.,seen);}
 else if(m==6.){float a=ax;float d=1.-smoothstep(0.,1.,g0.y);c=mix(vec3(.052,.075,.135),vec3(.115,.150,.235),smoothstep(.15,.85,g0.y));}
 else if(m==5.){c=g0.rgb*(.80+.35*smoothstep(.55,.75,ax));}
 vec3 b=texture(uPic,uv).rgb;c+=b*(m==5.?.15:.85);
 c*=mix(1.,1.32,smoothstep(20.,55.,uDist));/* from high up it would get too dark to read */
 vec2 e=uv-.5;c*=1.-.35*dot(e,e)*1.4;c=mix(c,c*c*(3.-2.*c),.18);o=vec4(clamp(c,0.,1.),1.);}`;
/* color: painted over the finished colours, evened out first (soft). Else from what a painter needs to know alone */
var STYLES={watercolor:{f:AW,color:1,soft:AK},parchment:{f:AP},woodblock:{f:AB},night:{f:AN,color:1,soft:AG,dark:1}};
/* the same corner is stored once: the graphics card then works it out once */
var pH=new Int32Array(1<<17),pV=new Uint32Array(1<<17);
function pack(m){var n=m.n,u=new Uint32Array(m.buf,0,n*5),size=1<<17,i,j,k,h,e,c=0;while(size<n*2)size*=2;if(pH.length<size)pH=new Int32Array(size);else pH.fill(0);size=pH.length;if(pV.length<n*5)pV=new Uint32Array(n*5);var ix=new Uint32Array(n),M=size-1;
 for(i=0,j=0;i<n;i++,j+=5){var a=u[j],b=u[j+1],d=u[j+2],f=u[j+3],g=u[j+4];h=Math.imul(a,0x9E3779B1)^Math.imul(b,0x85EBCA6B)^Math.imul(d,0xC2B2AE35)^Math.imul(f,0x27D4EB2F)^Math.imul(g,0x165667B1);h^=h>>>15;h=Math.imul(h,0x2C1B3C6D);h^=h>>>13;h&=M;
  while(e=pH[h]){k=(e-1)*5;if(pV[k]===a&&pV[k+1]===b&&pV[k+2]===d&&pV[k+3]===f&&pV[k+4]===g)break;h=h+1&M}
  if(e)ix[i]=e-1;else{k=c*5;pV[k]=a;pV[k+1]=b;pV[k+2]=d;pV[k+3]=f;pV[k+4]=g;ix[i]=c++;pH[h]=c}}
 return{n:c,v:new Uint8Array(pV.buffer,0,c*20),i:ix}}
M3.pack=pack;
M3.create=function(canvas){
 var gl=canvas.getContext("webgl2",{antialias:false,alpha:false,depth:false,powerPreference:"high-performance"});if(!gl)return null;
 function prog(v,f){var p=gl.createProgram();[[gl.VERTEX_SHADER,v],[gl.FRAGMENT_SHADER,f]].forEach(function(x){var s=gl.createShader(x[0]);gl.shaderSource(s,x[1]);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s)||"shader");gl.attachShader(p,s)});gl.linkProgram(p);
  if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p)||"link");
  var u={};for(var i=0,n=gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i<n;i++){var a=gl.getActiveUniform(p,i);u[a.name]=gl.getUniformLocation(p,a.name)}return{p:p,u:u}}
 var P={main:prog(VS,FS()),vol:prog(VS,FS(1)),water:prog(VS,WF),bord:prog(VS,BF),clo:prog(VS,CF),puff:prog(KV,KF),sh:prog(SV,SF),put:prog(TV,TF)};
 var layers={land:{},things:{},small:{},smallF:{},units:{},water:{},borders:{},clouds:{},glow:{},glowF:{},landF:{},thingsF:{},waterF:{}};      /* layer -> block id -> mesh on the card; F: the far view's */
 var SZ=Math.min(4096,gl.getParameter(gl.MAX_TEXTURE_SIZE)),tex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tex);gl.texStorage2D(gl.TEXTURE_2D,1,gl.DEPTH_COMPONENT24,SZ,SZ);
 [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],[gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE],[gl.TEXTURE_COMPARE_FUNC,gl.LEQUAL]].forEach(function(x){gl.texParameteri(gl.TEXTURE_2D,x[0],x[1])});
 var fb=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,fb);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,tex,0);gl.drawBuffers([gl.NONE]);gl.bindFramebuffer(gl.FRAMEBUFFER,null);
 /* NOISE: 256 x 256 random dots that repeat; green holds the dot (37,17) further on, for noise in depth */
 var ntex=gl.createTexture();(function(){var n=256,r=new Uint8Array(n*n),d=new Uint8Array(n*n*2),s=20261224,i,x,y;for(i=0;i<n*n;i++){s=Math.imul(s^s>>>15,1|s);s=s+0x6D2B79F5|0;var t=Math.imul(s^s>>>15,1|s);t^=t+Math.imul(t^t>>>7,61|t);r[i]=(t^t>>>14)>>>24}
  for(y=0;y<n;y++)for(x=0;x<n;x++){i=y*n+x;d[i*2]=r[i];d[i*2+1]=r[(y+17)%n*n+(x+37)%n]}
  gl.bindTexture(gl.TEXTURE_2D,ntex);gl.texStorage2D(gl.TEXTURE_2D,1,gl.RG8,n,n);gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,n,n,gl.RG,gl.UNSIGNED_BYTE,d);[[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.REPEAT],[gl.TEXTURE_WRAP_T,gl.REPEAT]].forEach(function(x){gl.texParameteri(gl.TEXTURE_2D,x[0],x[1])})})();
 /* the picture is drawn here with smooth edges, then put on the canvas. Not the canvas's own
    antialiasing: Anki 26.08's web engine then colours every pixel many times over, 10x slower */
 var pic=null,pics=[null,null],straight=null;/* 1: a smaller one, for moving on a computer that can't keep up. straight: it can go onto the canvas without a copy between */
 function room(k){var i=k<1?1:0,w=Math.round(canvas.width*k),h=Math.round(canvas.height*k);pic=pics[i];if(pic&&pic.w===w&&pic.h===h)return;if(pic){gl.deleteFramebuffer(pic.f);gl.deleteFramebuffer(pic.g);gl.deleteRenderbuffer(pic.c);gl.deleteRenderbuffer(pic.d);gl.deleteTexture(pic.t)}
  var n=Math.min(4,gl.getParameter(gl.MAX_SAMPLES));pic=pics[i]={w:w,h:h,f:gl.createFramebuffer(),g:gl.createFramebuffer(),c:gl.createRenderbuffer(),d:gl.createRenderbuffer(),t:gl.createTexture()};
  gl.bindRenderbuffer(gl.RENDERBUFFER,pic.c);gl.renderbufferStorageMultisample(gl.RENDERBUFFER,n,i||straight===false?gl.RGBA8:gl.RGB8,w,h);gl.bindRenderbuffer(gl.RENDERBUFFER,pic.d);gl.renderbufferStorageMultisample(gl.RENDERBUFFER,n,gl.DEPTH_COMPONENT24,w,h);
  gl.bindFramebuffer(gl.FRAMEBUFFER,pic.f);gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.RENDERBUFFER,pic.c);gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,pic.d);
  if(!i&&straight===null){/* tried once: some computers' canvases are of another kind */gl.getError();gl.bindFramebuffer(gl.READ_FRAMEBUFFER,pic.f);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,null);gl.blitFramebuffer(0,0,w,h,0,0,w,h,gl.COLOR_BUFFER_BIT,gl.NEAREST);straight=gl.checkFramebufferStatus(gl.READ_FRAMEBUFFER)===gl.FRAMEBUFFER_COMPLETE&&gl.getError()===0;if(!straight){pic.w=0;return room(k)}}
  if(!i&&straight)return;
  gl.bindTexture(gl.TEXTURE_2D,pic.t);gl.texStorage2D(gl.TEXTURE_2D,1,gl.RGBA8,w,h);[[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]].forEach(function(x){gl.texParameteri(gl.TEXTURE_2D,x[0],x[1])});
  gl.bindFramebuffer(gl.FRAMEBUFFER,pic.g);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,pic.t,0)}
 /* the painter's sheets, made the first time a painted style is picked and given back when it isn't */
 var art=null,brush={},unable=false;
 function painter(look){if(unable)return null;if(!gl.getExtension("EXT_color_buffer_float")){unable=true;return null}
  if(!brush[look])try{if(!brush.dat)brush.dat=prog(VS,GF);var S=STYLES[look];if(S.dark&&!brush.dark){brush.lamp=prog(QV,QF);brush.dark={main:prog(VS,dark(FS())),vol:prog(VS,dark(FS(1))),water:prog(VS,dark(WF)),clo:prog(VS,dark(CF))}}if(S.soft&&!brush[look+"~"])brush[look+"~"]=prog(TV,S.soft);brush[look]=prog(TV,S.f)}catch(e){unable=true;if(window.console)console.warn("Realm Empires: map style ("+e+")");return null}return brush[look]}
 function noArt(){if(!art)return;[art.c,art.k].concat(art.t).forEach(function(t){gl.deleteTexture(t)});gl.deleteRenderbuffer(art.d);[art.cf,art.kf,art.f].forEach(function(f){gl.deleteFramebuffer(f)});art=null}
 function noPics(){pics.forEach(function(p){if(!p)return;gl.deleteFramebuffer(p.f);gl.deleteFramebuffer(p.g);gl.deleteRenderbuffer(p.c);gl.deleteRenderbuffer(p.d);gl.deleteTexture(p.t)});pic=null;pics=[null,null]}
 function sheets(w,h){if(art&&art.w===w&&art.h===h)return art;noArt();var i;art={w:w,h:h,kw:Math.round(w*.6),kh:Math.round(h*.6),t:[],cf:gl.createFramebuffer(),kf:gl.createFramebuffer(),f:gl.createFramebuffer(),d:gl.createRenderbuffer()};
  function T(fmt,sm,w,h){var t=gl.createTexture(),f=sm?gl.LINEAR:gl.NEAREST;gl.bindTexture(gl.TEXTURE_2D,t);gl.texStorage2D(gl.TEXTURE_2D,1,fmt,w,h);[[gl.TEXTURE_MIN_FILTER,f],[gl.TEXTURE_MAG_FILTER,f],[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]].forEach(function(x){gl.texParameteri(gl.TEXTURE_2D,x[0],x[1])});return t}
  function on(f,k,t){gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0+k,gl.TEXTURE_2D,t,0)}
  gl.activeTexture(gl.TEXTURE0);gl.bindRenderbuffer(gl.RENDERBUFFER,art.d);gl.renderbufferStorage(gl.RENDERBUFFER,gl.DEPTH_COMPONENT24,w,h);
  on(art.kf,0,art.k=T(gl.RGBA8,1,art.kw,art.kh));on(art.cf,0,art.c=T(gl.RGBA8,1,w,h));gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,art.d);
  for(i=0;i<3;i++)on(art.f,i,art.t[i]=T(i<2?gl.RGBA8:gl.RG32F,0,w,h));gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,art.d);gl.drawBuffers([gl.COLOR_ATTACHMENT0,gl.COLOR_ATTACHMENT1,gl.COLOR_ATTACHMENT2]);return art}
 /* the cloud pattern: CLOUD map units across, mirrored beyond */
 var CLOUD=[-10,-10,100],ctex=null,lapped=0;
 function clouds(){if(ctex)gl.deleteTexture(ctex);lapped=R.wide;CLOUD=lapped?[-12,-12,lapped]:[-10,-10,100];var n=Math.min(4096,gl.getParameter(gl.MAX_TEXTURE_SIZE)),f=gl.createFramebuffer();ctex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,ctex);gl.texStorage2D(gl.TEXTURE_2D,Math.log2(n)+1|0,gl.RG8,n,n);
  [[gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],[gl.TEXTURE_WRAP_S,lapped?gl.REPEAT:gl.MIRRORED_REPEAT],[gl.TEXTURE_WRAP_T,gl.MIRRORED_REPEAT]].forEach(function(x){gl.texParameteri(gl.TEXTURE_2D,x[0],x[1])});
  gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,ctex,0);gl.viewport(0,0,n,n);gl.disable(gl.DEPTH_TEST);gl.disable(gl.BLEND);
  gl.useProgram(P.puff.p);gl.uniform3fv(P.puff.u.uBox,CLOUD);gl.uniform1f(P.puff.u.uLap,lapped);gl.uniform3fv(P.puff.u.uSun,R.sun);gl.uniform1i(P.puff.u.uNoise,2);gl.activeTexture(gl.TEXTURE2);gl.bindTexture(gl.TEXTURE_2D,ntex);gl.activeTexture(gl.TEXTURE0);gl.bindVertexArray(null);gl.drawArrays(gl.TRIANGLES,0,3);
  gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.deleteFramebuffer(f);gl.generateMipmap(gl.TEXTURE_2D)}
 /* is a block's bounding ball inside this view? (planes read straight off the matrix) */
 function seen(m,b){for(var i=0;i<4;i++){var s=i&1?-1:1,r=i>>1,A=m[3]+s*m[r],B=m[7]+s*m[4+r],C=m[11]+s*m[8+r],D=m[15]+s*m[12+r];if(A*b[0]+B*b[1]+C*b[2]+D<-b[3]*Math.hypot(A,B,C))return false}return true}
 /* the same for a block of a looping map, where it stands now */
 function here(m,b){var o=R.shift(b);return seen(m,o?[b[0]+o,b[1],b[2],b[3]]:b)}
 var shade0=null,shadeM=null;/* what the shadow picture was drawn for, and its matrix */
 var R={gl:gl,sun:norm([-.62,.86,.42]),drawn:0,
  info:function(){var e=gl.getExtension("WEBGL_debug_renderer_info");return String(e?gl.getParameter(e.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER))},
  /* put a mesh in a layer under this id, replacing what was there; an empty mesh clears it. ball: [x,y,z,r] */
  set:function(layer,id,m,ball){var L=layers[layer],old=L[id];if(/^(land|things|units)/.test(layer)&&(!shadeM||!ball||here(shadeM,ball)))shade0=null;/* out of the shadow picture's reach: it stays good */
   if(!m||!m.n){if(old){gl.deleteBuffer(old.b);gl.deleteBuffer(old.x);gl.deleteVertexArray(old.va);delete L[id]}return}
   if(!old){old=L[id]={va:gl.createVertexArray(),b:gl.createBuffer()};gl.bindVertexArray(old.va);gl.bindBuffer(gl.ARRAY_BUFFER,old.b);
    gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,3,gl.FLOAT,false,20,0);gl.enableVertexAttribArray(1);gl.vertexAttribPointer(1,4,gl.BYTE,false,20,12);gl.enableVertexAttribArray(2);gl.vertexAttribPointer(2,4,gl.UNSIGNED_BYTE,true,20,16);gl.bindVertexArray(null)}
   var x=m.x;if(x)old.v=m.v;else{old.v=/^(land|things)/.test(layer)?m.volcanoLast():0;x=pack(m)}gl.bindVertexArray(old.va);gl.bindBuffer(gl.ARRAY_BUFFER,old.b);gl.bufferData(gl.ARRAY_BUFFER,x.v,gl.STATIC_DRAW);if(!old.x)old.x=gl.createBuffer();gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,old.x);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,x.i,gl.STATIC_DRAW);gl.bindVertexArray(null);old.n=m.n;old.ball=ball},
  /* wide: how far round a looping map is, 0 on one with edges. Every block is drawn once, at
     the copy nearest the camera; what lies all around (a ball of 1e3 or more) comes along */
  wide:0,lap:function(x){return this.wide?this.wide*Math.round((this.cam.x-x)/this.wide):0},
  shift:function(b){return!this.wide?0:b[3]<1e3?this.lap(b[0]):this.cam.x-b[0]},
  sees:function(b){return here(this.vp||this.matrices(),b)},
  /* the map style: "" as it is, or one of STYLES */
  look:"",setLook:function(l){this.look=STYLES[l]?l:"";noArt();noPics()},paints:function(){return!unable&&!!gl.getExtension("EXT_color_buffer_float")},
  /* which land is where, for the parchment's marks */
  terTex:null,gridW:1,gridH:1,lands:function(map){var K="grassland plains desert tundra savanna badlands marsh forest hills highland mountain".split(" "),w=map.width,h=map.height,d=new Uint8Array(w*h),k,t;for(k in map.tiles){t=map.tiles[k];if(t.col>=0&&t.col<w&&t.row>=0&&t.row<h)d[t.row*w+t.col]=t.chopped?2:K.indexOf(t.terrain)+1}
   if(this.terTex)gl.deleteTexture(this.terTex);this.terTex=gl.createTexture();this.gridW=w;this.gridH=h;gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,this.terTex);gl.pixelStorei(gl.UNPACK_ALIGNMENT,1);gl.texStorage2D(gl.TEXTURE_2D,1,gl.R8,w,h);gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,w,h,gl.RED,gl.UNSIGNED_BYTE,d);gl.pixelStorei(gl.UNPACK_ALIGNMENT,4);[[gl.TEXTURE_MIN_FILTER,gl.NEAREST],[gl.TEXTURE_MAG_FILTER,gl.NEAREST]].forEach(function(x){gl.texParameteri(gl.TEXTURE_2D,x[0],x[1])})},
  level:{},/* block id -> 1 when its far mesh is the one to draw */
  clear:function(){for(var l in layers)for(var id in layers[l])this.set(l,id,null)},
  cam:{x:0,z:0,dist:17,pitch:.66,yaw:0,fov:.52},
  matrices:function(){var c=this.cam,a=canvas.width/canvas.height,cp=Math.cos(c.pitch),sp=Math.sin(c.pitch);this.eye=[c.x+Math.sin(c.yaw)*cp*c.dist,sp*c.dist,c.z+Math.cos(c.yaw)*cp*c.dist];
   this.vp=mul(persp(c.fov,a,Math.max(1,c.dist*.1),Math.max(120,c.dist*5)),look(this.eye,[c.x,0,c.z],[0,1,0]));return this.vp},
  /* map point -> [across 0..1, down 0..1, depth] */
  project:function(p){if(this.wide)p=[p[0]+this.lap(p[0]),p[1],p[2]];var m=this.vp,w=m[3]*p[0]+m[7]*p[1]+m[11]*p[2]+m[15];return[(m[0]*p[0]+m[4]*p[1]+m[8]*p[2]+m[12])/w*.5+.5,.5-(m[1]*p[0]+m[5]*p[1]+m[9]*p[2]+m[13])/w*.5,w]},
  /* pixels per map unit at that depth */
  scaleAt:function(w){return canvas.height*.5/Math.tan(this.cam.fov/2)/w},
  ray:function(u,v){var c=this.cam,a=canvas.width/canvas.height,t=Math.tan(c.fov/2),f=norm(sub([c.x,0,c.z],this.eye)),r=norm(cross(f,[0,1,0])),up=cross(r,f),X=(u*2-1)*t*a,Y=(1-v*2)*t;return norm([f[0]+r[0]*X+up[0]*Y,f[1]+r[1]*X+up[1]*Y,f[2]+r[2]*X+up[2]*Y])},
  /* the point under a screen point (0..1) on the plane y=0 */
  ground:function(u,v){var d=this.ray(u,v);if(d[1]>-.02)return null;var k=-this.eye[1]/d[1];return[this.eye[0]+d[0]*k,this.eye[2]+d[2]*k]},
  /* bare: the land alone, without units or borders (the home card's picture) */
  soft:1,/* less than 1: that much of the canvas's size, stretched */
  draw:function(bare){if(bare||this.wasBare)shade0=null;this.wasBare=bare;this.matrices();var c=this.cam,self=this,ext=c.dist*1.05,OT={land:1,things:1,small:1,water:1,glow:1},s=this.sun;
   /* the shadows reach a little past the view, so they're only drawn again once the map has moved that far, zoomed or changed */
   var lv="",i;for(i in this.level)lv+=this.level[i];var st=ext*.12,E=ext*1.09,gx=Math.round(c.x/st),gz=Math.round((c.z-c.dist*.16)/st),key=[gx,gz,ext,lv].join(),lp=shadeM,again=key!==shade0;
   if(again){var ce=[gx*st,0,gz*st];lp=shadeM=mul(ortho(E,E*.95,1,60+E*2.4),look([ce[0]+s[0]*(30+E),s[1]*(30+E),ce[2]+s[2]*(30+E)],ce,[0,1,0]));shade0=key}
   if(!ctex||lapped!==this.wide)clouds();
   var part=0;/* 0 everything, 1 all but the volcanoes, 2 the volcanoes */
   var off=null;function one(q,m){var a=part===2?q.n-q.v:0,n=part===2?q.v:part?q.n-q.v:q.n;if(n&&here(m,q.ball)){gl.uniform1f(off,self.shift(q.ball));gl.bindVertexArray(q.va);gl.drawElements(gl.TRIANGLES,n,gl.UNSIGNED_INT,a*4);self.drawn+=n/3}}
   function run(names,m){names.forEach(function(n){var L=layers[n],id;if(OT[n]){var F=layers[n+"F"],w=self.level,A=[];for(id in L)if(w[id]!==1)A.push(L[id]);for(id in F)if(w[id]===1)A.push(F[id]);/* nearest first: what they hide is never coloured in */A.forEach(function(q){q.away=Math.hypot(q.ball[0]+self.shift(q.ball)-self.eye[0],q.ball[2]-self.eye[2])});A.sort(function(a,b){return a.away-b.away}).forEach(function(q){one(q,m)})}else for(id in L)one(L[id],m)})}
   var style=!bare&&this.look&&painter(this.look),Q=style&&STYLES[this.look].dark?brush.dark:P;if(!style)room(bare?1:this.soft);gl.enable(gl.DEPTH_TEST);gl.disable(gl.BLEND);gl.depthMask(true);if(again){gl.bindFramebuffer(gl.FRAMEBUFFER,fb);gl.viewport(0,0,SZ,SZ);gl.clear(gl.DEPTH_BUFFER_BIT);gl.useProgram(P.sh.p);gl.uniformMatrix4fv(P.sh.u.uLP,false,lp);off=P.sh.u.uOff;
   gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1.5,2);run(bare?["land","things"]:["land","things","units"],lp);gl.disable(gl.POLYGON_OFFSET_FILL)}this.drawn=0;
   function volcanoes(){if(self.vol&&self.vol.length){/* the eight volcanoes nearest the camera */var vol=new Float32Array(24).fill(1e4),vs=[],vi;for(vi=0;vi<self.vol.length;vi+=3)vs.push([self.vol[vi]+self.lap(self.vol[vi]),self.vol[vi+1],self.vol[vi+2]]);vs.sort(function(a,b){return Math.hypot(a[0]-c.x,a[1]-c.z)-Math.hypot(b[0]-c.x,b[1]-c.z)});vs.slice(0,8).forEach(function(q,i){vol.set(q,i*3)});
    gl.useProgram(Q.vol.p);gl.uniform3fv(Q.vol.u.uVol||Q.vol.u["uVol[0]"],vol);part=2;pass(Q.vol,["things","land"])}}
   /* paper and strokes travel with the land when the map is moved */
   var at=this.paperAt||[c.x,c.z],to=this.paper=this.paper||[0,0],ppu=this.scaleAt(c.dist)*1000/canvas.height,mx=c.x-at[0];if(this.wide)mx-=this.wide*Math.round(mx/this.wide);if(!bare){to[0]+=mx*ppu;to[1]-=(c.z-at[1])*ppu*Math.sin(c.pitch);this.paperAt=[c.x,c.z]}
   if(style){var A=sheets(Math.round(canvas.width*this.soft),Math.round(canvas.height*this.soft)),S=STYLES[this.look],wc=S.color,dat=brush.dat,u=style.u;if(pics[0]||pics[1])noPics();
    var tn=Math.tan(c.fov/2),fw=norm(sub([c.x,0,c.z],this.eye)),rx=norm(cross(fw,[0,1,0])),uy=cross(rx,fw),as=tn*canvas.width/canvas.height;
    function eyes(u,w,h){gl.uniform2f(u.uTo,w,h);gl.uniform3fv(u.uEye,self.eye);gl.uniform3fv(u.uFw,fw);gl.uniform3fv(u.uRx,rx.map(function(v){return v*as}));gl.uniform3fv(u.uUy,uy.map(function(v){return v*tn}))}
    function know(k,names){gl.useProgram(dat.p);gl.uniform1f(dat.u.uK,k);pass(dat,names)}
    gl.activeTexture(gl.TEXTURE2);gl.bindTexture(gl.TEXTURE_2D,ntex);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);gl.viewport(0,0,A.w,A.h);
    var volc=self.vol&&self.vol.length;if(wc||volc){gl.bindFramebuffer(gl.FRAMEBUFFER,A.cf);gl.clearColor(.86,.90,.95,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
     if(wc){part=1;pass(Q.main,["units"].concat(c.dist<24?["things","small","land"]:["things","land"]))}volcanoes();part=0;
     if(wc){gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);gl.depthMask(false);pass(Q.water,["water"]);pass(Q.clo,["clouds"]);gl.disable(gl.BLEND);gl.depthMask(true)}}
    gl.bindFramebuffer(gl.FRAMEBUFFER,A.f);gl.clearBufferfv(gl.COLOR,0,[1,1,0,1]);gl.clearBufferfv(gl.COLOR,1,[.5,1,.5,192/255]);gl.clearBufferfv(gl.COLOR,2,[999,1,0,0]);gl.clear(gl.DEPTH_BUFFER_BIT);
    part=0;know(0,["units"].concat(c.dist<24?["things","small","land"]:["things","land"]));know(1,["water"]);gl.depthMask(false);gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(-2,-4);know(2,["borders"]);gl.disable(gl.POLYGON_OFFSET_FILL);know(3,["clouds"]);gl.depthMask(true);
    gl.bindVertexArray(null);gl.disable(gl.DEPTH_TEST);gl.activeTexture(gl.TEXTURE0);
    if(S.dark){/* the lamps, each lighting what stands round it */var lm=brush.lamp;gl.bindFramebuffer(gl.FRAMEBUFFER,A.cf);gl.useProgram(lm.p);[["uD0",A.t[0]],["uD1",A.t[1]],["uD2",A.t[2]]].forEach(function(x,i){gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,x[1]);gl.uniform1i(lm.u[x[0]],i)});gl.activeTexture(gl.TEXTURE0);
     eyes(lm.u,A.w,A.h);gl.uniformMatrix4fv(lm.u.uVP,false,this.vp);gl.uniform1f(lm.u.uR,.56);off=lm.u.uGo;gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE);gl.depthMask(false);run(["glow"],this.vp);gl.depthMask(true);gl.disable(gl.BLEND);gl.bindVertexArray(null)}
    var ku=brush[this.look+"~"];if(wc){gl.bindFramebuffer(gl.FRAMEBUFFER,A.kf);gl.viewport(0,0,A.kw,A.kh);gl.useProgram(ku.p);gl.bindTexture(gl.TEXTURE_2D,A.c);gl.uniform1i(ku.u.uPic,0);gl.uniform2f(ku.u.uTo,A.kw,A.kh);gl.drawArrays(gl.TRIANGLES,0,3)}
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,canvas.width,canvas.height);gl.useProgram(style.p);
    [["uPic",wc?A.k:A.c],["uD0",A.t[0]],["uD1",A.t[1]],["uD2",A.t[2]],["uNoise",ntex],["uTer",this.terTex],["uRaw",A.c]].forEach(function(x,i){if(!u[x[0]])return;gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,x[1]);gl.uniform1i(u[x[0]],i)});gl.activeTexture(gl.TEXTURE0);
    eyes(u,canvas.width,canvas.height);gl.uniform1f(u.uDist,c.dist);if(u.uOff)gl.uniform2fv(u.uOff,to);if(u.uGrid)gl.uniform3f(u.uGrid,this.gridW,this.gridH,this.wide?1:0);
    gl.drawArrays(gl.TRIANGLES,0,3);return}
   var pw=pic.w,ph=pic.h;gl.bindFramebuffer(gl.FRAMEBUFFER,pic.f);gl.viewport(0,0,pw,ph);gl.activeTexture(gl.TEXTURE2);gl.bindTexture(gl.TEXTURE_2D,ntex);gl.clearColor(.86,.90,.95,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
   gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);
   function pass(pr,names){var u=pr.u;gl.useProgram(pr.p);gl.uniformMatrix4fv(u.uVP,false,self.vp);if(u.uLP)gl.uniformMatrix4fv(u.uLP,false,lp);if(u.uShadow)gl.uniform1i(u.uShadow,0);if(u.uNoise)gl.uniform1i(u.uNoise,2);if(u.uCloud){gl.uniform1i(u.uCloud,1);gl.uniform3fv(u.uBox,CLOUD);gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,ctex);gl.activeTexture(gl.TEXTURE0)}if(u.uSun)gl.uniform3fv(u.uSun,s);if(u.uEye)gl.uniform3fv(u.uEye,self.eye);if(u.uTime)gl.uniform1f(u.uTime,0);if(u.uFar)gl.uniform1f(u.uFar,Math.max(26,c.dist*1.15));off=u.uOff;run(names,self.vp)}
   part=1;pass(P.main,(bare?[]:["units"]).concat(c.dist<24?["things","small","land"]:["things","land"]));/* grass and pebbles cast no shadow, and from further off are too small to see */
   volcanoes();
   part=0;gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);gl.depthMask(false);pass(P.water,["water"]);
   gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(-2,-4);if(!bare)pass(P.bord,["borders"]);gl.disable(gl.POLYGON_OFFSET_FILL);pass(P.clo,["clouds"]);gl.depthMask(true);gl.bindVertexArray(null);
   gl.disable(gl.BLEND);gl.disable(gl.DEPTH_TEST);gl.bindFramebuffer(gl.READ_FRAMEBUFFER,pic.f);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,pic===pics[0]&&straight?null:pic.g);gl.blitFramebuffer(0,0,pw,ph,0,0,pw,ph,gl.COLOR_BUFFER_BIT,gl.NEAREST);gl.invalidateFramebuffer(gl.READ_FRAMEBUFFER,[gl.COLOR_ATTACHMENT0,gl.DEPTH_ATTACHMENT]);
   gl.bindFramebuffer(gl.FRAMEBUFFER,null);if(pic===pics[0]&&straight)return;gl.viewport(0,0,canvas.width,canvas.height);gl.useProgram(P.put.p);gl.uniform2f(P.put.u.uTo,canvas.width,canvas.height);gl.bindTexture(gl.TEXTURE_2D,pic.t);gl.uniform1i(P.put.u.uPic,0);gl.drawArrays(gl.TRIANGLES,0,3)}};
 return R};
})();
