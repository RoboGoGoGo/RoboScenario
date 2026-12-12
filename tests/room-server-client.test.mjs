import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';

const source=readFileSync(new URL('../src/roboscenario/room-server.js',import.meta.url),'utf8');
function client(){
  class Element {
    constructor(){this.style={};this.listeners=new Map();this.clientHeight=600;this.src='data:image/jpeg;base64,native';this.dataset={};}
    append(child){this.child=child;} setAttribute(){} setPointerCapture(){} click(){this.onclick?.({preventDefault(){}});}
    addEventListener(name,run){if(!this.listeners.has(name))this.listeners.set(name,[]);this.listeners.get(name).push(run);}
    emit(name,values={}){const event={pointerId:1,clientX:0,clientY:0,button:0,preventDefault(){},stopImmediatePropagation(){},...values};for(const run of this.listeners.get(name)||[])run(event);}
  }
  const elements=new Map();
  const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const pending=[],timers=new Map();let timer=0;
  const pose={target:[0,0,.8],distance:3,azimuth:100,elevation:-25,fovy:60};
  const context={byId:get,roomKind:'bedroom',robotView:null,frame:{session:'first',view:'overview',server_camera:pose,server_rendering:{}},busy:false,
    robotViewEndpoint:'/api/bedroom/robot-view',robotViewTimer:null,
    scheduleManualFrame(){},manualPoll:null,manualTimer:null,endpoint:'/api/laundry/interaction',
    render(){},send:async()=>{},robotViewLoop:async()=>{},message(){},
    document:{querySelector:selector=>get(selector),createElement:()=>new Element()},window:{},
    setTimeout:run=>{const id=++timer;timers.set(id,run);return id;},clearTimeout:id=>timers.delete(id),
    request:(url,body)=>new Promise((resolve,reject)=>pending.push({url,body,resolve,reject})),
  };
  vm.createContext(context);vm.runInContext(source,context);
  const respond=request=>request.resolve({...context.frame,server_camera:request.body.camera_pose||request.body});
  return {context,pending,respond,timers,device:get('figcaption').child,image:get('frame'),viewer:context.window.serverRoomViewer};
}

test('camera requests coalesce while one image is pending and retain newer input',async()=>{
  const c=client();
  c.image.emit('pointerdown');c.image.emit('pointermove',{clientX:10,clientY:5});
  const first=c.viewer.flush();assert.equal(c.pending.length,1);
  c.image.emit('pointermove',{clientX:20,clientY:10});
  const second=c.viewer.flush();assert.equal(c.pending.length,1);
  c.respond(c.pending[0]);await first;await Promise.resolve();
  assert.equal(c.pending.length,2);
  assert.ok(c.pending[1].body.azimuth>c.pending[0].body.azimuth);
  c.respond(c.pending[1]);await second;
  assert.equal(c.context.frame.server_camera.azimuth,c.viewer.camera.azimuth);
});

test('a late image cannot replace a newly opened session',async()=>{
  const c=client();c.image.emit('pointerdown');c.image.emit('pointermove',{clientX:10});
  const response=c.viewer.flush();c.context.frame={...c.context.frame,session:'new'};
  c.pending[0].resolve({session:'first',server_camera:{distance:999}});await response;
  assert.equal(c.context.frame.session,'new');assert.notEqual(c.viewer.camera.distance,999);
});

test('camera failure leaves native robot polling usable',async()=>{
  const c=client();c.context.robotView={...c.context.frame,primary_camera:'scene'};c.context.render();
  c.image.emit('pointerdown');c.image.emit('pointermove',{clientX:10});
  const response=c.viewer.flush();c.pending[0].reject(Error('camera unavailable'));
  await assert.rejects(response,/unavailable/);
  const count=c.pending.length;await c.viewer.flush();assert.equal(c.pending.length,count);
});

test('the client has no 3D loader or renderer dependencies',()=>{
  assert.doesNotMatch(source,/GLTFLoader|WebGLRenderer|from ['"]three|import\(/);
});

test('live caption distinguishes hardware, software and unverified EGL',()=>{
  const c=client();
  for(const [info,label] of [
    [{backend:'egl'},'Server renderer unverified'],
    [{backend:'egl',hardware_accelerated:true,renderer:'NVIDIA RTX A6000'},'Server GPU · NVIDIA RTX A6000'],
    [{backend:'osmesa'},'Server CPU'],
  ]){
    c.context.frame.server_rendering=info;c.context.render();
    assert.equal(c.device.textContent,label);
  }
  c.context.frame=null;c.context.render();assert.equal(c.device.hidden,true);
});

test('continuous movement keeps the first scheduled update and sends the newest pose', async()=>{
  const c=client();
  c.image.emit('pointerdown');
  c.image.emit('pointermove',{clientX:10});
  const [id,run]=[...c.timers][0];
  for(let x=11;x<=40;x++) c.image.emit('pointermove',{clientX:x});
  assert.deepEqual([...c.timers.keys()],[id]);
  c.timers.delete(id);run();
  assert.equal(c.pending.length,1);
  assert.equal(c.pending[0].body.azimuth,c.viewer.camera.azimuth);
  c.image.emit('pointermove',{clientX:60});
  assert.equal(c.timers.size,0);
  c.respond(c.pending[0]);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(c.timers.size,1);
});

test('washer and dryer request just one sample at a time and stop at rest',async()=>{
  for(const name of ['washer','dryer']){
    const c=client(),ctx=c.context;
    ctx.roomKind='laundry';
    Object.assign(ctx.frame,{fixture_motions:[name],simulation_running:true});
    ctx.scheduleManualFrame();ctx.scheduleManualFrame();
    assert.equal(c.timers.size,1);
    const [id,run]=[...c.timers][0];
    c.timers.delete(id);
    const done=run();
    ctx.scheduleManualFrame();
    assert.equal(c.pending.length,1);assert.equal(c.timers.size,0);
    assert.equal(c.pending[0].body.action,'frame');
    c.pending[0].resolve({...ctx.frame,fixture_motions:[],simulation_running:false});
    await done;
    assert.equal(ctx.manualPoll,null);
    ctx.scheduleManualFrame();assert.equal(c.timers.size,0);
  }
});
