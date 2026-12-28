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
 var layers={land:{},things:{},small:{},smallF:{},units:{},water:{},borders:{},clouds:{},landF:{},thingsF:{},waterF:{}};      /* layer -> block id -> mesh on the card; F: the far view's */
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
  draw:function(bare){if(bare||this.wasBare)shade0=null;this.wasBare=bare;this.matrices();var c=this.cam,self=this,ext=c.dist*1.05,OT={land:1,things:1,small:1,water:1},s=this.sun;
   /* the shadows reach a little past the view, so they're only drawn again once the map has moved that far, zoomed or changed */
   var lv="",i;for(i in this.level)lv+=this.level[i];var st=ext*.12,E=ext*1.09,gx=Math.round(c.x/st),gz=Math.round((c.z-c.dist*.16)/st),key=[gx,gz,ext,lv].join(),lp=shadeM,again=key!==shade0;
   if(again){var ce=[gx*st,0,gz*st];lp=shadeM=mul(ortho(E,E*.95,1,60+E*2.4),look([ce[0]+s[0]*(30+E),s[1]*(30+E),ce[2]+s[2]*(30+E)],ce,[0,1,0]));shade0=key}
   if(!ctex||lapped!==this.wide)clouds();
   var part=0;/* 0 everything, 1 all but the volcanoes, 2 the volcanoes */
   var off=null;function one(q,m){var a=part===2?q.n-q.v:0,n=part===2?q.v:part?q.n-q.v:q.n;if(n&&here(m,q.ball)){gl.uniform1f(off,self.shift(q.ball));gl.bindVertexArray(q.va);gl.drawElements(gl.TRIANGLES,n,gl.UNSIGNED_INT,a*4);self.drawn+=n/3}}
   function run(names,m){names.forEach(function(n){var L=layers[n],id;if(OT[n]){var F=layers[n+"F"],w=self.level,A=[];for(id in L)if(w[id]!==1)A.push(L[id]);for(id in F)if(w[id]===1)A.push(F[id]);/* nearest first: what they hide is never coloured in */A.forEach(function(q){q.away=Math.hypot(q.ball[0]+self.shift(q.ball)-self.eye[0],q.ball[2]-self.eye[2])});A.sort(function(a,b){return a.away-b.away}).forEach(function(q){one(q,m)})}else for(id in L)one(L[id],m)})}
   room(bare?1:this.soft);gl.enable(gl.DEPTH_TEST);gl.disable(gl.BLEND);gl.depthMask(true);if(again){gl.bindFramebuffer(gl.FRAMEBUFFER,fb);gl.viewport(0,0,SZ,SZ);gl.clear(gl.DEPTH_BUFFER_BIT);gl.useProgram(P.sh.p);gl.uniformMatrix4fv(P.sh.u.uLP,false,lp);off=P.sh.u.uOff;
   gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1.5,2);run(bare?["land","things"]:["land","things","units"],lp);gl.disable(gl.POLYGON_OFFSET_FILL)}this.drawn=0;
   var pw=pic.w,ph=pic.h;gl.bindFramebuffer(gl.FRAMEBUFFER,pic.f);gl.viewport(0,0,pw,ph);gl.activeTexture(gl.TEXTURE2);gl.bindTexture(gl.TEXTURE_2D,ntex);gl.clearColor(.86,.90,.95,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
   gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tex);
   function pass(pr,names){var u=pr.u;gl.useProgram(pr.p);gl.uniformMatrix4fv(u.uVP,false,self.vp);if(u.uLP)gl.uniformMatrix4fv(u.uLP,false,lp);if(u.uShadow)gl.uniform1i(u.uShadow,0);if(u.uNoise)gl.uniform1i(u.uNoise,2);if(u.uCloud){gl.uniform1i(u.uCloud,1);gl.uniform3fv(u.uBox,CLOUD);gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,ctex);gl.activeTexture(gl.TEXTURE0)}if(u.uSun)gl.uniform3fv(u.uSun,s);if(u.uEye)gl.uniform3fv(u.uEye,self.eye);if(u.uTime)gl.uniform1f(u.uTime,0);if(u.uFar)gl.uniform1f(u.uFar,Math.max(26,c.dist*1.15));off=u.uOff;run(names,self.vp)}
   part=1;pass(P.main,(bare?[]:["units"]).concat(c.dist<24?["things","small","land"]:["things","land"]));/* grass and pebbles cast no shadow, and from further off are too small to see */
   if(self.vol&&self.vol.length){/* the eight volcanoes nearest the camera */var vol=new Float32Array(24).fill(1e4),vs=[],vi;for(vi=0;vi<self.vol.length;vi+=3)vs.push([self.vol[vi]+self.lap(self.vol[vi]),self.vol[vi+1],self.vol[vi+2]]);vs.sort(function(a,b){return Math.hypot(a[0]-c.x,a[1]-c.z)-Math.hypot(b[0]-c.x,b[1]-c.z)});vs.slice(0,8).forEach(function(q,i){vol.set(q,i*3)});
    gl.useProgram(P.vol.p);gl.uniform3fv(P.vol.u.uVol||P.vol.u["uVol[0]"],vol);part=2;pass(P.vol,["things","land"])}
   part=0;gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);gl.depthMask(false);pass(P.water,["water"]);
   gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(-2,-4);if(!bare)pass(P.bord,["borders"]);gl.disable(gl.POLYGON_OFFSET_FILL);pass(P.clo,["clouds"]);gl.depthMask(true);gl.bindVertexArray(null);
   gl.disable(gl.BLEND);gl.disable(gl.DEPTH_TEST);gl.bindFramebuffer(gl.READ_FRAMEBUFFER,pic.f);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,pic===pics[0]&&straight?null:pic.g);gl.blitFramebuffer(0,0,pw,ph,0,0,pw,ph,gl.COLOR_BUFFER_BIT,gl.NEAREST);gl.invalidateFramebuffer(gl.READ_FRAMEBUFFER,[gl.COLOR_ATTACHMENT0,gl.DEPTH_ATTACHMENT]);
   gl.bindFramebuffer(gl.FRAMEBUFFER,null);if(pic===pics[0]&&straight)return;gl.viewport(0,0,canvas.width,canvas.height);gl.useProgram(P.put.p);gl.uniform2f(P.put.u.uTo,canvas.width,canvas.height);gl.bindTexture(gl.TEXTURE_2D,pic.t);gl.uniform1i(P.put.u.uPic,0);gl.drawArrays(gl.TRIANGLES,0,3)}};
 return R};
})();
