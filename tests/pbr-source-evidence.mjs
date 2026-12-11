import {createHash} from 'node:crypto';

export function observePBRSource(page){
  const pending=[],result={};
  const own={
    '/pbr/workspace.js':'src/roboscenario/workspace-pbr.js',
    '/pbr/laundry-addon.js':'src/roboscenario/laundry-pbr-web.js',
    '/pbr/bedroom-addon.js':'src/roboscenario/bedroom-pbr-web.js',
    '/pbr/native-rods.js':'src/roboscenario/workspace-native-rods.js',
    '/pbr/living-addon.js':'src/roboscenario/living-pbr-web.js',
    '/pbr/native-bindings.js':'src/roboscenario/workspace-native-bindings.js',
    '/pbr/gpu-queue.js':'src/roboscenario/workspace-gpu-queue.js',
    '/pbr/native-switches.js':'src/roboscenario/workspace-native-switches.js',
    '/pbr/switch-addon.js':'src/roboscenario/native-switches-web.js',
    '/assets/laundry-web.js':'src/roboscenario/laundry-web.js',
    '/assets/laundry-rover-web.js':'src/roboscenario/laundry-rover-web.js',
  };
  page.on('response',response=>{
    const path=new URL(response.url()).pathname;
    const name=own[path]||(path.startsWith('/pbr/vendor/')&&path.endsWith('.js')?'runs/room-renderer/node_modules/three/'+path.slice('/pbr/vendor/'.length):null);
    if(name&&response.ok())pending.push(response.body().then(body=>{result[name]=createHash('sha256').update(body).digest('hex');}));
  });
  return async()=>{await Promise.all(pending);return result;};
}
