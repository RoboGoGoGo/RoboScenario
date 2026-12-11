// Derive portable tangent frames without changing native geometry or UV data.
import assert from 'node:assert/strict';
import {readFile, writeFile, mkdir, cp, copyFile, readdir} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import * as THREE from '../runs/room-renderer/node_modules/three/build/three.module.js';
import {computeMikkTSpaceTangents} from '../runs/room-renderer/node_modules/three/examples/jsm/utils/BufferGeometryUtils.js';
import * as MikkTSpace from '../runs/room-renderer/node_modules/three/examples/jsm/libs/mikktspace.module.js';

const input=path.resolve(process.argv[2]),output=path.resolve(process.argv[3]);
assert(input!==output);
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const originalQualification=JSON.parse(await readFile(path.join(input,'qualification.json')));assert(originalQualification.passed);
await mkdir(output);await cp(path.join(input,'scene'),path.join(output,'scene'),{recursive:true,errorOnExist:true,force:false,filter:p=>!p.endsWith('khronos-validation.json')});
await cp(path.join(input,'sources'),path.join(output,'sources'),{recursive:true,errorOnExist:true,force:false});
await copyFile(fileURLToPath(import.meta.url),path.join(output,'sources/prepare-native-pbr-tangents.mjs'));
const folder=path.join(output,'scene'),doc=JSON.parse(await readFile(path.join(folder,'scene.gltf'))),originalBuffer=await readFile(path.join(folder,'scene.bin'));
let size=originalBuffer.length;const blocks=[originalBuffer],cache=new Map();
const readAttribute=index=>{
  const a=doc.accessors[index],v=doc.bufferViews[a.bufferView],width=Number(a.type.slice(-1));assert.equal(a.componentType,5126);
  return new Float32Array(originalBuffer.buffer,originalBuffer.byteOffset+(v.byteOffset||0)+(a.byteOffset||0),a.count*width);
};
await MikkTSpace.ready;let primitives=0;
for(const mesh of doc.meshes)for(const primitive of mesh.primitives){
  if(!doc.materials[primitive.material]?.normalTexture)continue;
  const a=primitive.attributes,key=[a.POSITION,a.NORMAL,a.TEXCOORD_0].join(':');assert(Number.isInteger(a.TEXCOORD_0));
  if(!cache.has(key)){
    const geometry=new THREE.BufferGeometry();
    for(const [name,semantic,width] of [['position','POSITION',3],['normal','NORMAL',3],['uv','TEXCOORD_0',2]])geometry.setAttribute(name,new THREE.BufferAttribute(readAttribute(a[semantic]),width));
    computeMikkTSpaceTangents(geometry,MikkTSpace,true);
    const tangent=geometry.getAttribute('tangent').array,normals=readAttribute(a.NORMAL);
    for(let i=0;i<tangent.length;i+=4){
      assert(tangent.slice(i,i+4).every(Number.isFinite));
      assert(Math.abs(Math.hypot(tangent[i],tangent[i+1],tangent[i+2])-1)<1e-5);
      assert.equal(Math.abs(tangent[i+3]),1);
      const j=i/4*3;assert(Math.abs(tangent[i]*normals[j]+tangent[i+1]*normals[j+1]+tangent[i+2]*normals[j+2])<1e-5);
    }
    const bytes=Buffer.from(tangent.buffer,tangent.byteOffset,tangent.byteLength),view=doc.bufferViews.length;
    doc.bufferViews.push({buffer:0,byteOffset:size,byteLength:bytes.length,target:34962});size+=bytes.length;blocks.push(bytes);
    const accessor=doc.accessors.length;doc.accessors.push({bufferView:view,componentType:5126,count:tangent.length/4,type:'VEC4'});cache.set(key,accessor);geometry.dispose();
  }
  primitive.attributes.TANGENT=cache.get(key);primitives++;
}
const combined=Buffer.concat(blocks);assert(combined.subarray(0,originalBuffer.length).equals(originalBuffer));doc.buffers[0].byteLength=combined.length;
await writeFile(path.join(folder,'scene.bin'),combined);await writeFile(path.join(folder,'scene.gltf'),JSON.stringify(doc)+'\n');
await mkdir(path.join(output,'licenses'));
try{await cp(path.join(input,'licenses'),path.join(output,'licenses'),{recursive:true,force:false});}
catch(error){if(error.code!=='ENOENT')throw error;}
for(const [source,name] of [
  ['NOTICE','NOTICE.roboscenario'],
  ['runs/material-robots/laundry-rover-v1/LICENSE.robosuite','LICENSE.robosuite'],
  ['runs/room-renderer/node_modules/three/LICENSE','LICENSE.three'],
  ['runs/room-renderer/node_modules/three/examples/jsm/libs/mikktspace.module.js','mikktspace.module.js'],
])await copyFile(source,path.join(output,'licenses',name));
await copyFile('runs/room-renderer/package-lock.json',path.join(output,'sources/renderer-package-lock.json'));
const manifest=JSON.parse(await readFile(path.join(folder,'manifest.json')));
manifest.tangent_space={algorithm:'MikkTSpace',three_version:THREE.REVISION,gltf_sign_convention:true,primitives,original_buffer_prefix_sha256:sha(originalBuffer),native_positions_normals_uv_changed:false};
manifest.attribution={notice:'../licenses/NOTICE.roboscenario',robot:'../licenses/LICENSE.robosuite',renderer:'../licenses/LICENSE.three',mikktspace:'../licenses/mikktspace.module.js'};
async function files(directory){let all=[];for(const entry of await readdir(directory,{withFileTypes:true})){const p=path.join(directory,entry.name);all.push(...(entry.isDirectory()?await files(p):[p]));}return all;}
manifest.files_sha256={};for(const f of await files(folder))if(f!==path.join(folder,'manifest.json'))manifest.files_sha256[path.relative(folder,f)]=sha(await readFile(f));
await writeFile(path.join(folder,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
const result={...originalQualification,tangents_generated:true,tangent_primitives:primitives,source_qualification_sha256:sha(await readFile(path.join(input,'qualification.json'))),original_native_geometry_buffer_prefix_unchanged:true,artifact:'scene/scene.gltf',browser_renderer_qualified:false};
await writeFile(path.join(output,'qualification.json'),JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify({passed:true,primitives,original_native_geometry_buffer_prefix_unchanged:true,bytes:combined.length}));
