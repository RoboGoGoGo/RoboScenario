import * as THREE from 'three';

// Extend the qualified workspace renderer with native one-dimensional flexes.
// Coordinates remain in the original native frame below the shared root.
export function attachNativeRods(viewer){
  const nodes=[],edges=[];
  viewer.root.traverse(node=>{
    if(node.userData.native_rod_node)nodes.push(node);
    if(node.userData.native_rod_edge)edges.push(node);
  });
  const update=viewer.update.bind(viewer),axis=new THREE.Vector3(0,0,1);
  viewer.update=frame=>{
    const points=frame.pbr_pose.flex_positions_m;
    for(const node of nodes){
      const {flex,vertex}=node.userData.native_rod_node;
      if(frame.pbr_pose.flex_dimensions[flex]!==1)throw Error('Native cord binding changed');
      node.position.fromArray(points[flex][vertex]);
    }
    for(const node of edges){
      const {flex,vertices}=node.userData.native_rod_edge;
      const a=new THREE.Vector3(...points[flex][vertices[0]]),b=new THREE.Vector3(...points[flex][vertices[1]]),direction=b.clone().sub(a),length=direction.length();
      if(!Number.isFinite(length)||length<=0)throw Error('Native cord edge collapsed');
      node.position.copy(a).add(b).multiplyScalar(.5);node.quaternion.setFromUnitVectors(axis,direction.divideScalar(length));node.scale.set(1,1,length);
    }
    update(frame);
  };
  return viewer;
}
