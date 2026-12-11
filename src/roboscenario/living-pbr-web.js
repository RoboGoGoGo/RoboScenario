"use strict";

// Extend the current workspace without replacing its native controls or inventory.
(() => {
  if(roomKind!=="living-room")return;
  const style=document.createElement('style');style.textContent=`
    #studio.robot-live-mode #room-controls>h2{display:none;}
    #studio.robot-live-mode .stage.robot-cameras{display:block;padding:0;}
    #studio.robot-live-mode .robot-cameras #frame-wrap{width:100%;height:100%;}
    #studio.robot-live-mode .robot-cameras #wrist-panel{position:absolute;right:14px;bottom:14px;width:28%;min-width:180px;max-width:340px;height:auto;aspect-ratio:3/2;background:#18252c;border:1px solid #a4b2a5;border-radius:7px;overflow:hidden;}
    @media(max-width:700px){#studio.robot-live-mode .robot-cameras #wrist-panel{right:7px;bottom:7px;width:32%;min-width:100px;max-width:150px;}}
  `;document.head.append(style);
  let viewer,pending,loading,failed=false,previewFrame,previewView;
  const banner=byId('mobile-cleanup-controls'),bannerTitle=banner.querySelector('strong'),bannerSubtitle=banner.querySelector('small'),liveSubtitle=bannerSubtitle.textContent;
  const detail=byId('detail-snapshot'),download=byId('view-download'),detailText=detail.textContent,detailTitle=detail.title,downloadText=download.textContent;
  const actions=active=>{
    detail.textContent=active?'Save snapshot':detailText;detail.title=active?'Save the current room view':detailTitle;
    download.textContent=active?'Save current view':downloadText;
    if(active){detail.hidden=false;download.href='#';}
  };
  for(const element of [detail,download])element.addEventListener('click',event=>{
    if(!viewer?.ready)return;event.preventDefault();event.stopImmediatePropagation();viewer.download();
  },true);
  const renderNative=render;
  render=function renderDetailedLivingRoom(){
    renderNative();pending=robotView||frame;
    bannerTitle.textContent=robotView?'Live robot':'Robot view';
    bannerSubtitle.textContent=robotView?liveSubtitle:'Drive the rover, move its arm and use the gripper.';
    if(!pending&&!cleanupPreview&&!robotRecording&&!robotActive()&&scene?.pbr_preview?.views[viewId]){
      if(previewView!==viewId){previewView=viewId;previewFrame={...scene.pbr_preview,pbr_preview:true,pbr_projections:{main:scene.pbr_preview.views[viewId]}};}
      pending=previewFrame;
    }
    if(!pending?.pbr_pose||pending.rendering){viewer?.hide();actions(false);return;}
    if(viewer){try{viewer.update(pending);actions(true);}catch(error){viewer.hide();actions(false);message(String(error),true);}return;}
    if(loading||failed)return;
    const expected=pending.pbr_identity.artifact_manifest_sha256;
    loading=Promise.all([import('/pbr/workspace.js'),import('/pbr/native-bindings.js'),import('/pbr/gpu-queue.js')]).then(async ([{NativeWorkspacePBR},{attachNativeBindings},{attachGPUQueue}])=>attachGPUQueue(attachNativeBindings(await NativeWorkspacePBR.open(byId('frame').closest('.stage'),'/pbr/living-assets',expected)))).then(value=>{
      viewer=value;window.workspacePBR=value;if(pending?.pbr_pose){viewer.update(pending);actions(true);}
    }).catch(error=>{failed=true;message('Detailed room rendering: '+String(error),true);});
  };
  render();
})();
