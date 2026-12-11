import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {computeMikkTSpaceTangents} from 'three/addons/utils/BufferGeometryUtils.js';
import * as MikkTSpace from 'three/addons/libs/mikktspace.module.js';

const coordinate=new THREE.Matrix4().makeRotationX(-Math.PI/2);
const sourcePoint=p=>new THREE.Vector3(...p).applyMatrix4(coordinate);
const digest=async text=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text)))).map(v=>v.toString(16).padStart(2,'0')).join('');

export class NativeWorkspacePBR {
  static async open(stage,assetRoot,expected){
    const response=await fetch(assetRoot+'/manifest.json');if(!response.ok)throw Error('Detailed room assets are unavailable');
    const text=await response.text();if(await digest(text)!==expected)throw Error('Detailed room asset identity changed');
    const manifest=JSON.parse(text),gltf=await new GLTFLoader().loadAsync(assetRoot+'/scene.gltf');
    await MikkTSpace.ready;
    return new NativeWorkspacePBR(stage,manifest,gltf.scene,expected);
  }

  constructor(stage,manifest,root,identity){
    this.stage=stage;this.manifest=manifest;this.root=root;this.identity=identity;
    this.canvas=document.createElement('canvas');this.canvas.id='native-pbr-canvas';this.canvas.hidden=true;
    this.canvas.setAttribute('aria-hidden','true');
    Object.assign(this.canvas.style,{position:'absolute',inset:'0',width:'100%',height:'100%',pointerEvents:'none',zIndex:'1'});
    stage.style.position='relative';stage.append(this.canvas);
    this.renderer=new THREE.WebGLRenderer({canvas:this.canvas,antialias:true,alpha:true});
    this.renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));this.renderer.outputColorSpace=THREE.SRGBColorSpace;
    this.renderer.toneMapping=THREE.ACESFilmicToneMapping;this.renderer.toneMappingExposure=.85;
    this.renderer.shadowMap.enabled=true;this.renderer.shadowMap.type=THREE.PCFShadowMap;this.renderer.shadowMap.autoUpdate=false;
    this.scene=new THREE.Scene();this.scene.background=new THREE.Color('#c4cdc5');
    const environment=new RoomEnvironment(),pmrem=new THREE.PMREMGenerator(this.renderer);
    this.environment=pmrem.fromScene(environment,.04).texture;this.scene.environment=this.environment;this.scene.environmentIntensity=.35;environment.dispose();pmrem.dispose();
    const light=new THREE.DirectionalLight(0xfff1df,2);light.position.copy(sourcePoint([.5,-1.5,2.6]));light.target.position.copy(sourcePoint([0,.7,.7]));light.castShadow=true;light.shadow.mapSize.set(2048,2048);
    Object.assign(light.shadow.camera,{left:-4,right:4,top:4,bottom:-4,near:.05,far:12});light.shadow.bias=-.00015;light.shadow.normalBias=.01;this.scene.add(light,light.target);
    const windowLight=new THREE.PointLight(0xe6efff,3,0,2);windowLight.position.copy(sourcePoint([.25,2.25,1.9]));this.scene.add(windowLight);
    this.scene.add(root);this.bodies=new Map();this.flexes=[];
    root.traverse(node=>{
      if(Number.isInteger(node.userData.native_body_id))this.bodies.set(node.userData.native_body_id,node);
      if(Number.isInteger(node.userData.native_flex_id))this.flexes.push(node);
      if(node.isMesh){node.castShadow=!(node.material.transmission>0);node.receiveShadow=true;}
    });
    this.cameras={primary:new THREE.PerspectiveCamera(),wrist:new THREE.PerspectiveCamera()};this.rendered=0;this.scheduled=false;
    this.resizeObserver=new ResizeObserver(()=>this.schedule());this.resizeObserver.observe(stage);
  }

  get ready(){return Boolean(this.frame&&!this.canvas.hidden&&this.rendered);}

  update(frame){
    if(frame.pbr_identity.artifact_manifest_sha256!==this.identity)throw Error('Native room and detailed assets differ');
    if(this.frame===frame&&!this.canvas.hidden)return;
    this.frame=frame;this.canvas.hidden=false;
    const limit=frame.pbr_identity.manual_visible_geometry_limit??Infinity;
    if(this.geometryLimit!==limit){
      this.root.traverse(node=>{if(Number.isInteger(node.userData.native_geom_id))node.visible=node.userData.native_geom_id<limit;});
      this.geometryLimit=limit;this.renderer.shadowMap.needsUpdate=true;
    }
    const pose=frame.pbr_pose;
    pose.body_ids.forEach((id,i)=>{
      const node=this.bodies.get(id);if(!node)throw Error('Missing native visual body '+id);
      node.position.fromArray(pose.body_positions_m[i]);const [w,x,y,z]=pose.body_quaternions_wxyz[i];node.quaternion.set(x,y,z,w);
    });
    for(const node of this.flexes){
      const f=node.userData.native_flex_id,b=this.manifest.flex_bindings.find(r=>r.native_flex_id===f),p=node.geometry.getAttribute('position'),n=node.geometry.getAttribute('normal');
      b.corner_vertex_ids.forEach((id,i)=>{p.setXYZ(i,...pose.flex_positions_m[f][id]);n.setXYZ(i,...pose.flex_normals[f][id]);});
      p.needsUpdate=true;n.needsUpdate=true;computeMikkTSpaceTangents(node.geometry,MikkTSpace,true);node.geometry.computeBoundingSphere();
    }
    this.root.updateMatrixWorld(true);
    if(this.shadowTime!==pose.time_s){this.renderer.shadowMap.needsUpdate=true;this.shadowTime=pose.time_s;}
    const key=frame.pbr_primary_key||(frame.primary_camera==='front'?'front':'scene');
    this.setCamera(this.cameras.primary,frame.pbr_projections[key]);
    if(frame.pbr_projections.wrist)this.setCamera(this.cameras.wrist,frame.pbr_projections.wrist);
    this.schedule();
  }

  setCamera(camera,pose){
    camera.position.copy(sourcePoint(pose.position_m));const r=pose.rotation_matrix;
    const matrix=new THREE.Matrix4().set(r[0][0],r[0][1],r[0][2],0,r[1][0],r[1][1],r[1][2],0,r[2][0],r[2][1],r[2][2],0,0,0,0,1);
    camera.quaternion.setFromRotationMatrix(coordinate.clone().multiply(matrix));camera.near=pose.near_clip_m;camera.far=pose.far_clip_m;
    camera.nativeAspect=pose.aspect;
    const f=pose.frustum_m;camera.projectionMatrix.makePerspective(f.left,f.right,f.top,f.bottom,camera.near,camera.far);camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  }

  schedule(){if(this.scheduled)return;this.scheduled=true;requestAnimationFrame(()=>{this.scheduled=false;this.draw();});}

  draw(){
    if(!this.frame||this.canvas.hidden)return;
    const bounds=this.stage.getBoundingClientRect(),width=bounds.width,height=bounds.height;if(!width||!height)return;
    if(this.width!==width||this.height!==height){this.renderer.setSize(width,height,false);this.width=width;this.height=height;}
    this.renderer.setScissorTest(false);this.renderer.setClearAlpha(0);this.renderer.clear();
    const feeds=[[document.querySelector('#frame'),this.cameras.primary]];
    if(this.frame.pbr_projections.wrist)feeds.push([document.querySelector('#wrist-frame'),this.cameras.wrist]);
    for(const [element,camera] of feeds){
      const r=element.getBoundingClientRect();let w=r.width,h=r.height,x=r.left-bounds.left,y=r.top-bounds.top;
      const aspect=camera.nativeAspect;
      if(w/h>aspect){const fitted=h*aspect;x+=(w-fitted)/2;w=fitted;}else{const fitted=w/aspect;y+=(h-fitted)/2;h=fitted;}
      if(w<=0||h<=0)continue;
      const bottom=height-y-h;this.renderer.setScissorTest(true);this.renderer.setScissor(x,bottom,w,h);this.renderer.setViewport(x,bottom,w,h);this.renderer.clearDepth();this.renderer.render(this.scene,camera);
    }
    this.renderer.setScissorTest(false);this.rendered++;
  }

  hide(){this.canvas.hidden=true;this.frame=null;}

  download(){
    this.draw();
    this.canvas.toBlob(blob=>{
      if(!blob)return;
      const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='roboscenario-current-view.png';link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
    },'image/png');
  }
}
