// Keep native observation IDs intact while rebinding shared visual nodes.
export function attachNativeBindings(viewer){
  const originalBodies=new Map(viewer.bodies),update=viewer.update.bind(viewer);
  let identity;
  viewer.update=frame=>{
    const binding=frame.pbr_identity.native_visual_bindings;
    if(identity!==frame.pbr_identity.native_model_sha256){
      viewer.bodies=binding?new Map(Object.entries(binding.native_body_to_visual_body_ids).map(([id,visual])=>{
        const node=originalBodies.get(visual);if(!node)throw Error('Missing shared native body '+visual);return [Number(id),node];
      })):new Map(originalBodies);
      identity=frame.pbr_identity.native_model_sha256;
    }
    update(frame);
    if(viewer.visibilityIdentity!==identity){
      const visible=binding?new Set(binding.visible_visual_geometry_ids):null;
      viewer.root.traverse(node=>{if(Number.isInteger(node.userData.native_geom_id))node.visible=!visible||visible.has(node.userData.native_geom_id);});
      viewer.visibilityIdentity=identity;viewer.renderer.shadowMap.needsUpdate=true;
    }
  };
  return viewer;
}
