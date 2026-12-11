import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';

// Supplementary visual state only. Native workers own every interaction.
export async function attachNativeSwitches(viewer,root){
  const response=await fetch(root+'/switches.json');
  if(!response.ok)throw Error('Native switch visuals are unavailable');
  const descriptor=await response.json();
  if(descriptor.schema!=='roboscenario-native-switch-visuals-v1'||descriptor.artifact_manifest_sha256!==viewer.identity)throw Error('Native switch artifact changed');
  const bodies=new Map();
  viewer.root.traverse(node=>{if(Number.isInteger(node.userData.native_body_id))bodies.set(node.userData.native_body_id,node);});
  if(descriptor.overlay){
    const overlay=await new GLTFLoader().loadAsync(root+'/'+descriptor.overlay.path),moves=[];
    overlay.scene.traverse(node=>{
      if(!Number.isInteger(node.userData.native_body_id))return;
      const target=bodies.get(descriptor.overlay.body_to_visual_body_ids[node.userData.native_body_id]);
      if(!target)throw Error('Missing native switch visual body');
      for(const child of [...node.children]){
        const binding=descriptor.overlay.geometries[child.userData.native_geom_id];
        if(!binding)throw Error('Missing native switch geometry binding');
        child.userData.native_geom_id=binding.visual_native_geom_id;
        moves.push([target,child]);
      }
    });
    for(const [target,child] of moves)target.add(child);
  }
  const controls=new Map();
  for(const [key,spec] of Object.entries(descriptor.switches)){
    const materials=new Map(),meshes=[];
    viewer.root.traverse(node=>{
      if(!node.isMesh)return;
      const source=Array.isArray(node.material)?node.material:[node.material];
      let affected=false;
      const copies=source.map(material=>{
        if(!spec.materials[material.name])return material;
        const clone=material.clone();
        const entries=materials.get(material.name)||[];entries.push(clone);materials.set(material.name,entries);
        affected=true;return clone;
      });
      if(affected){node.material=Array.isArray(node.material)?copies:copies[0];meshes.push(node);}
    });
    for(const name of Object.keys(spec.materials))if(!materials.has(name))throw Error('Missing native switch material '+name);
    const mount=bodies.get(spec.light.visual_body_id);
    if(!mount)throw Error('Missing native light mount');
    const colour=new THREE.Color().setRGB(...spec.light.diffuse_rgb,THREE.LinearSRGBColorSpace);
    const light=spec.light.kind==='directional'?new THREE.DirectionalLight(colour,spec.light.authored_pbr_intensity):
      spec.light.kind==='point'?new THREE.PointLight(colour,spec.light.authored_pbr_intensity):
      new THREE.SpotLight(colour,spec.light.authored_pbr_intensity,0,spec.light.cutoff_deg*Math.PI/180,.2,2);
    light.name=spec.light.name;light.position.fromArray(spec.light.position_m);light.castShadow=spec.light.native_castshadow;
    mount.add(light);
    if(light.target){light.target.position.copy(light.position).add(new THREE.Vector3(...spec.light.direction));mount.add(light.target);}
    controls.set(key,{spec,light,materials,meshes,on:null});
  }
  const update=viewer.update.bind(viewer);
  viewer.update=frame=>{
    const model=frame.pbr_identity.native_model_sha256;
    if(![descriptor.manual_native_model_sha256,descriptor.robot_native_model_sha256].includes(model))throw Error('Native switch model changed');
    update(frame);
    for(const [key,control] of controls){
      const {spec,light,materials,meshes}=control;
      const on=frame.fixture_states?.[key]!==undefined?frame.fixture_states[key]>.5:
        model===descriptor.manual_native_model_sha256?spec.manual_default:spec.robot_default;
      light.visible=on;
      for(const [name,list] of materials){
        const value=spec.materials[name][on?'on':'off'];
        for(const material of list){
          material.color.setRGB(...value.rgba.slice(0,3),THREE.LinearSRGBColorSpace);
          material.opacity=value.rgba[3];material.emissive.copy(material.color);material.emissiveIntensity=value.emission;
          const transparent=material.opacity<1;
          if(material.transparent!==transparent){material.transparent=transparent;material.needsUpdate=true;}
        }
      }
      // Restore controlled visibility after the manual/robot geometry filter.
      for(const node of meshes){
        const list=Array.isArray(node.material)?node.material:[node.material];
        node.visible=list.some(material=>material.opacity>0);
      }
      if(control.on!==on)viewer.renderer.shadowMap.needsUpdate=true;
      control.on=on;
    }
    viewer.root.updateMatrixWorld(true);viewer.schedule();
  };
  viewer.nativeSwitches={descriptor,controls};
  if(viewer.frame)viewer.update(viewer.frame);
  return viewer;
}
