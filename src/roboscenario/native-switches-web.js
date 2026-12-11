'use strict';

// Load independently so qualified native controls and camera helpers stay exact.
(() => {
  if(!['bedroom','living-room'].includes(roomKind))return;
  const descriptorRoot='/pbr/switch-assets/'+roomKind;
  let value,installing;
  const attach=viewer=>{
    if(!viewer||installing)return;
    installing=import('/pbr/native-switches.js').then(({attachNativeSwitches})=>attachNativeSwitches(viewer,descriptorRoot)).catch(error=>{
      viewer.hide();viewer.nativeSwitchError=String(error);message('Room lighting: '+String(error),true);throw error;
    });
    viewer.nativeSwitchReady=installing;
  };
  value=window.workspacePBR;
  Object.defineProperty(window,'workspacePBR',{configurable:true,get:()=>value,set:viewer=>{value=viewer;attach(viewer);}});
  attach(value);
})();
