import assert from 'node:assert/strict';
import test from 'node:test';
import {attachGPUQueue} from '../src/roboscenario/workspace-gpu-queue.js';

test('busy GPU keeps a single frame in flight and draws the latest native update',()=>{
 let status=1,fences=0;const drawn=[];
 const gl={TIMEOUT_EXPIRED:0,WAIT_FAILED:-1,SYNC_GPU_COMMANDS_COMPLETE:2,
  fenceSync:()=>({id:++fences}),flush:()=>{},deleteSync:()=>{},clientWaitSync:()=>status};
 const viewer={renderer:{getContext:()=>gl},rendered:0,frame:null,
  draw(){this.rendered++;drawn.push(this.frame.id);},
  update(frame){this.frame=frame;this.draw();},schedule(){this.draw();}};
 attachGPUQueue(viewer,{retryMs:5000});
 try{
  viewer.update({id:1});status=0;viewer.update({id:2});viewer.update({id:3});
  assert.deepEqual(drawn,[1]);assert.equal(fences,1);assert.equal(viewer.frame.id,3);
  status=1;viewer.draw();assert.deepEqual(drawn,[1,3]);
  assert.equal(viewer.renderedFrame.id,3);assert.equal(viewer.gpuQueue.maximum_in_flight,1);
  assert.equal(viewer.gpuQueue.updates,3);assert.equal(viewer.gpuQueue.completed,1);
 }finally{viewer.gpuQueue.dispose();}
});

test('missing GPU synchronization cannot masquerade as a qualified renderer',()=>{
 assert.throws(()=>attachGPUQueue({renderer:{getContext:()=>({})}}),/WebGL 2 synchronization/);
});
