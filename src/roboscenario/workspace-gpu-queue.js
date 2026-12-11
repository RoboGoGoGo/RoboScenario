// Preserve full-detail rendering while keeping at most one GPU frame in flight.
export function attachGPUQueue(viewer,{retryMs=16}={}){
  const gl=viewer.renderer.getContext();
  if(typeof gl.fenceSync!=='function')throw Error('Detailed live rendering requires WebGL 2 synchronization');
  const draw=viewer.draw.bind(viewer),update=viewer.update.bind(viewer);
  let fence=null,retry=null,stopped=false;
  const stats={submitted:0,completed:0,deferred_draws:0,updates:0,in_flight:0,maximum_in_flight:0};
  stats.dispose=()=>{stopped=true;if(retry!==null)clearTimeout(retry);if(fence)gl.deleteSync(fence);retry=null;fence=null;stats.in_flight=0;};
  viewer.gpuQueue=stats;
  viewer.update=frame=>{stats.updates++;update(frame);};
  viewer.draw=()=>{
    if(stopped)return;
    if(fence){
      const status=gl.clientWaitSync(fence,0,0);
      if(status===gl.TIMEOUT_EXPIRED){
        stats.deferred_draws++;
        if(retry===null)retry=setTimeout(()=>{retry=null;viewer.schedule();},retryMs);
        return;
      }
      if(status===gl.WAIT_FAILED)throw Error('Detailed room GPU synchronization failed');
      gl.deleteSync(fence);fence=null;stats.in_flight=0;stats.completed++;
    }
    const before=viewer.rendered;draw();
    if(viewer.rendered>before){
      fence=gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE,0);
      if(!fence)throw Error('Detailed room GPU synchronization is unavailable');
      gl.flush();viewer.renderedFrame=viewer.frame;
      stats.submitted++;stats.in_flight=1;stats.maximum_in_flight=Math.max(stats.maximum_in_flight,stats.in_flight);
    }
  };
  return viewer;
}
