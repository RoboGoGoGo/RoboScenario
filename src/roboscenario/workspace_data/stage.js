// The scene preview uses the same visible parts and recorded link frames as the task.
// Its orbit camera and labels are independent of any policy observations.
const $ = id => document.getElementById(id);
const add = (a,b) => a.map((v,i)=>v+b[i]);
const sub = (a,b) => a.map((v,i)=>v-b[i]);
const mul = (a,k) => a.map(v=>v*k);
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const cross = ([a,b,c],[x,y,z]) => [b*z-c*y,c*x-a*z,a*y-b*x];
const unit = a => mul(a,1/(Math.hypot(...a)||1));
const center = box => mul(add(...box),0.5);
const translation = m => [m[3],m[7],m[11]];
const turn = (m,[x,y,z]) => [0,4,8].map(i=>m[i]*x+m[i+1]*y+m[i+2]*z);
const point = (m,p) => add(turn(m,p),translation(m));
const matrix = m => [m[0],m[4],m[8],0, m[1],m[5],m[9],0, m[2],m[6],m[10],0, m[3],m[7],m[11],1];
const clamp = (v,a,b) => Math.max(a,Math.min(b,v));

function corners([lo,hi]) {
  return Array.from({length:8},(_,i)=>lo.map((v,k)=>i & (1<<k) ? hi[k] : v));
}
function camera(points, yaw, pitch, w, h, zoom, pan, padding) {
  const right=[Math.cos(yaw),Math.sin(yaw),0];
  const eye=[right[1]*Math.cos(pitch),-right[0]*Math.cos(pitch),Math.sin(pitch)];
  const up=cross(eye,right);
  const extents=[right,up,eye].map(axis=>{
    const values=points.map(p=>dot(axis,p));
    const a=Math.min(...values), b=Math.max(...values);
    return [(a+b)/2, Math.max(b-a,0.001)];
  });
  const [[x,width],[y,height],[z,depth]]=extents;
  const scale=zoom*Math.min(.91*w/width, Math.max(h*.49,h-padding)/height);
  const origin=[w/2+pan[0]-scale*x,h/2+pan[1]+scale*y];
  const sx=scale*2/w, sy=scale*2/h, sz=-.8/Math.max(depth,width,height);
  const project=p=>[origin[0]+dot(right,p)*scale,origin[1]-dot(up,p)*scale];
  const vp=[0,1,2].flatMap(i=>[right[i]*sx,up[i]*sy,eye[i]*sz,0]);
  vp.push(2*origin[0]/w-1,1-2*origin[1]/h,-sz*z,1);
  return {vp,project,eye,right,up,scale};
}

// Build the mesh once per scene, then update just the moving link transforms.
function meshes(groups) {
  const vertices=[],indices=[];
  for(const group of groups) {
    group.start=indices.length;
    for(const part of group.parts) {
      const {pose,size,bevel,metal,pattern}=part;
      const rgb=part.rgb.map(c=>c/255);
      const wood=pattern==="oak"?1:pattern==="oak_cross"?2:0;
      const vertex=(p,n)=>{
        const i=vertices.length/11;
        vertices.push(...point(pose,p),...turn(pose,n),...rgb,metal,wood);
        return i;
      };
      const quad=(a,b,c,d)=>indices.push(a,b,c,a,c,d);
      if (part.ellipsoid) {
        // Scale the unit sphere in local coordinates. Normals use the
        // inverse scale so flattened and tilted panels light correctly.
        const radii=mul(size,.5), segments=32, rings=16;
        let previous;
        for(let j=0;j<=rings;j++) {
          const lat=Math.PI*(j/rings-.5);
          const current=[];
          for(let i=0;i<=segments;i++) {
            const angle=2*Math.PI*i/segments;
            const dir=[Math.cos(lat)*Math.cos(angle),Math.cos(lat)*Math.sin(angle),Math.sin(lat)];
            const position=dir.map((v,k)=>v*radii[k]);
            const normal=unit(dir.map((v,k)=>v/radii[k]));
            current.push(vertex(position,normal));
            if(j && i) quad(previous[i-1],previous[i],current[i],current[i-1]);
          }
          previous=current;
        }
      } else if (size.length===3) {
        const half=mul(size,.5);
        const radius=Math.min(bevel,...half.map(v=>v*.999));
        const inner=half.map(v=>v-radius);
        const edge=i=>radius>0 ? [-half[i],-inner[i],inner[i],half[i]] : [-half[i],half[i]];
        for(let k=0;k<3;k++) for(const sign of [-1,1]) {
          const u=(k+1)%3,v=(k+2)%3;
          const grid=edge(u).map(x=>edge(v).map(y=>{
            const p=[0,0,0],n=[0,0,0];
            p[k]=sign*half[k]; p[u]=x; p[v]=y; n[k]=sign;
            if (!radius) return vertex(p,n);
            const core=p.map((a,i)=>clamp(a,-inner[i],inner[i]));
            const normal=unit(sub(p,core));
            return vertex(add(core,mul(normal,radius)),normal);
          }));
          for(let i=1;i<grid.length;i++) for(let j=1;j<grid.length;j++) {
            quad(grid[i-1][j-1],grid[i][j-1],grid[i][j],grid[i-1][j]);
          }
        }
      } else {
        const radius=size[0], h=size[1]/2, b=Math.min(bevel,radius*.9,h*.9);
        const sphere=size.length===1;
        let profile=part.profile.length ? part.profile : b ?
          [[0,-h],[radius-b,-h],[radius,-h+b],[radius,h-b],[radius-b,h],[0,h]]:
          [[0,-h],[radius,-h],[radius,h],[0,h]];
        if (sphere) profile=Array.from({length:15},(_,i)=>[radius*Math.sin(i*Math.PI/14),-radius*Math.cos(i*Math.PI/14)]);
        const segments=24;
        for(let j=1;j<profile.length;j++) {
          const [r,z]=profile[j-1], [s,t]=profile[j];
          const n=unit([t-z,0,r-s]);
          const pair=(k,dr,height)=>{
            const a=Math.cos(k*2*Math.PI/segments), c=Math.sin(k*2*Math.PI/segments);
            const p=[a*dr,c*dr,height];
            return vertex(p,sphere?unit(p):[a*n[0],c*n[0],n[2]]);
          };
          const start=vertices.length/11;
          for(let k=0;k<=segments;k++) {
            pair(k,r,z); pair(k,s,t);
            const i=start+k*2;
            if(k) quad(i-2,i,i+1,i-1);
          }
        }
      }
    }
    group.count=indices.length-group.start;
  }
  return [new Float32Array(vertices),new Uint32Array(indices)];
}

const modelVertex=`#version 300 es
layout(location=0) in vec3 p;
layout(location=1) in vec3 n;
layout(location=2) in vec3 color;
layout(location=3) in vec2 finish;
uniform mat4 view, model, light;
out vec3 normal, world, base, shadow;
out vec2 surface;
void main(){
  vec4 w=model*vec4(p,1.);
  gl_Position=view*w;
  shadow=(light*w).xyz*.5+.5;
  normal=mat3(model)*n;
  surface=finish;
  world=w.xyz;
  base=color;
}`;
const modelFragment=`#version 300 es
precision highp float;
precision highp sampler2DShadow;
in vec3 normal, world, base, shadow;
in vec2 surface;
uniform vec3 eye, sun;
uniform sampler2DShadow depth;
uniform float highlight;
out vec4 frag;
void main(){
  vec3 n=normalize(normal);
  float d=max(dot(n,sun),0.);
  float lit=0.;
  vec3 q=shadow;
  q.z-=.00035+.0006*(1.-d);
  for(int i=-1;i<=1;i++) for(int j=-1;j<=1;j++){
    lit+=texture(depth,q+vec3(float(i),float(j),0.)/1536.);
  }
  lit/=9.;
  float m=surface.x;
  vec3 c=base;
  if(surface.y>.5) {
    vec2 uv=surface.y<1.5?world.xy:world.yx;
    c*=1.+.023*sin(uv.y*450.+1.8*sin(uv.x*13.)+world.z*311.)+.016*sin(uv.y*101.);
  }
  float diffuse=.64+.10*n.z+.02*n.x+d*(.055+.29*lit);
  float spec=pow(max(dot(n,normalize(sun+eye)),0.),22.)*(.055+.28*m);
  vec3 color=c*diffuse+vec3(spec*lit)+.022*vec3(.75,.9,1.);
  color+=highlight*vec3(-.04,.095,.08);
  frag=vec4(color,1.);
}`;
function program(gl, vert, frag) {
  const prog=gl.createProgram();
  for(const [type,code] of [[gl.VERTEX_SHADER,vert],[gl.FRAGMENT_SHADER,frag]]) {
    const shader=gl.createShader(type);
    gl.shaderSource(shader,code); gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
    gl.attachShader(prog,shader); gl.deleteShader(shader);
  }
  gl.linkProgram(prog);
  if(!gl.getProgramParameter(prog,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(prog));
  return prog;
}

class Renderer {
  constructor(gl) {
    this.gl=gl;
    this.solid=program(gl,modelVertex,modelFragment);
    this.shadow=program(gl,modelVertex,"#version 300 es\nprecision highp float;void main(){}");
    this.vbo=gl.createBuffer(); this.ibo=gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER,this.vbo);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,this.ibo);
    [3,3,3,2].forEach((n,i)=>{
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i,n,gl.FLOAT,false,44,12*i);
    });
    gl.enable(gl.DEPTH_TEST);
    this.texture=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,this.texture);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.DEPTH_COMPONENT24,1536,1536,0,gl.DEPTH_COMPONENT,gl.UNSIGNED_INT,null);
    for(const [k,v] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],
      [gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],
      [gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE]]) gl.texParameteri(gl.TEXTURE_2D,k,v);
    this.map=gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.map);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,this.texture,0);
    gl.drawBuffers([gl.NONE]); gl.readBuffer(gl.NONE);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE) throw Error("Depth buffer unavailable");
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);
  }
  load(groups) {
    const gl=this.gl;
    const [vertices,indices]=meshes(groups);
    gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.STATIC_DRAW);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,indices,gl.STATIC_DRAW);
    this.light=null;
  }
  draw(groups,cam,points,moving,selected) {
    const gl=this.gl;
    const pass=(prog,view,light)=>{
      gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      gl.useProgram(prog);
      const loc=name=>gl.getUniformLocation(prog,name);
      gl.uniformMatrix4fv(loc("view"),false,view.vp);
      if(light) {
        gl.uniform3fv(loc("sun"),light.eye);
        gl.uniform3fv(loc("eye"),cam.eye);
        gl.uniformMatrix4fv(loc("light"),false,light.vp);
      }
      const pose=loc("model"), highlight=loc("highlight");
      for(const g of groups){
        gl.uniformMatrix4fv(pose,false,matrix(g.pose));
        if (light) gl.uniform1f(highlight,selected===g.id ? 1 : 0);
        gl.drawElements(gl.TRIANGLES,g.count,gl.UNSIGNED_INT,g.start*4);
      }
    };
    if(moving||!this.light) {
      this.light=camera(points,.56,.99,1536,1536,.94,[0,0],40);
      gl.bindTexture(gl.TEXTURE_2D,null);
      gl.bindFramebuffer(gl.FRAMEBUFFER,this.map);
      gl.viewport(0,0,1536,1536);
      pass(this.shadow,this.light);
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);
      gl.bindTexture(gl.TEXTURE_2D,this.texture);
    }
    gl.viewport(0,0,gl.canvas.width,gl.canvas.height);
    pass(this.solid,cam,this.light);
  }
}

// A top-down preview remains usable in browsers without WebGL 2.
class Plan {
  constructor(canvas){this.ctx=canvas.getContext("2d")}
  load(){}
  draw(groups,cam){
    const ctx=this.ctx, canvas=ctx.canvas;
    ctx.resetTransform(); ctx.clearRect(0,0,canvas.width,canvas.height);
    const scale=canvas.width/canvas.clientWidth;
    const shapes=[];
    for(const g of groups) for(const p of g.parts) {
      const c=point(g.pose,translation(p.pose));
      const radius=p.size[0], xyz=p.size.length===3?p.size:[radius*2,radius*2,p.size[1]||radius*2];
      const axes=xyz.map((n,i)=>turn(g.pose,turn(p.pose,[0,1,2].map(j=>i===j?n*.5:0))));
      const extent=xyz.map((_,i)=>axes.reduce((v,a)=>v+Math.abs(a[i]),0));
      const x=extent[0]*cam.scale, y=extent[1]*cam.scale;
      shapes.push({p,xy:cam.project(c),x,y,z:c[2]+extent[2]});
    }
    ctx.scale(scale,scale);
    for(const {p,xy:[u,v],x,y} of shapes.sort((a,b)=>a.z-b.z)){
      ctx.fillStyle="rgb("+p.rgb.map(Math.round).join(",")+")";
      ctx.strokeStyle="rgba(14,38,53,.16)";
      ctx.beginPath();
      if(p.size.length===3) ctx.rect(u-x,v-y,x*2,y*2);
      else ctx.ellipse(u,v,x,y,0,0,Math.PI*2);
      ctx.fill(); ctx.stroke();
    }
  }
}

function label(text,xy,goal=false){
  const el=document.createElement("span");
  el.className=goal?"marker goal":"marker";
  el.textContent=text;
  el.style.left=xy[0]+"px"; el.style.top=xy[1]+"px";
  $("markers").append(el);
}
function targetMark(cam,p,radius) {
  const ring=document.createElementNS("http://www.w3.org/2000/svg","polygon");
  const points=Array.from({length:32},(_,i)=>{
    const a=i*Math.PI/16;
    return cam.project(add(p,[radius*Math.cos(a),radius*Math.sin(a),0])).join(",");
  });
  ring.setAttribute("points",points.join(" "));
  ring.setAttribute("fill","#21bfa249");ring.setAttribute("stroke","#00786a");
  ring.setAttribute("stroke-width",1.7);
  $("path").append(ring);
}
function route(a,b) {
  const attr={x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:"#007f77","stroke-width":2.2,"stroke-dasharray":"5 6","stroke-linecap":"round"};
  for (const [color,width] of [["#ffffffce",4.8],["#007f77",2.3]]) {
    const line=document.createElementNS("http://www.w3.org/2000/svg","line");
    for(const [key,value] of Object.entries({...attr,stroke:color,"stroke-width":width})) line.setAttribute(key,value);
    $("path").append(line);
  }
}


export class Stage {
  constructor() {
    let canvas=$("canvas");
    const gl=canvas.getContext("webgl2",{antialias:true,alpha:true});
    if(gl) {
      try { this.renderer=new Renderer(gl) }
      catch {
        const replacement=canvas.cloneNode(false);
        canvas.replaceWith(replacement);
        canvas=replacement;
      }
    }
    this.orbit=!!this.renderer;
    if(!this.orbit) {
      this.renderer=new Plan(canvas);
      $("orbit").disabled=true;
      $("hint").textContent="Top view · Drag to pan · Scroll to zoom";
    }
    this.canvas=canvas;
    this.reset();
    new ResizeObserver(()=>this.draw()).observe(canvas);
    for (const id of ["orbit","top","focus","shelf","reset"]) $(id).onclick=()=>this.reset(id);
    $("more").onclick=()=>this.zoom(1.25);
    $("less").onclick=()=>this.zoom(.8);
    canvas.addEventListener("wheel",e=>{e.preventDefault();this.zoom(Math.exp(-e.deltaY*.0012))},{passive:false});
    const pointers=new Map();
    canvas.onpointerdown=e=>{
      canvas.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId,[e.clientX,e.clientY]);
    };
    canvas.oncontextmenu=e=>e.preventDefault();
    canvas.onpointermove=e=>{
      if(!pointers.has(e.pointerId)) return;
      const prev=pointers.get(e.pointerId), p=[e.clientX,e.clientY];
      pointers.set(e.pointerId,p);
      const d=sub(p,prev);
      if(pointers.size===2) {
        const other=[...pointers.values()].find(v=>v!==p);
        this.zoom(Math.hypot(...sub(other,p))/Math.max(1,Math.hypot(...sub(other,prev))));
        this.pan=add(this.pan,mul(d,.5));
      } else if(!this.orbit||e.shiftKey||e.buttons===2||this.mode==="top") {
        this.pan=add(this.pan,d);
      } else {
        this.yaw-=d[0]*.008;this.pitch=clamp(this.pitch+d[1]*.008,.04,Math.PI/2);
      }
      this.draw();
    };
    canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=e=>pointers.delete(e.pointerId);
    canvas.onkeydown=e=>{
      if (e.key==="+"||e.key==="=") this.zoom(1.25);
      else if(e.key==="-") this.zoom(.8);
      else if(e.key==="Home") this.reset();
      else if(e.key.startsWith("Arrow")){
        this.pan=add(this.pan,{ArrowRight:[18,0],ArrowLeft:[-18,0],ArrowUp:[0,-18],ArrowDown:[0,18]}[e.key]);
        this.draw();
      } else return;
      e.preventDefault();
    };
  }
  load(items) {
    this.items=items;
    this.groups=items.flatMap(item=>Object.entries(item.links).map(([link,parts])=>({
      id:item.name+"."+link,parts,pose:item.pose,item
    })));
    this.renderer.load(this.groups);
    this.task=null;this.isolated=null;
    $("shelf").hidden=true;
    this.reset();
  }
  pose(motion,index) {
    if (!this.groups) return;
    for(const g of this.groups) g.pose=motion[g.id]?.[index] || g.item.pose;
    this.dirty=true;
    this.draw();
  }
  select(task) {
    const refocus=this.mode==="focus";
    this.task=task;
    $("shelf").hidden=!task.stock;
    this.isolated=null;
    $("focus").disabled=false;
    if(refocus) this.reset("focus");
    else this.draw();
  }
  inspect(item) {
    this.isolated=item;
    $("focus").disabled=false;
    this.reset("focus");
  }
  reset(mode="orbit") {
    const shelf=mode==="shelf" && this.task?.stock;
    this.mode=mode==="focus"||mode==="top"||shelf ? mode : this.orbit ? "orbit" : "top";
    if(!this.orbit && this.mode==="orbit") this.mode="top";
    this.yaw=this.mode==="top"||!this.orbit?0:.54;
    this.pitch=this.mode==="top"||!this.orbit?Math.PI/2:.52;
    this.z=1; this.pan=[0,0];this.dirty=true;
    if(this.mode==="shelf") {
      this.isolated=null;
      // Look across the rows to separate the fruit from the tall carton.
      const bottle=this.items.find(p=>p.name==="water_bottle");
      const carton=this.items.find(p=>p.name==="milk_carton");
      this.yaw=this.orbit && bottle && carton ? .39*Math.sign(bottle.pose[3]-carton.pose[3]) : 0;
      this.pitch=this.orbit ? .43 : Math.PI/2;
    }
    if(this.mode==="focus" && !this.isolated && this.task?.ingredients && this.orbit) {
      // Look across the counter from the counter side so the forearm cannot hide a pickup.
      this.yaw=2.83;
      this.pitch=.74;
    }
    if(this.mode==="focus" && !this.isolated && this.task?.kind==="fixture" && this.orbit) {
      const obj=this.items.find(item=>item.name===this.task.subject);
      this.yaw=Math.atan2(obj.pose[4],obj.pose[0])+.38;
      this.pitch=.32;
    }
    if (this.mode==="focus"&&!this.isolated&&!this.task) return this.reset("orbit");
    for(const id of ["top","orbit","focus","shelf"]) $(id).setAttribute("aria-pressed",id===this.mode);
    $("focus").disabled=!this.isolated&&!this.task;
    this.draw();
  }
  zoom(factor) { this.z=clamp(this.z*factor,.25,12);this.draw() }
  visible() {
    if(this.mode==="shelf")
      return this.items.filter(p=>this.task.stock.includes(p.name)||p.name==="refrigerator");
    if(this.mode!=="focus") return this.items;
    if(this.isolated) return [this.isolated];
    const t=this.task;
    if(t.kind==="arm") return this.items;
    const selected=[t.subject,t.station,...(t.payload||[])];
    return this.items.filter(p=>selected.includes(p.name));
  }
  draw() {
    if(!this.items) return;
    const canvas=this.canvas, w=canvas.clientWidth,h=canvas.clientHeight;
    if(w<1||h<1)return;
    const ratio=Math.min(2,window.devicePixelRatio);
    if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)) {
      canvas.width=Math.round(w*ratio); canvas.height=Math.round(h*ratio);
    }
    const items=this.visible();
    // Cut away the doors for inspection only. Poses and sensor captures stay intact.
    const shelf=this.mode==="shelf";
    const groups=this.groups.filter(g=>items.includes(g.item) &&
      (!shelf || g.item.name!=="refrigerator" || (this.orbit && g.id==="refrigerator.fixed")));
    const detail=this.mode==="focus" && !this.isolated && this.task?.kind==="arm";
    const points=items.filter(item=>shelf ? item.name!=="refrigerator" : !detail||item.name!=="bench").flatMap(item=>corners(item.bounds));
    if(this.mode==="focus" && !this.isolated && this.task?.target_m) points.push(this.task.target_m);
    const cam=camera(points,this.yaw,this.pitch,w,h,this.z,add(this.pan,[0,10]),w<540?115:154);
    this.renderer.draw(groups,cam,points,this.dirty,shelf ? this.task.target+".body" : this.task?.id);
    this.dirty=false;
    $("zoom").textContent=Math.round(this.z*100)+"%";
    $("markers").replaceChildren();$("path").replaceChildren();
    if(this.isolated||!this.task) return;
    const t=this.task;
    const group=groups.find(g=>g.item.name===(t.kind==="kitchen"?t.target:t.item||t.subject));
    if(!group) return;
    function objectTop(g) {
      const p=g.item;
      const top=add(center(p.bounds),sub(translation(g.pose),translation(p.pose)));
      top[2]+=(p.bounds[1][2]-p.bounds[0][2])*.5;
      return top;
    }
    const p=group.item, top=objectTop(group);
    if(t.kind==="mobile"){
      const base=translation(group.pose);
      const a=cam.project(top),b=cam.project(t.target_m);
      if(t.goal!=="hold" && Math.hypot(...sub(cam.project(base),b))>30) {
        targetMark(cam,t.target_m,.12);
        route(cam.project(base),b);
        if(Math.abs(a[0]-b[0])>84||Math.abs(a[1]-b[1])>36) label(t.goal==="dock"?"Dock":"Stop",b,true);
      }
      label(p.name==="tray_service_robot"?"Tray robot":"Robot",a);
    } else if(t.kind==="kitchen"){
      const title={milk_carton:"Milk carton",baby_food_jar:"Baby food jar",tomato_paste:"Tomato paste tin",salad_tomato:"Tomato",porcelain_demitasse:"Porcelain cup",cortado_mug:"Cortado mug"};
      const itemName=name=>title[name] || name[0].toUpperCase()+name.slice(1);
      if (this.mode==="focus" && ["slide","carry","show","swap"].includes(t.skill)) {
        // Work area center on the pickup line, in the parked robot frame.
        const base=items.find(item=>item.name===t.subject).pose;
        const axis=turn(base,[1,0,0]);
        const start=center(p.bounds);
        start[2]=p.bounds[0][2]+.001;
        const goal=sub(start,mul(axis,dot(axis,sub(start,translation(base)))));
        targetMark(cam,goal,.037);
      }
      if (t.stacked && this.mode==="focus") {
        const base=items.find(item=>item.name===t.subject).pose;
        const axis=turn(base,[1,0,0]);
        const start=center(p.bounds);
        const origin=sub(start,mul(axis,dot(axis,sub(start,translation(base)))));
        origin[2]=items.find(item=>item.name===t.payload[0]).bounds[0][2]+.001;
        for (const [side,offset] of Object.entries(t.offsets)) {
          const final=side===t.landmark;
          if (!final && !["spread","rebuild"].includes(t.skill)) continue;
          const goal=add(origin,mul(axis,offset));
          targetMark(cam,goal,.04);
          const caption=final ? (t.skill==="spread" || t.skill==="unstack" ? t.ingredients[1] : "Stack")
            : t.skill==="spread" ? t.ingredients[0] : "Set aside";
          label(itemName(caption)+" · "+side,cam.project(goal),true);
        }
      }
      if (t.trips && this.mode==="focus") {
        t.trips.forEach(({item,target_m},i)=>{
          targetMark(cam,target_m,.04);
          label((i+1)+". "+itemName(item),cam.project(target_m),true);
        });
        return;
      }
      if (t.meal && this.mode==="focus") {
        for (const [index, name] of t.meal.entries()) {
          const item=groups.find(g=>g.item.name===name);
          if(item) label((index+1)+'. '+itemName(name),cam.project(objectTop(item)));
        }
        if(t.bowls) {
          for (const [key, side, position] of [["bowl","Left",t.target_m],["right_bowl","Right",t.right_target_m]]) {
            const foods=t.meal.filter(name=>t.bowls[name]===key).map(name=>itemName(name));
            label(side+" · "+foods.join(" + "),cam.project(position),true);
          }
        } else label("Serving bowl",cam.project(t.target_m),true);
        return;
      }
      if (t.storage && this.mode==="focus") {
        targetMark(cam,t.target_m,.04);
        const destination=t.storage.startsWith("stow_") ? itemName(t.storage.split("_")[1]) : "Island";
        label(destination+" · "+t.landmark,cam.project(t.target_m),true);
      }
      if (t.shuttle && this.mode==="focus") {
        t.stops.forEach((point,i)=>{
          targetMark(cam,point,.045);
          const order=t.stops.length>1 ? (i+1)+". " : "";
          const name=point[1]<0 ? t.ingredients[0] : t.ingredients[1];
          label(order+itemName(name)+(point[1]<0 ? " → island" : " → counter"),cam.project(point),true);
        });
        return;
      }
      if (t.shuttle && t.landmark==="exchange") {
        const second=groups.find(g=>g.item.name===t.payload[1]);
        if(second) label("2. "+itemName(second.item.name),cam.project(objectTop(second)));
        label("1. "+itemName(t.target),cam.project(top));
        return;
      }
      if ((t.delivery || t.refrigerated) && this.mode==="focus") {
        targetMark(cam,t.target_m,.05);
        label((t.refrigerated ? "Table · " : "Island · ")+t.landmark,cam.project(t.target_m),true);
      }
      if (t.moves && this.mode==="focus") {
        t.moves.forEach(([name,side],i)=>{
          const item=groups.find(g=>g.item.name===name);
          const order=t.moves.length>1 ? (i+1)+". " : "";
          if(item) label(order+itemName(name)+" → "+side,cam.project(objectTop(item)));
        });
      } else label(itemName(t.target),cam.project(top));
    } else if(t.kind==="fixture"){
      const link=groups.find(g=>g.id===t.id);
      const m=p.pose;
      const diff=sub(t.handle_m,translation(m));
      const local=[0,1,2].map(i=>dot([m[i],m[4+i],m[8+i]],diff));
      label(t.station==="operator"?"Door":"Joint",cam.project(point(link.pose,local)));
    } else if(t.item){
      const a=cam.project(top),b=cam.project(t.target_m);
      targetMark(cam,t.target_m,.015);
      if(Math.abs(a[0]-b[0])>82||Math.abs(a[1]-b[1])>35)label("Target",b,true);
      label(t.item==="left"?"Left relay":"Right relay",a);
    }
  }
}
