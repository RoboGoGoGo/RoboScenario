import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {computeMikkTSpaceTangents} from 'three/addons/utils/BufferGeometryUtils.js';
import * as MikkTSpace from 'three/addons/libs/mikktspace.module.js';

const canvas=document.querySelector('#viewport');
const renderer=new THREE.WebGLRenderer({canvas,antialias:true});
renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));
renderer.outputColorSpace=THREE.SRGBColorSpace;
renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=.85;
renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFShadowMap;renderer.shadowMap.autoUpdate=false;
const scene=new THREE.Scene();scene.background=new THREE.Color('#c4cdc5');
const environment=new RoomEnvironment(),pmrem=new THREE.PMREMGenerator(renderer);
scene.environment=pmrem.fromScene(environment,.04).texture;scene.environmentIntensity=.35;environment.dispose();pmrem.dispose();
const coordinate=new THREE.Matrix4().makeRotationX(-Math.PI/2);
const sourcePoint=(p)=>new THREE.Vector3(...p).applyMatrix4(coordinate);
const key=new THREE.DirectionalLight(0xfff1df,2);key.position.copy(sourcePoint([.5,-1.5,2.6]));key.target.position.copy(sourcePoint([0,.7,.7]));key.castShadow=true;key.shadow.mapSize.set(2048,2048);Object.assign(key.shadow.camera,{left:-4,right:4,top:4,bottom:-4,near:.05,far:12});key.shadow.bias=-.00015;key.shadow.normalBias=.01;scene.add(key,key.target);
const windowLight=new THREE.PointLight(0xe6efff,3,0,2);windowLight.position.copy(sourcePoint([.25,2.25,1.9]));scene.add(windowLight);
const camera=new THREE.PerspectiveCamera(65,1.5,.015,30),wrist=new THREE.PerspectiveCamera(75,1.5,.005,30);
const controls=new OrbitControls(camera,canvas);controls.enableDamping=false;controls.target.copy(sourcePoint([0,.7,.9]));
const bodyNodes=new Map(),flexNodes=[],rodNodes=[],rodEdges=[];
let frame,root,main='scene',sceneName='overview',initialized=false,gripper=-1,busy=false,sceneBounds,needsRender=true;
controls.addEventListener('change',()=>{needsRender=true;});
const manifest=await(await fetch('/scene/manifest.json')).json();
const identity=await(await fetch('/api/identity')).json();
const profile=identity.profile||{name:'Linen & Clay',floor_geometry:'room_floor',ceiling_geometry:'laundry_ceiling'};
document.querySelector('aside h1').textContent=profile.name;
if(profile.scene_angles){
  const choices=document.querySelector('#scene-angle');choices.replaceChildren();
  for(const [value,label] of Object.entries(profile.scene_angles))choices.add(new Option(label,value));
}
const gltf=await new GLTFLoader().loadAsync('/scene/scene.gltf');root=gltf.scene;scene.add(root);
root.traverse(node=>{
  if(Number.isInteger(node.userData.native_body_id))bodyNodes.set(node.userData.native_body_id,node);
  if(Number.isInteger(node.userData.native_flex_id))flexNodes.push(node);
  if(node.userData.native_rod_node)rodNodes.push(node);
  if(node.userData.native_rod_edge)rodEdges.push(node);
  // The WebGL depth map cannot represent light transmitted through a volume.
  // Keep glass visible while avoiding a fully opaque shadow from the pane.
  if(node.isMesh){node.castShadow=!(node.material.transmission>0);node.receiveShadow=true;}
});
function setCamera(target,pose){
  target.position.copy(sourcePoint(pose.position_m));
  const r=pose.rotation_matrix,m=new THREE.Matrix4().set(r[0][0],r[0][1],r[0][2],0,r[1][0],r[1][1],r[1][2],0,r[2][0],r[2][1],r[2][2],0,0,0,0,1);
  target.quaternion.setFromRotationMatrix(coordinate.clone().multiply(m));
  target.fov=THREE.MathUtils.radToDeg(pose.yfov_rad);target.near=pose.near_clip_m;target.far=pose.far_clip_m;target.updateProjectionMatrix();
  needsRender=true;
}
function applyFrame(value){
  frame=value;
  value.body_ids.forEach((id,index)=>{
    const node=bodyNodes.get(id);if(!node)throw Error('Missing native body '+id);
    node.position.fromArray(value.body_positions_m[index]);
    const [w,x,y,z]=value.body_quaternions_wxyz[index];node.quaternion.set(x,y,z,w);
  });
  for(const node of flexNodes){
    const f=node.userData.native_flex_id,binding=manifest.flex_bindings.find(row=>row.native_flex_id===f),p=node.geometry.getAttribute('position'),n=node.geometry.getAttribute('normal');
    binding.corner_vertex_ids.forEach((id,index)=>{p.setXYZ(index,...value.flex_positions_m[f][id]);n.setXYZ(index,...value.flex_normals[f][id]);});
    p.needsUpdate=true;n.needsUpdate=true;computeMikkTSpaceTangents(node.geometry,MikkTSpace,true);node.geometry.computeBoundingSphere();
  }
  for(const node of rodNodes){
    const {flex,vertex}=node.userData.native_rod_node;
    node.position.fromArray(value.flex_positions_m[flex][vertex]);
  }
  for(const node of rodEdges){
    const {flex,vertices:[a,b]}=node.userData.native_rod_edge;
    const start=new THREE.Vector3(...value.flex_positions_m[flex][a]),end=new THREE.Vector3(...value.flex_positions_m[flex][b]),delta=end.clone().sub(start),length=delta.length();
    if(length<1e-8)throw Error('Native cord segment collapsed');
    node.position.copy(start).add(end).multiplyScalar(.5);node.scale.set(1,1,length);node.quaternion.setFromUnitVectors(new THREE.Vector3(0,0,1),delta.divideScalar(length));
  }
  root.updateMatrixWorld(true);
  if(!sceneBounds){
    const floor=new THREE.Box3().setFromObject(root.getObjectByName(profile.floor_geometry));
    const ceiling=new THREE.Box3().setFromObject(root.getObjectByName(profile.ceiling_geometry));
    sceneBounds=new THREE.Box3(new THREE.Vector3(floor.min.x+.1,floor.max.y+.2,floor.min.z+.1),new THREE.Vector3(floor.max.x-.1,ceiling.min.y-.05,floor.max.z-.1));
  }
  renderer.shadowMap.needsUpdate=true;
  setCamera(wrist,value.cameras.find(c=>c.name==='robot0_eye_in_hand'));
  if(main==='rover')setCamera(camera,value.cameras.find(c=>c.name==='rover_front'));
  else if(!initialized){
    setCamera(camera,value.cameras.find(c=>c.name===sceneName));
    controls.target.copy(camera.position).add(camera.getWorldDirection(new THREE.Vector3()).multiplyScalar(2));
    initialized=true;controls.update();
  }
  document.querySelector('#status').textContent=`Native time ${value.time_s.toFixed(2)} s · ${manifest.visible_geometry.toLocaleString()} visual elements · source detail retained`;
}
async function request(payload){
  const response=await fetch('/api/pose',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const value=await response.json();if(!response.ok)throw Error(value.detail||'Native request failed');return value;
}
async function command(payload){
  if(busy)return;busy=true;document.querySelectorAll('.controls button').forEach(b=>b.disabled=true);
  try{const value=await request(payload);applyFrame(value);return value;}catch(error){document.querySelector('#error').textContent=String(error);throw error;}
  finally{busy=false;document.querySelectorAll('.controls button').forEach(b=>b.disabled=false);}
}
const neutral=()=>({drive:[0,0,0],arm:[0,0,0,0,0,0],gripper});
document.querySelectorAll('[data-control]').forEach(button=>button.onclick=()=>{
  const payload=neutral(),name=button.dataset.control;
  if(['forward','back'].includes(name))payload.drive[0]=name==='forward'?1:-1;
  else payload.arm[2]=name==='up'?1:-1;
  command(payload).catch(()=>{});
});
document.querySelector('#gripper').onclick=async()=>{
  gripper*=-1;document.querySelector('#gripper').textContent=gripper>0?'Open fingers':'Close fingers';
  try{
    const target=gripper>0?0:.04;
    for(let i=0;i<50;i++){
      const value=await command(neutral());
      if(Math.abs(value.native_finger_target_m-target)<1e-8&&value.native_finger_positions_m.every(p=>Math.abs(Math.abs(p)-target)<.0035))return;
    }
    throw Error('Native fingers did not reach their target.');
  }catch(error){document.querySelector('#error').textContent=String(error);}
};
document.querySelector('#settle').onclick=()=>command(neutral()).catch(()=>{});
for(const mode of ['scene','rover'])document.querySelector('#'+mode).onclick=()=>{
  main=mode;controls.enabled=mode==='scene';
  if(mode==='scene'){initialized=false;applyFrame(frame);}else setCamera(camera,frame.cameras.find(c=>c.name==='rover_front'));
  for(const name of ['scene','rover'])document.querySelector('#'+name).setAttribute('aria-pressed',String(name===mode));
  document.querySelector('#camera-label').textContent=mode==='scene'?'Scene':'Rover front camera';
};
document.querySelector('#scene-angle').onchange=event=>{
  sceneName=event.target.value;document.querySelector('#scene').click();
};
function resize(){const width=canvas.parentElement.clientWidth;renderer.setSize(width,width/1.5,false);needsRender=true;}
new ResizeObserver(resize).observe(canvas.parentElement);resize();
applyFrame(await request({action:'frame'}));document.querySelectorAll('.controls button').forEach(b=>b.disabled=false);
let rendered=0;const viewportSize=new THREE.Vector2();
renderer.setAnimationLoop(()=>{
  if(main==='scene'){
    controls.update();
    const bounded=sceneBounds.clampPoint(camera.position,new THREE.Vector3());
    if(!bounded.equals(camera.position)){camera.position.copy(bounded);camera.lookAt(controls.target);needsRender=true;}
  }
  if(!needsRender)return;
  needsRender=false;
  renderer.getSize(viewportSize);const width=viewportSize.x,height=viewportSize.y;renderer.setScissorTest(false);renderer.setViewport(0,0,width,height);renderer.render(scene,camera);
  const w=Math.round(width*.28),h=Math.round(w/1.5),pad=Math.round(width*.012);
  renderer.setScissorTest(true);renderer.setScissor(width-w-pad,pad,w,h);renderer.setViewport(width-w-pad,pad,w,h);renderer.clearDepth();renderer.render(scene,wrist);renderer.setScissorTest(false);rendered++;
});
window.pbrEvidence={get ready(){return rendered>0;},get frames(){return rendered;},get nativeFrame(){return frame;},get renderInfo(){return {geometries:renderer.info.memory.geometries,textures:renderer.info.memory.textures,triangles:renderer.info.render.triangles};},get sceneBounds(){return sceneBounds;},manifest,bodyNodes,root,camera,wrist,renderer};
